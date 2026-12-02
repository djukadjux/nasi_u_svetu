import json, requests
H={"User-Agent":"Mozilla/5.0","Accept":"application/json"}
out={}
g=requests.get("https://api-live.euroleague.net/v2/competitions/U/seasons/U2026/games",headers=H,timeout=25).json()["data"]
pl=[x for x in g if x.get("played")]; gc=pl[-1]["gameCode"] if pl else None; out["gc"]=gc; out["n_played"]=len(pl)
for name,u in {"live_box":f"https://live.euroleague.net/api/Boxscore?gamecode={gc}&seasoncode=U2026",
               "v3":f"https://api-live.euroleague.net/v3/competitions/U/seasons/U2026/games/{gc}/stats",
               "v3_E":"https://api-live.euroleague.net/v3/competitions/E/seasons/E2026/games/2/stats"}.items():
    r=requests.get(u,headers=H,timeout=25); out[name]={"status":r.status_code,"len":len(r.text),"head":r.text[:300]}
    try:
        j=r.json()
        if name.startswith("v3"):
            p0=j["local"]["players"][0]; out[name]["player_keys"]=list(p0.keys()); out[name]["stats"]=p0.get("stats"); out[name]["code"]=p0["player"]["person"]["code"]
    except Exception as e: out[name]["parse_err"]=repr(e)
json.dump(out,open("probe_u.json","w"),indent=1,ensure_ascii=False)
