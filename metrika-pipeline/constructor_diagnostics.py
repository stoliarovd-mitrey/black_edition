"""Aggregate-only constructor diagnostics; no visitor IDs or form payloads."""
import json
import os
import sys
import time
import re
from collections import defaultdict
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
import requests
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession
from sync_metrika import api_json, domain_filter, ATTRIBUTION, YANDEX_API

PATHS = {
    "landing": ["/constructor", "/constructor/"],
    "iphone18": ["/catalog/custom-iphone/constructor", "/catalog/custom-iphone/constructor/", "/catalog/custom-iphone/contructor", "/catalog/custom-iphone/contructor/"],
    "duo": ["/collections/zodiac/contructor", "/collections/zodiac/contructor/", "/collections/zodiac/constructor", "/collections/zodiac/constructor/"],
}
ALL_PATHS = [p for v in PATHS.values() for p in v]
HOSTS = {"caviar-phones.ru", "caviar-phone.ru", "www.caviar-phones.ru", "www.caviar-phone.ru"}
GOALS = {
    "messenger": "188138428", "phone_click": "188138431", "form_auto": "188138434",
    "bespoke_submit": "226776349", "design_submit": "285650382",
    "whatsapp": "326494206", "telegram": "326494245", "contact_sent": "339228907",
    "chat": "488935007", "price_submit": "226778551",
}
def j(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

def path_group(path):
    for name, paths in PATHS.items():
        if path in paths:
            return name
    return "other"

def ref_group(raw):
    if not raw or raw == "(not set)":
        return "none_or_not_set"
    try:
        u = urlsplit(raw)
        if u.hostname not in HOSTS:
            return "external"
        p = u.path
        g = path_group(p)
        if g != "other":
            return g
        if p == "/":
            return "homepage"
        if p.startswith("/catalog/"):
            return "catalog_other"
        if p.startswith("/collections/"):
            return "collection_or_product"
        if p.startswith("/bespoke") or p.startswith("/individual-design"):
            return "bespoke_other"
        if p.startswith("/info/news"):
            return "news"
        return "internal_other"
    except ValueError:
        return "unknown"

def source_group(raw):
    s = raw.lower()
    if "yandex" in s or re.match(r"^ya([./ ]|$)", s):
        return "yandex_paid" if re.search(r"cpc|ppc|paid",s) else "yandex_other"
    if "google" in s:
        return "google_paid" if re.search(r"cpc|ppc|paid",s) else "google_other"
    if "instagram" in s or "insta" in s or s.startswith("ig /"):
        return "instagram"
    if "(direct)" in s:
        return "direct"
    if "telegram" in s or "t.me" in s:
        return "telegram"
    if "email" in s or "unisender" in s:
        return "email"
    return "other"

def ga_report(client, dimensions, metrics, start, end):
    rows, offset, flags = [], 0, set()
    while True:
        body = {
            "dateRanges":[{"startDate":start,"endDate":end}],
            "dimensions":[{"name": x} for x in dimensions],
            "metrics":[{"name": x} for x in metrics],
            "dimensionFilter":{"filter":{"fieldName":"pagePath","inListFilter":{"values":ALL_PATHS,"caseSensitive":True}}},
            "limit":"10000","offset":str(offset),
        }
        data = api_json(client,"POST","https://analyticsdata.googleapis.com/v1beta/properties/368821033:runReport",json=body)
        meta = data.get("metadata",{})
        for key in ("subjectToThresholding","dataLossFromOtherRow","samplingMetadatas"):
            if meta.get(key):
                flags.add(key)
        page = data.get("rows",[])
        for row in page:
            rows.append(([v.get("value","") for v in row["dimensionValues"]],
                         [float(v.get("value","0")) for v in row["metricValues"]]))
        offset += len(page)
        if not page or offset >= int(data.get("rowCount",offset)):
            return rows, sorted(flags)
        if offset >= 100000:
            raise RuntimeError("GA report exceeds safe row limit")

def met_report(client, dims, metrics, start, end, segment):
    rows, offset, flags = [], 1, set()
    while True:
        params={"ids":"11882827","date1":start,"date2":end,"dimensions":",".join(dims),
                "metrics":",".join(metrics),"accuracy":"full","attribution":ATTRIBUTION,
                "filters":segment,"limit":10000,"offset":offset,"lang":"ru","include_undefined":"true"}
        data=api_json(client,"GET",YANDEX_API+"/stat/v1/data",params=params)
        if data.get("sampled"):
            flags.add("sampled")
        if data.get("data_lag"):
            flags.add("data_lag")
        page=data.get("data",[])
        for row in page:
            rows.append(([str(v.get("name") or "") for v in row["dimensions"]],row["metrics"]))
        offset += len(page)
        if not page or offset > int(data.get("total_rows",len(rows))):
            return rows, sorted(flags)
        if offset > 100000:
            raise RuntimeError("Metrika report exceeds safe row limit")

def page_segment(paths):
    # Visit-level segment; goal might be reached on another page in the same visit.
    values=",".join("'" + p + "'" for p in paths)
    return domain_filter("ru") + " AND EXISTS(ym:pv:URLPath=.(" + values + "))"

def write_tabs(session, spreadsheet_id, tabs):
    """Stage complete snapshots, then replace only pipeline-owned tab ranges."""
    base = "https://sheets.googleapis.com/v4/spreadsheets/" + spreadsheet_id
    meta = api_json(session, "GET", base, params={"fields": "sheets(properties(sheetId,title,gridProperties))"})
    existing = {s["properties"]["title"]: s["properties"] for s in meta["sheets"]}
    stages, requests = [], []
    stamp = str(int(time.time()))
    for n, (title, values) in enumerate(tabs.items()):
        if title not in {"Constructor_GA4", "Constructor_Metrika", "Constructor_Checks"}:
            raise ValueError("Unsafe destination")
        width = max(map(len, values))
        stage_title = "_ConstructorStage_" + stamp + "_" + str(n)
        result = api_json(session, "POST", base + ":batchUpdate", json={"requests": [{"addSheet": {"properties": {
            "title": stage_title, "hidden": True,
            "gridProperties": {"rowCount": len(values), "columnCount": width},
        }}}]})
        stage_id = result["replies"][0]["addSheet"]["properties"]["sheetId"]
        stages.append(stage_id)
        for i in range(0, len(values), 300):
            api_json(session, "POST", base + "/values:batchUpdate", json={"valueInputOption": "RAW", "data": [{
                "range": "'" + stage_title + "'!A" + str(i + 1), "values": values[i:i+300],
            }]})
        if title not in existing:
            result = api_json(session, "POST", base + ":batchUpdate", json={"requests": [{"addSheet": {"properties": {
                "title": title, "gridProperties": {"rowCount": max(100, len(values)), "columnCount": width, "frozenRowCount": 1},
            }}}]})
            existing[title] = result["replies"][0]["addSheet"]["properties"]
        dest = existing[title]
        grid = dest["gridProperties"]
        if grid["rowCount"] < len(values) or grid["columnCount"] < width:
            requests.append({"updateSheetProperties": {"properties": {"sheetId": dest["sheetId"], "gridProperties": {
                "rowCount": max(grid["rowCount"], len(values)), "columnCount": max(grid["columnCount"], width),
            }}, "fields": "gridProperties.rowCount,gridProperties.columnCount"}})
        requests.append({"repeatCell": {"range": {"sheetId": dest["sheetId"]}, "cell": {}, "fields": "userEnteredValue"}})
        requests.append({"copyPaste": {"source": {"sheetId": stage_id, "startRowIndex": 0, "endRowIndex": len(values), "startColumnIndex": 0, "endColumnIndex": width},
            "destination": {"sheetId": dest["sheetId"], "startRowIndex": 0, "endRowIndex": len(values), "startColumnIndex": 0, "endColumnIndex": width}, "pasteType": "PASTE_VALUES"}})
    requests.extend({"deleteSheet": {"sheetId": s}} for s in stages)
    api_json(session, "POST", base + ":batchUpdate", json={"requests": requests})



def main():
    now=datetime.now(timezone.utc)
    today=now.astimezone(ZoneInfo("Europe/Moscow")).date()
    start=max(date(2026,11,1), today-timedelta(days=60)).isoformat()
    end=(today-timedelta(days=1)).isoformat()
    settled=(today-timedelta(days=2)).isoformat()
    stamp=now.isoformat()
    cred=service_account.Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
        scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/analytics.readonly"])
    google=AuthorizedSession(cred)
    checks=[["fetchedAtUTC","system","report","segment","startDate","endDate","settledThrough","status","rows","notes"]]
    ga=[["date","report","pagePath","dimension","metricsJSON","status","fetchedAtUTC"]]
    met=[["date","report","segment","dimension","metricsJSON","status","fetchedAtUTC"]]
    failed=False
    def check(system,report,segment,rows,flags,error=None):
        nonlocal failed
        status="ERROR" if error else "LIMITED" if flags else "OK" if rows else "EMPTY"
        failed |= bool(error)
        checks.append([stamp,system,report,segment,start,end,settled,status,len(rows),error or ",".join(flags)])
        print(system+" "+report+" "+segment+" "+status,flush=True)
    def status(day):
        return "OK" if day<=settled else "PRELIMINARY"
    configs=[
        ("pages",["date","pagePath"],["screenPageViews","activeUsers","sessions","engagedSessions","userEngagementDuration"]),
        ("devices",["date","pagePath","deviceCategory"],["screenPageViews","sessions","engagedSessions"]),
        ("sources",["date","pagePath","sessionSourceMedium"],["screenPageViews","sessions","engagedSessions"]),
        ("events",["date","pagePath","eventName"],["eventCount","keyEvents"]),
        ("referrers",["date","pagePath","pageReferrer"],["screenPageViews"]),
    ]
    for name,dims,metrics in configs:
        try:
            rows,flags=ga_report(google,dims,metrics,start,end)
            acc=defaultdict(lambda:[0.0]*len(metrics))
            for d,m in rows:
                day=d[0][:4]+"-"+d[0][4:6]+"-"+d[0][6:8]
                p=d[1]
                label=d[2] if len(d)>2 else ""
                if name=="referrers": label=ref_group(label)
                if name=="sources": label=source_group(label)
                if name=="events" and not re.fullmatch(r"[\w-]{1,80}",label): label="other_event"
                a=acc[(day,p,label)]
                for i,v in enumerate(m): a[i]+=v
            for (day,p,label),m in sorted(acc.items()):
                ga.append([day,name,p,label,j(dict(zip(metrics,m))),status(day),stamp])
            check("GA4",name,"all_pages",rows,flags)
        except Exception as e:
            check("GA4",name,"all_pages",[],[],str(e) if type(e).__name__=="ApiError" else type(e).__name__)
    token=os.environ.get("YANDEX_METRIKA_TOKEN","").strip()
    if token:
        yc=requests.Session()
        yc.headers["Authorization"]="OAuth "+token
        basic=["ym:s:visits","ym:s:users","ym:s:pageviews","ym:s:bounceRate","ym:s:pageDepth","ym:s:avgVisitDurationSeconds"]
        tasks=[("daily","site",["ym:s:date"],basic,domain_filter("ru")),
               ("sources","site",["ym:s:date","ym:s:<attribution>TrafficSource","ym:s:<attribution>SourceEngine"],["ym:s:visits","ym:s:pageviews","ym:s:bounceRate"],domain_filter("ru"))]
        goals=list(GOALS.values())
        for seg,flt in [("site",domain_filter("ru"))]+[(k,page_segment(v)) for k,v in PATHS.items()]:
            if seg!="site": tasks.append(("daily",seg,["ym:s:date"],basic,flt))
            for i in range(0,len(goals),4):
                metrics=["ym:s:visits"]+["ym:s:goal"+g+"visits" for g in goals[i:i+4]]
                tasks.append(("goals_"+str(i//4+1),seg,["ym:s:date"],metrics,flt))
        for name,seg,dims,metrics,flt in tasks:
            try:
                rows,flags=met_report(yc,dims,metrics,start,end,flt)
                for d,m in rows:
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",d[0]): continue
                    met.append([d[0],name,seg," / ".join(d[1:]),j(dict(zip(metrics,m))),status(d[0]),stamp])
                check("Metrika",name,seg,rows,flags)
            except Exception as e:
                check("Metrika",name,seg,[],[],str(e) if type(e).__name__=="ApiError" else type(e).__name__)
    else:
        check("Metrika","authorization","site",[],[],"Missing repository authorization secret")
    # A fresh snapshot, including explicit failed checks. No legacy rows masquerade as fresh.
    write_tabs(google,os.environ["GA4_SHEET_ID"],{"Constructor_GA4":ga,"Constructor_Metrika":met,"Constructor_Checks":checks})
    return 2 if failed else 0

if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("Constructor diagnostics failed safely: "+type(e).__name__)
        sys.exit(1)
