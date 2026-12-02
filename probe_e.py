import json, requests
H={"User-Agent":"Mozilla/5.0","Accept":"application/json"}
B="https://api-live.euroleague.net"
out={}
def g(name,u,keep=3000):
    try:
        r=requests.get(u,headers=H,timeout=25)
        try: j=r.json()
        except Exception: j=r.text[:500]
        out[name]={"url":u,"status":r.status_code,"sample":json.dumps(j,ensure_ascii=False)[:keep]}
        return j
    except Exception as e:
        out[name]={"url":u,"err":repr(e)}
for c in ("E","U"):
    for s in (f"{c}2026",f"{c}2025"):
        g(f"clubs_{s}",f"{B}/v2/competitions/{c}/seasons/{s}/clubs",1500)
    g(f"seasons_{c}",f"{B}/v2/competitions/{c}/seasons",800)
cl=g("clubs_E2026_full",f"{B}/v2/competitions/E/seasons/E2026/clubs",200)
code=None
try: code=(cl.get("data") or cl)[0]["code"]
except Exception: pass
out["club_code"]=code
if code:
    g("club_people",f"{B}/v2/competitions/E/seasons/E2026/clubs/{code}/people",4000)
g("people_season",f"{B}/v2/competitions/E/seasons/E2026/people",2500)
gm=g("games",f"{B}/v2/competitions/E/seasons/E2026/games",3500)
g("games_v1",f"{B}/v1/schedules?seasonCode=E2026",800)
g("player_stats_v3",f"{B}/v3/competitions/E/statistics/players/traditional?seasonMode=Single&seasonCode=E2026&statisticMode=PerGame&limit=3",2500)
gc=None
try:
    for x in (gm.get("data") or gm):
        if x.get("played"): gc=x.get("gameCode"); 
except Exception: pass
out["played_gamecode"]=gc
if gc:
    g("v3_game_stats",f"{B}/v3/competitions/E/seasons/E2026/games/{gc}/stats",3500)
    g("live_boxscore",f"https://live.euroleague.net/api/Boxscore?gamecode={gc}&seasoncode=E2026",2500)
json.dump(out,open("probe_e.json","w"),ensure_ascii=False,indent=1)
