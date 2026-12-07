"""Read-only Yandex Metrika goals, both Caviar markets. Private aggregate values only."""
import json
import os
import re
import sys
import time
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession
from sync_metrika import YANDEX_API, ATTRIBUTION, domain_filter, list_counters, ApiError

COUNTERS = {"ru": "11882827", "global": "46387191"}
START = date(2026, 1, 1)
CORE = {
    "ru": ["579631428","188138434","339228907","188138428","188138431",
           "326494206","326494245","557445800","226776349","285650382",
           "226778551","681036387","488935007"],
    "global": ["681036661","226808507","226808489","226808501","284349655",
               "284349950","226809878","226809994","309816602","681036565"],
}
DIMS = {
    "sources": ["ym:s:<attribution>TrafficSource","ym:s:<attribution>SourceEngine"],
    "utm": ["ym:s:<attribution>UTMSource","ym:s:<attribution>UTMMedium","ym:s:<attribution>UTMCampaign"],
    "countries": ["ym:s:regionCountry"],
    "landing": ["ym:s:startURLPath"],
}
HEADERS = {
    "Metrika_GoalCatalog": ["market","counterId","goalId","name","type","status","conditionTypes","eventIdentifiers","fetchedAtUTC"],
    "Metrika_GoalDaily": ["market","counterId","date","batch","visits","goalMetricsJSON","status","fetchedAtUTC"],
    "Metrika_GoalBreakdowns": ["market","counterId","grain","startDate","endDate","report","date","dimensionsJSON","visits","goalVisitsJSON","status","fetchedAtUTC"],
    "Metrika_GoalChecks": ["market","counterId","grain","startDate","endDate","report","batch","settledThrough","status","rows","note","fetchedAtUTC"],
}
DAILY, DETAIL, CHECK, CATALOG = ("Metrika_GoalDaily","Metrika_GoalBreakdowns","Metrika_GoalChecks","Metrika_GoalCatalog")
def j(x):
    return json.dumps(x, ensure_ascii=False, separators=(",",":"))

def api(session, method, url, **kwargs):
    for attempt in range(7):
        try:
            r = session.request(method, url, timeout=120, **kwargs)
        except requests.RequestException:
            if attempt == 6:
                raise ApiError("Network request failed") from None
            time.sleep(2 ** attempt)
            continue
        if r.ok:
            return r.json() if r.content else {}
        if r.status_code not in (429,500,502,503,504) or attempt == 6:
            # Do not log response text or URLs; only a bounded API error code.
            code = ""
            try:
                body = r.json()
                errors = body.get("errors") or []
                raw = errors[0].get("error_type","") if errors else ""
                if re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}",str(raw)):
                    code = " [" + str(raw) + "]"
            except (ValueError, TypeError, AttributeError, IndexError):
                pass
            raise ApiError("API HTTP " + str(r.status_code) + code)
        retry = r.headers.get("Retry-After","")
        time.sleep(max(int(retry) if retry.isdigit() else 0, 65 if r.status_code == 429 else 2 ** attempt) + random.random())

def client(token):
    s = requests.Session()
    s.headers["Authorization"] = "OAuth " + token
    return s

def chunks(seq, n):
    for i in range(0,len(seq),n):
        yield seq[i:i+n]

def months(end):
    start = START
    while start <= end:
        nxt = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        yield start, min(end,nxt-timedelta(days=1))
        start=nxt

def clean(value, kind):
    # Never retain query strings, fragments, emails, or opaque identifiers.
    v = str(value or "")
    if kind == "ym:s:date":
        return v if re.fullmatch(r"\d{4}-\d{2}-\d{2}",v) else ""
    if "URLPath" in kind:
        v = v.split("?")[0].split("#")[0]
        if not v.startswith("/") or "@" in v or len(v)>300:
            return "(redacted)"
        if re.search(r"[a-fA-F0-9]{24,}|[0-9]{12,}",v):
            return "(redacted)"
        return v
    if "@" in v or "://" in v or "?" in v or "#" in v or len(v)>150 or re.search(r"[a-fA-F0-9]{24,}|[0-9]{12,}",v):
        return "(redacted)"
    return v

def report(s, market, start, end, dims, goals, reaches=False):
    metrics=["ym:s:visits"]
    for g in goals:
        metrics.append("ym:s:goal"+g+"visits")
        if reaches:
            metrics.append("ym:s:goal"+g+"reaches")
    rows,offset,flags=[],1,set()
    while True:
        p={"ids":COUNTERS[market],"date1":start,"date2":end,"dimensions":",".join(dims),
           "metrics":",".join(metrics),"accuracy":"full","attribution":ATTRIBUTION,
           "filters":domain_filter(market),"limit":10000,"offset":offset,"lang":"ru",
           "include_undefined":"true"}
        data=api(s,"GET",YANDEX_API+"/stat/v1/data",params=p)
        if data.get("sampled"): flags.add("sampled")
        if data.get("data_lag"): flags.add("data_lag")
        if data.get("total_rows_rounded"): flags.add("rounded")
        if data.get("contains_sensitive_data"): flags.add("sensitive_dimensions")
        page=data.get("data",[])
        for row in page:
            ds=[clean(d.get("name"),k) for k,d in zip(dims,row.get("dimensions",[]))]
            ms=row.get("metrics",[])
            if len(ds)!=len(dims) or len(ms)!=len(metrics):
                raise ApiError("Unexpected report shape")
            rows.append((ds,ms))
        offset+=len(page)
        total=int(data.get("total_rows",len(rows)))
        if not page and offset<=total:
            raise ApiError("Incomplete pagination")
        if not page or offset>total:
            break
        if offset>150000:
            raise ApiError("Report pagination safety limit")
    return rows,sorted(flags)

def row_status(day, settled, flags):
    return "LIMITED" if flags else "PRELIMINARY" if day>settled else "OK"

def run_task(task,token,stamp,settled,visits_only=False):
    market,grain,start,end,name,goals=task
    batch=",".join(goals) if grain=="daily" else "core"
    dim=["ym:s:date"] if grain=="daily" else DIMS[name] if grain=="month" else ["ym:s:date"]+DIMS[name]
    s=client(token)
    try:
        rows,flags=report(s,market,start,end,dim,goals,grain=="daily" and not visits_only)
        # Merge redacted dimensions within the same aggregate; counts are additive
        # within a report but must not be summed across reports or goals.
        groups=defaultdict(lambda:[0]*(1+len(goals)*(2 if grain=="daily" and not visits_only else 1)))
        for ds,ms in rows:
            if grain!="month" and not ds[0]:
                raise ApiError("Missing day dimension")
            acc=groups[tuple(ds)]
            for i,n in enumerate(ms):
                if n is None:
                    raise ApiError("Missing metric")
                acc[i]+=n
        out=[]
        for ds,ms in sorted(groups.items()):
            day=ds[0] if grain!="month" else ""
            status=row_status(day or end,settled,flags)
            if grain=="daily":
                vals={g:{"visits":ms[1+i] if visits_only else ms[1+2*i], "reaches":None if visits_only else ms[2+2*i]} for i,g in enumerate(goals)}
                out.append([market,COUNTERS[market],day,batch,ms[0],j(vals),status,stamp])
            else:
                vals=dict(zip(goals,ms[1:]))
                out.append([market,COUNTERS[market],grain,start,end,name,day,j(dict(zip(DIMS[name],ds if grain=="month" else ds[1:]))),ms[0],j(vals),status,stamp])
        status="LIMITED" if flags else "EMPTY" if not out else "OK"
        note=",".join(flags)
        if visits_only:
            note=(note+"; reaches unavailable; visits only").strip("; ")
        if grain=="daily" and len(groups)!=(date.fromisoformat(end)-date.fromisoformat(start)).days+1:
            status="LIMITED" if out else "EMPTY"
            note=(note+"; missing dates").strip("; ")
        return out,[market,COUNTERS[market],grain,start,end,name,batch,settled,status,len(out),note,stamp]
    except Exception as e:
        return [],[market,COUNTERS[market],grain,start,end,name,batch,settled,"ERROR",0,str(e) if isinstance(e,ApiError) else type(e).__name__,stamp]
    finally:
        s.close()

def recover_task(task,token,stamp,settled):
    """Isolate HTTP 400 errors; never suppress valid goals in a failed batch."""
    rows,check=run_task(task,token,stamp,settled)
    if task[1]!="daily" or check[8]!="ERROR" or "HTTP 400" not in check[10]:
        return [(rows,check)]
    goals=task[5]
    if len(goals)>1:
        middle=len(goals)//2
        return recover_task(task[:5]+(goals[:middle],),token,stamp,settled)+recover_task(task[:5]+(goals[middle:],),token,stamp,settled)
    # Some goal types may not support reaches. Try the independently useful
    # goal-visit metric, keeping reaches null rather than inventing zero.
    fallback,fc=run_task(task,token,stamp,settled,visits_only=True)
    if fc[8] in ("OK","LIMITED"):
        return [(fallback,fc)]
    check[10]=(check[10]+"; visits-only: "+fc[10])[:500]
    return [(rows,check)]

def get_tab(s,base,name):
    try:
        r=api(s,"GET",base+"/values/"+quote("'"+name+"'!A:L",safe=""),params={"valueRenderOption":"UNFORMATTED_VALUE"})
        v=r.get("values",[])
        if v and v[0]!=HEADERS[name]:
            raise RuntimeError("Unexpected header "+name)
        return v[1:]
    except ApiError:
        raise

def blocks(title,rows,max_bytes=1_300_000):
    batch,size=[],0
    for i,row in enumerate(rows):
        cost=len(json.dumps(row,ensure_ascii=True).encode())+10
        if batch and (size+cost>max_bytes or len(batch)>=4000):
            yield {"range":"'"+title+"'!A"+str(i-len(batch)+1),"values":batch}
            batch,size=[],0
        batch.append(row);size+=cost
    if batch:
        yield {"range":"'"+title+"'!A"+str(len(rows)-len(batch)+1),"values":batch}

def publish(s,base,tabs,existing):
    # Stage all data then publish in one atomic copy/clear transaction.
    stamp=str(int(time.time()))
    specs=[]; req=[]
    for i,(name,rows) in enumerate(tabs.items()):
        stage="_GoalStage_"+stamp+"_"+str(i)
        width=len(HEADERS[name])
        req.append({"addSheet":{"properties":{"title":stage,"hidden":True,"gridProperties":{"rowCount":max(1,len(rows)),"columnCount":width}}}})
        specs.append((name,stage,rows,width))
    result=api(s,"POST",base+":batchUpdate",json={"requests":req})
    stages=[r["addSheet"]["properties"]["sheetId"] for r in result["replies"]]
    try:
        for (_,stage,rows,_),sid in zip(specs,stages):
            for block in blocks(stage,rows):
                api(s,"POST",base+"/values:batchUpdate",json={"valueInputOption":"RAW","data":[block]})
                time.sleep(1.5)
        req=[]
        for (name,stage,rows,width),sid in zip(specs,stages):
            dest=existing.get(name)
            if not dest:
                # Explicit random positive sheet ID, usable in the same atomic request.
                used={p["sheetId"] for p in existing.values()}|set(stages)
                did=random.randrange(1,2**30)
                while did in used: did=random.randrange(1,2**30)
                dest={"sheetId":did,"gridProperties":{"rowCount":max(100,len(rows)),"columnCount":width}}
                existing[name]=dest
                req.append({"addSheet":{"properties":{"sheetId":did,"title":name,"gridProperties":{"rowCount":max(100,len(rows)),"columnCount":width,"frozenRowCount":1}}}})
            did=dest["sheetId"];grid=dest["gridProperties"]
            if grid["rowCount"]<len(rows) or grid["columnCount"]<width:
                req.append({"updateSheetProperties":{"properties":{"sheetId":did,"gridProperties":{"rowCount":max(grid["rowCount"],len(rows)),"columnCount":max(grid["columnCount"],width)}},"fields":"gridProperties.rowCount,gridProperties.columnCount"}})
            req.append({"repeatCell":{"range":{"sheetId":did},"cell":{},"fields":"userEnteredValue"}})
            req.append({"copyPaste":{"source":{"sheetId":sid,"startRowIndex":0,"endRowIndex":len(rows),"startColumnIndex":0,"endColumnIndex":width},"destination":{"sheetId":did,"startRowIndex":0,"endRowIndex":len(rows),"startColumnIndex":0,"endColumnIndex":width},"pasteType":"PASTE_VALUES"}})
        req.extend({"deleteSheet":{"sheetId":sid}} for sid in stages)
        api(s,"POST",base+":batchUpdate",json={"requests":req})
    except Exception:
        try: api(s,"POST",base+":batchUpdate",json={"requests":[{"deleteSheet":{"sheetId":sid}} for sid in stages]})
        except Exception: pass
        raise

def main():
    token=os.environ["YANDEX_METRIKA_TOKEN"].strip()
    if not token: raise RuntimeError("Missing authorization")
    y=client(token)
    g=AuthorizedSession(service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/spreadsheets"]))
    base="https://sheets.googleapis.com/v4/spreadsheets/"+os.environ["GA4_SHEET_ID"]
    now=datetime.now(timezone.utc);stamp=now.isoformat()
    today=now.astimezone(ZoneInfo("Europe/Moscow")).date()
    end=today-timedelta(days=1);settled=(today-timedelta(days=2)).isoformat()
    meta=api(g,"GET",base,params={"fields":"sheets(properties(sheetId,title,gridProperties(rowCount,columnCount)))"})
    existing={s["properties"]["title"]:s["properties"] for s in meta["sheets"]}
    old_checks=get_tab(g,base,CHECK) if CHECK in existing else []
    old_detail=get_tab(g,base,DETAIL) if DETAIL in existing else []
    counters={str(c["id"]):c for c in list_counters(y)}
    tasks=[];catalog=[]; checks=[]; preserve=set()
    for market,cid in COUNTERS.items():
        c=counters.get(cid)
        if c is None: raise RuntimeError("Required counter inaccessible: "+market)
        # Direct management endpoint if the list response omitted goals.
        goals=c.get("goals") or api(y,"GET",YANDEX_API+"/management/v1/counter/"+cid+"/goals").get("goals",[])
        active=[]
        for goal in goals:
            gid=str(goal.get("id",""));status=str(goal.get("status",""))
            if not gid.isdigit(): continue
            if status.lower() not in ("","active"): continue
            active.append(gid)
            conditions=goal.get("conditions") or []
            types=sorted({str(x.get("type","")) for x in conditions if isinstance(x,dict)})
            identifiers=[str(x.get("url","")) for x in conditions if isinstance(x,dict) and str(x.get("type","")).lower() in ("action","exact") and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,79}",str(x.get("url","")))]
            catalog.append([market,cid,gid,goal.get("name",""),goal.get("type",""),status,j(types),j(identifiers),stamp])
        if not active: raise RuntimeError("No active goals: "+market)
        active=sorted(set(active),key=int)
        for b in chunks(active,4):
            tasks.append((market,"daily",START.isoformat(),end.isoformat(),"all_goals",b))
        core=[x for x in CORE[market] if x in active]
        if not core: raise RuntimeError("No core goals: "+market)
        # A complete month stays cached once safely settled; recent months are refreshed.
        for lo,hi in months(end):
            for name in DIMS:
                key=(market,lo.isoformat(),hi.isoformat(),name)
                prior=next((x for x in old_checks if len(x)>=12 and x[0]==market and x[2]=="month" and tuple(x[3:6])==key[1:] and x[8]=="OK"),None)
                if hi < today-timedelta(days=7) and prior and any(tuple(x[0:1]+x[3:6])==key for x in old_detail if len(x)>=12 and x[2]=="month"):
                    preserve.add(key);checks.append(prior)
                else:
                    tasks.append((market,"month",lo.isoformat(),hi.isoformat(),name,core))
        # Daily detail for the most recent 35 days, covering same-weekday and 28-day checks.
        lo=max(START,end-timedelta(days=34))
        for name in DIMS:
            tasks.append((market,"recent",lo.isoformat(),end.isoformat(),name,core))
    daily=[];detail=[x for x in old_detail if len(x)>=12 and x[2]=="month" and tuple(x[0:1]+x[3:6]) in preserve]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for task,results in zip(tasks,pool.map(lambda t:recover_task(t,token,stamp,settled),tasks)):
            for rows,check in results:
                checks.append(check)
                (daily if task[1]=="daily" else detail).extend(rows)
                print(task[0],task[1],task[4],check[8],check[10] if check[8]=="ERROR" else "",flush=True)
    tabs={CATALOG:catalog,DAILY:daily,DETAIL:detail,CHECK:checks}
    tabs={k:[HEADERS[k]]+v for k,v in tabs.items()}
    publish(g,base,tabs,existing)
    print("Goal snapshots published privately",flush=True)
    return 2 if any(x[8] in ("ERROR","LIMITED","EMPTY") for x in checks) else 0

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as e:
        print("Goal collector failed safely:",type(e).__name__,flush=True)
        sys.exit(1)
