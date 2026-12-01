import json, os, requests, urllib.parse
os.makedirs("debug", exist_ok=True)
H={"User-Agent":"Mozilla/5.0"}
def get(name,url):
    try:
        r=requests.get(url,headers=H,timeout=20); txt=r.text
        open(f"debug/{name}.json","w").write(txt[:400000])
        print(name,r.status_code,len(txt)); return r.json()
    except Exception as e:
        print(name,"ERR",e); return None
names=["Dusan Vlahovic","Aleksandar Mitrovic","Sergej Milinkovic-Savic","Strahinja Pavlovic","Nikola Jokic","Bogdan Bogdanovic","Nikola Jovic","Novak Djokovic","Hamad Medjedovic","Miomir Kecmanovic"]
for n in names:
    q=urllib.parse.quote(n)
    get("search_"+n.split()[-1], f"https://site.web.api.espn.com/apis/common/v3/search?query={q}&limit=5&type=player")
get("jokic_overview","https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/3112335/overview")
get("jokic_gamelog","https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/3112335/gamelog")
get("jokic_athlete","https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/3112335")
get("den_schedule","https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/7/schedule")
get("atp_scoreboard","https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard")
get("atp_rankings","https://site.api.espn.com/apis/site/v2/sports/tennis/atp/rankings")
get("atp_rankings2","https://sports.core.api.espn.com/v2/sports/tennis/leagues/atp/seasons/2026/types/1/rankings")
