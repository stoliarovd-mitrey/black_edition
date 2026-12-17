"""Exact-period aggregate diagnostics for both Caviar constructor versions."""
import os,json,re,sys
from datetime import date,datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account
from sync_goals import api,client,publish,HEADERS,COUNTERS,clean
from sync_metrika import YANDEX_API,ATTRIBUTION,domain_filter
from constructor_diagnostics import PATHS,ALL_PATHS,source_group

START="2026-12-07"
END="2026-12-16"
PROPS={"ru":"368821033","global":"474782469"}
TZ={"ru":"Europe/Moscow","global":"America/Los_Angeles"}
GOALS={"ru":{"form":"188138434","contact":"339228907","messenger":"188138428","phone":"188138431","whatsapp":"326494206","telegram":"326494245","max":"557445800","atelier":"226776349","design":"285650382","price":"226778551","bespoke":"497631961","ready_design":"497632328","constructor_visit":"681036331","constructor_open":"681036350","constructor_submit":"681036387","constructor_download":"681036454","conversion":"579631428"},
"global":{"form":"226808507","messenger":"226808489","phone":"226808501","whatsapp":"284349655","telegram":"284349950","atelier":"226809994","design":"226809878","price":"309816602","constructor_visit":"681036546","constructor_open":"681036548","constructor_submit":"681036565","constructor_download":"681036568","conversion":"681036661"}}
SEGMENTS={"site":None,"all":ALL_PATHS,**PATHS}
DATA="RU_ConstructorDec0716"
CHECK="RU_ConstructorDec0716Checks"
HEADERS[DATA]=["market","system","segment","report","date","dimension","metricsJSON","status","fetchedAtUTC"]
HEADERS[CHECK]=["market","system","segment","report","startDate","endDate","settledThrough","status","rows","note","fetchedAtUTC"]
def j(x):return json.dumps(x,ensure_ascii=False,separators=(",",":"))

def ga(s,market,paths,report,end):
    dims=["date"]; metrics=["sessions","engagedSessions","screenPageViews","activeUsers","keyEvents","userEngagementDuration"]
    field="pagePath"
    if report=="entry":
        field="landingPage";metrics=["sessions","engagedSessions","keyEvents"]
    if report=="referrers":dims+=["pageReferrer"];metrics=["screenPageViews"]
    if report=="events":dims+=["eventName"];metrics=["eventCount","keyEvents"]
    if report=="sources":dims+=["sessionSourceMedium"];metrics=["sessions","engagedSessions"]
    if report=="devices":dims+=["deviceCategory"];metrics=["sessions","engagedSessions"]
    if report=="country":dims+=["country"];metrics=["sessions","engagedSessions"]
    body={"dateRanges":[{"startDate":START,"endDate":end}],"dimensions":[{"name":d} for d in dims],"metrics":[{"name":m} for m in metrics],"limit":"10000"}
    if paths:body["dimensionFilter"]={"filter":{"fieldName":field,"inListFilter":{"values":paths,"caseSensitive":True}}}
    rows=[];offset=0;flags=set()
    while True:
        body["offset"]=str(offset)
        a=api(s,"POST","https://analyticsdata.googleapis.com/v1beta/properties/"+PROPS[market]+":runReport",json=body)
        for f in ("subjectToThresholding","dataLossFromOtherRow","samplingMetadatas"):
            if a.get("metadata",{}).get(f):flags.add(f)
        page=a.get("rows",[])
        for r in page:
            d=[v.get("value","") for v in r["dimensionValues"]];day=d[0][:4]+"-"+d[0][4:6]+"-"+d[0][6:8]
            label=d[1] if len(d)>1 else ""
            if report=="referrers":
                try:
                    u=urlsplit(label); p=u.path.rstrip("/")
                    label=("landing" if p=="/constructor" else "home" if not p else "catalog" if p.startswith("/catalog") else "collection" if p.startswith("/collections") else "other_internal") if u.hostname in ("caviar-phones.ru","www.caviar-phones.ru","caviar-phone.ru","www.caviar-phone.ru") else ("empty" if not label else "external")
                except ValueError:label="other"
            if report=="sources":label=source_group(label)
            if report=="events" and not re.fullmatch(r"[\w-]{1,80}",label):label="other_event"
            rows.append((day,clean(label,dims[-1]) if label else "",[float(v.get("value","0")) for v in r["metricValues"]]))
        offset+=len(page)
        if offset>=int(a.get("rowCount",offset)):break
        if not page or offset>100000:raise RuntimeError("Incomplete GA4 pagination")
    return rows,metrics,flags

def met(s,market,paths,report,end):
    dims=["ym:s:date"]
    if report=="daily":metrics=["ym:s:visits","ym:s:users","ym:s:pageviews","ym:s:bounceRate","ym:s:pageDepth","ym:s:avgVisitDurationSeconds"]
    elif report.startswith("goals_"):
        names=list(GOALS[market]);i=int(report.split("_")[1])*4
        metrics=["ym:s:visits"]+["ym:s:goal"+GOALS[market][n]+"visits" for n in names[i:i+4]]
    else:
        metrics=["ym:s:visits"]
        if report=="sources":dims+=["ym:s:<attribution>TrafficSource"]
        if report=="country":dims+=["ym:s:regionCountry"]
        if report=="devices":dims+=["ym:s:deviceCategory"]
    flt=domain_filter(market)
    if paths:flt+=" AND EXISTS(ym:pv:URLPath=.("+",".join("'"+p+"'" for p in paths)+"))"
    offset=1;rows=[];flags=set()
    while True:
        a=api(s,"GET",YANDEX_API+"/stat/v1/data",params={"ids":COUNTERS[market],"date1":START,"date2":end,"dimensions":",".join(dims),"metrics":",".join(metrics),"accuracy":"full","attribution":ATTRIBUTION,"filters":flt,"limit":10000,"offset":offset,"lang":"ru","include_undefined":"true"})
        for f in ("sampled","data_lag","total_rows_rounded","contains_sensitive_data"):
            if a.get(f):flags.add(f)
        page=a.get("data",[])
        for r in page:
            d=[v.get("name","") for v in r["dimensions"]];rows.append((d[0],clean(d[1],dims[-1]) if len(d)>1 else "",r["metrics"]))
        offset+=len(page)
        if offset>int(a.get("total_rows",len(rows))):break
        if not page or offset>100000:raise RuntimeError("Incomplete Metrika pagination")
    return rows,metrics,flags

def main():
    now=datetime.now(timezone.utc);stamp=now.isoformat()
    creds=json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]);token=os.environ["YANDEX_METRIKA_TOKEN"]
    def google():return AuthorizedSession(service_account.Credentials.from_service_account_info(creds,scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/analytics.readonly"]))
    tasks=[]
    for market in ("ru",):
        for seg,paths in SEGMENTS.items():
            for r in ["daily"]+([] if seg=="site" else ["entry","events","referrers"]):
                tasks.append((market,"GA4",seg,paths,r))
            for r in ["daily"]+["goals_"+str(i) for i in range((len(GOALS[market])+3)//4)]:
                tasks.append((market,"Metrika",seg,paths,r))
    def run(task):
        market,system,seg,paths,r=task
        tz=TZ[market] if system=="GA4" else "Europe/Moscow"
        today=now.astimezone(ZoneInfo(tz)).date()
        end=min(END,(today-timedelta(days=1)).isoformat());settled=min(END,(today-timedelta(days=2)).isoformat())
        s=google() if system=="GA4" else client(token)
        try:
            rows,metrics,flags=(ga if system=="GA4" else met)(s,market,paths,r,end)
            groups=defaultdict(lambda:[0]*len(metrics))
            for day,label,values in rows:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",str(day)) or len(values)!=len(metrics) or any(v is None for v in values):raise RuntimeError("Invalid report row")
                for i,v in enumerate(values):groups[(day,label)][i]+=v
            out=[[market,system,seg,r,day,label,j(dict(zip(metrics,values))),"LIMITED" if flags else "OK" if day<=settled else "PRELIMINARY",stamp] for (day,label),values in sorted(groups.items())]
            check=[market,system,seg,r,START,end,settled,"LIMITED" if flags else "OK" if out else "EMPTY",len(out),",".join(sorted(flags)),stamp]
        except Exception as e:
            out=[];check=[market,system,seg,r,START,end,settled,"ERROR",0,str(e) if type(e).__name__=="ApiError" else type(e).__name__,stamp]
        finally:s.close()
        return out,check
    data=[HEADERS[DATA]];checks=[HEADERS[CHECK]]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for out,check in pool.map(run,tasks):
            data.extend(out);checks.append(check);print(*check[:4],check[7],check[9],flush=True)
    g=google();base="https://sheets.googleapis.com/v4/spreadsheets/"+os.environ["GA4_SHEET_ID"]
    meta=api(g,"GET",base,params={"fields":"sheets(properties(sheetId,title,gridProperties(rowCount,columnCount)))"})
    publish(g,base,{DATA:data,CHECK:checks},{s["properties"]["title"]:s["properties"] for s in meta["sheets"]})
    print("Exact period published",len(data)-1,flush=True)
    return 2 if any(x[7]=="ERROR" for x in checks[1:]) else 0
if __name__=="__main__":sys.exit(main())
