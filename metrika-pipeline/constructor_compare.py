"""Aggregate comparison of matched weekends; no visitor-level data."""
import os,sys,json,re
from datetime import datetime,timezone
import requests
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession
from sync_metrika import api_json,domain_filter,ATTRIBUTION,YANDEX_API,write_tabs
from constructor_diagnostics import PATHS,ALL_PATHS,j

DAYS=[("before","2026-11-20","2026-11-22"),("after","2026-11-27","2026-11-29"),("test","2026-11-25","2026-11-25")]
SITES={"ru":("368821033","11882827",["188138434","188138428","188138431","339228907","226776349","285650382"]),"global":("474782469","46387191",["226808507","226808489","226808501","681036548","681036565","226809878","226809994"])}
def ga(g,pid,a,b,paths,dims,metrics):
    body={"dateRanges":[{"startDate":a,"endDate":b}],"dimensions":[{"name":x} for x in dims],"metrics":[{"name":x} for x in metrics],"limit":"10000"}
    if paths:
        body["dimensionFilter"]={"filter":{"fieldName":"pagePath","inListFilter":{"values":paths,"caseSensitive":True}}}
    data=api_json(g,"POST","https://analyticsdata.googleapis.com/v1beta/properties/"+pid+":runReport",json=body)
    if data.get("rowCount",0)>10000: raise RuntimeError("row limit")
    meta=data.get("metadata",{})
    flags=[k for k in ("subjectToThresholding","dataLossFromOtherRow","samplingMetadatas") if meta.get(k)]
    return [([v["value"] for v in r["dimensionValues"]],[float(v["value"]) for v in r["metricValues"]]) for r in data.get("rows",[])],flags

def mf(site,paths):
    return domain_filter(site)+(" AND EXISTS(ym:pv:URLPath=.("+",".join("'"+p+"'" for p in paths)+"))" if paths else "")
def met(y,cid,a,b,flt,dims,metrics):
    params={"ids":cid,"date1":a,"date2":b,"metrics":",".join(metrics),"accuracy":"full","attribution":ATTRIBUTION,"filters":flt,"limit":10000,"lang":"ru","include_undefined":"true"}
    if dims: params["dimensions"]=",".join(dims)
    d=api_json(y,"GET",YANDEX_API+"/stat/v1/data",params=params)
    if d.get("total_rows",0)>10000: raise RuntimeError("row limit")
    return [([str(x.get("name") or "") for x in r["dimensions"]],r["metrics"]) for r in d.get("data",[])], [k for k in ("sampled","data_lag") if d.get(k)]
def main():
    stamp=datetime.now(timezone.utc).isoformat()
    g=AuthorizedSession(service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/analytics.readonly"]))
    y=requests.Session();y.headers["Authorization"]="OAuth "+os.environ["YANDEX_METRIKA_TOKEN"]
    out=[["system","site","period","segment","report","dimensionsJSON","metricsJSON","fetchedAtUTC"]]
    checks=[["system","site","period","segment","report","status","rows","notes","fetchedAtUTC"]]
    def run(system,site,p,seg,name,dims,metrics,fn):
        try:
            rows,flags=fn()
            for d,m in rows:
                out.append([system,site,p,seg,name,j(dict(zip(dims,d))),j(dict(zip(metrics,m))),stamp])
            checks.append([system,site,p,seg,name,"LIMITED" if flags else "OK",len(rows),",".join(flags),stamp])
        except Exception as e:
            checks.append([system,site,p,seg,name,"ERROR",0,str(e) if type(e).__name__=="ApiError" else type(e).__name__,stamp])
    for site,(pid,cid,goals) in SITES.items():
        for p,a,b in DAYS:
            for seg,paths in [("site",None),("all",ALL_PATHS),("constructors",PATHS["iphone18"]+PATHS["duo"])]+list(PATHS.items()):
                if p=="test" and seg not in ("site","iphone18","duo"): continue
                dm=["date"]; mm=["sessions","engagedSessions","screenPageViews","activeUsers","keyEvents"]
                run("GA4",site,p,seg,"daily",dm,mm,lambda:ga(g,pid,a,b,paths,dm,mm))
                if seg in ("site","iphone18","duo","landing"):
                    dm=["date","eventName"];mm=["eventCount","keyEvents"]
                    run("GA4",site,p,seg,"events",dm,mm,lambda:ga(g,pid,a,b,paths,dm,mm))
                dm=["ym:s:date"];mm=["ym:s:visits","ym:s:users","ym:s:pageviews","ym:s:bounceRate","ym:s:avgVisitDurationSeconds"]
                run("Metrika",site,p,seg,"daily",dm,mm,lambda:met(y,cid,a,b,mf(site,paths),dm,mm))
                for i in range(0,len(goals),4):
                    mm=["ym:s:visits"]+["ym:s:goal"+v+"visits" for v in goals[i:i+4]]
                    run("Metrika",site,p,seg,"goals_"+str(i//4+1),dm,mm,lambda:met(y,cid,a,b,mf(site,paths),dm,mm))
                if p=="test" and seg in ("site","iphone18"):
                    for dim in ("ym:s:regionCountry","ym:s:regionArea"):
                        dm=[dim];mm=["ym:s:visits","ym:s:goal"+goals[0]+"visits"]
                        run("Metrika",site,p,seg,dim,dm,mm,lambda:met(y,cid,a,b,mf(site,paths),dm,mm))
    write_tabs(g,os.environ["GA4_SHEET_ID"],{"Metrika_ConstructorCompare":out,"Metrika_ConstructorCompareChecks":checks})
    print("Comparison export complete; check private tab for errors")
    return 2 if any(r[5]=="ERROR" for r in checks[1:]) else 0
if __name__=="__main__":sys.exit(main())
