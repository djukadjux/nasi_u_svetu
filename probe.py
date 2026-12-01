import json, os, requests
os.makedirs("debug2", exist_ok=True)
H={"User-Agent":"Mozilla/5.0"}
def get(name,url):
    try:
        r=requests.get(url,headers=H,timeout=20)
        print("==",name,r.status_code,len(r.text),url)
        if r.status_code==200:
            open(f"debug2/{name}.json","w").write(r.text[:2500000]); return r.json()
    except Exception as e: print(name,"ERR",e)
W="https://site.web.api.espn.com/apis/common/v3/sports"
S="https://site.api.espn.com/apis/site/v2/sports"
a=get("vla_athlete1",f"{W}/soccer/athletes/235677")
get("vla_athlete2",f"{W}/soccer/tur.1/athletes/235677")
get("vla_overview",f"{W}/soccer/tur.1/athletes/235677/overview")
get("vla_overview_all",f"{W}/soccer/all/athletes/235677/overview")
get("vla_gamelog",f"{W}/soccer/tur.1/athletes/235677/gamelog")
get("pav_overview",f"{W}/soccer/ita.1/athletes/290375/overview")
get("djo_overview",f"{W}/tennis/atp/athletes/296/overview")
get("djo_athlete",f"{W}/tennis/atp/athletes/296")
get("djo_results",f"{W}/tennis/atp/athletes/296/results")
get("djo_gamelog",f"{W}/tennis/atp/athletes/296/gamelog")
# soccer team schedule: find team id from athlete
for nm in ("vla_athlete2","vla_athlete1"):
    try:
        j=json.load(open(f"debug2/{nm}.json")); t=j["athlete"].get("team") or {}
        print("TEAM",nm,t.get("id"),t.get("displayName"),json.dumps(j["athlete"].get("defaultLeague") or j.get("league"))[:300]); tid=t.get("id")
        if tid:
            get("team_sched_league",f"{S}/soccer/tur.1/teams/{tid}/schedule")
            get("team_sched_fixture",f"{S}/soccer/tur.1/teams/{tid}/schedule?fixture=true")
            get("team_sched_all",f"{S}/soccer/all/teams/{tid}/schedule?fixture=true")
        break
    except Exception as e: print("team err",e)
