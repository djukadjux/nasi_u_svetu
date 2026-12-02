import json, requests
H={"User-Agent":"Mozilla/5.0"}
def g(u):
    try:
        r=requests.get(u,headers=H,timeout=20); return r.status_code, r.json()
    except Exception as e: return "ERR", str(e)
out={}
for name,u in {"web":"https://site.web.api.espn.com/apis/common/v3/sports/tennis/atp/athletes/296",
 "core":"https://sports.core.api.espn.com/v2/sports/tennis/leagues/atp/athletes/296",
 "core_wta_rank":"https://sports.core.api.espn.com/v2/sports/tennis/leagues/wta/seasons/2026/rankings",
 "rank":"https://site.api.espn.com/apis/site/v2/sports/tennis/atp/rankings"}.items():
    c,j=g(u)
    if name=="rank" and isinstance(j,dict): j=j["rankings"][0]["ranks"][11]
    if name=="web" and isinstance(j,dict): j=j.get("athlete",j)
    out[name]={"status":c,"keys":list(j.keys()) if isinstance(j,dict) else None,
      "country_fields":{k:v for k,v in (j.items() if isinstance(j,dict) else []) if any(x in k.lower() for x in ("flag","citiz","country","birth","nation"))}}
json.dump(out,open("probe_t.json","w"),indent=1,default=str)
