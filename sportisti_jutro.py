"""
Jutarnji pregled srpskih sportista: ucinak na poslednjoj utakmici + sledeci mec.

Izvori:
  - Fudbal:  API-Football  (https://dashboard.api-football.com)  -> APISPORTS_KEY
  - NBA:     API-NBA       (isti nalog i isti kljuc kao API-Football)
  - Tenis:   balldontlie ATP (https://app.balldontlie.io)          -> BALLDONTLIE_KEY
             (za meceve treba ALL-STAR plan; besplatni daje samo igrace i rang-liste)

Pokretanje:
  export APISPORTS_KEY=...       (Windows: set APISPORTS_KEY=...)
  export BALLDONTLIE_KEY=...
  python sportisti_jutro.py                       -> pravi data/YYYY-MM-DD.json i data/latest.json
  python sportisti_jutro.py --nadji fudbal Vlahovic
  python sportisti_jutro.py --nadji tim Juventus
  python sportisti_jutro.py --nadji kosarka Jokic
  python sportisti_jutro.py --nadji tenis Djokovic
"""

import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import requests

OSNOVA = Path(__file__).parent
FUDBAL_URL = "https://v3.football.api-sports.io"
NBA_URL = "https://v2.nba.api-sports.io"
TENIS_URL = "https://api.balldontlie.io/atp/v1"


# ---------------------------------------------------------------- pomocne

def sezona_danas():
    """API-Sports oznacava sezonu godinom pocetka (2026 = sezona 2026/27)."""
    d = date.today()
    return d.year if d.month >= 7 else d.year - 1


def apisports(baza, putanja, **params):
    kljuc = os.environ.get("APISPORTS_KEY")
    if not kljuc:
        raise RuntimeError("Nije postavljen APISPORTS_KEY")
    r = requests.get(f"{baza}{putanja}", params=params,
                     headers={"x-apisports-key": kljuc}, timeout=20)
    r.raise_for_status()
    podaci = r.json()
    if podaci.get("errors"):
        raise RuntimeError(f"API greska {putanja}: {podaci['errors']}")
    return podaci.get("response", [])


def balldontlie(putanja, **params):
    kljuc = os.environ.get("BALLDONTLIE_KEY")
    if not kljuc:
        raise RuntimeError("Nije postavljen BALLDONTLIE_KEY")
    r = requests.get(f"{TENIS_URL}{putanja}", params=params,
                     headers={"Authorization": kljuc}, timeout=20)
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------- fudbal

def fudbal(igrac):
    pid, tid = igrac["player_id"], igrac["team_id"]
    rezultat = {"ime": igrac["ime"], "sport": "fudbal"}

    # Poslednja odigrana utakmica tima
    poslednja = apisports(FUDBAL_URL, "/fixtures", team=tid, last=1)
    if poslednja:
        f = poslednja[0]
        dom, gost = f["teams"]["home"], f["teams"]["away"]
        rezultat["poslednja"] = {
            "datum": f["fixture"]["date"],
            "takmicenje": f["league"]["name"],
            "mec": f"{dom['name']} {f['goals']['home']}:{f['goals']['away']} {gost['name']}",
        }
        # Statistika igraca na toj utakmici
        timovi = apisports(FUDBAL_URL, "/fixtures/players", fixture=f["fixture"]["id"], team=tid)
        stat = None
        for t in timovi:
            for p in t["players"]:
                if p["player"]["id"] == pid:
                    stat = p["statistics"][0]
        if stat is None or not stat["games"].get("minutes"):
            rezultat["poslednja"]["ucinak"] = "nije igrao"
        else:
            rezultat["poslednja"]["ucinak"] = {
                "minuta": stat["games"]["minutes"],
                "ocena": stat["games"].get("rating"),
                "golovi": stat["goals"].get("total") or 0,
                "asistencije": stat["goals"].get("assists") or 0,
                "suteva_u_okvir": stat["shots"].get("on") or 0,
                "zuti": stat["cards"].get("yellow") or 0,
                "crveni": stat["cards"].get("red") or 0,
            }

    # Sledeca utakmica
    sledeca = apisports(FUDBAL_URL, "/fixtures", team=tid, next=1)
    if sledeca:
        f = sledeca[0]
        rezultat["sledeca"] = {
            "datum": f["fixture"]["date"],
            "takmicenje": f["league"]["name"],
            "mec": f"{f['teams']['home']['name']} - {f['teams']['away']['name']}",
        }
    return rezultat


# ---------------------------------------------------------------- NBA

def nba(igrac):
    pid, tid = igrac["player_id"], igrac["team_id"]
    sezona = sezona_danas()
    rezultat = {"ime": igrac["ime"], "sport": "kosarka (NBA)"}

    statistike = apisports(NBA_URL, "/players/statistics", id=pid, season=sezona)
    if statistike:
        s = max(statistike, key=lambda x: x["game"]["id"])  # najnovija utakmica
        utakmica = apisports(NBA_URL, "/games", id=s["game"]["id"])
        g = utakmica[0] if utakmica else None
        rezultat["poslednja"] = {
            "datum": g["date"]["start"] if g else None,
            "mec": (f"{g['teams']['home']['name']} {g['scores']['home']['points']}:"
                    f"{g['scores']['visitors']['points']} {g['teams']['visitors']['name']}") if g else None,
            "ucinak": {
                "minuta": s.get("min"),
                "poeni": s.get("points"),
                "skokovi": s.get("totReb"),
                "asistencije": s.get("assists"),
                "ukradene": s.get("steals"),
                "blokade": s.get("blocks"),
                "sut_iz_igre": f"{s.get('fgm')}/{s.get('fga')}",
                "trojke": f"{s.get('tpm')}/{s.get('tpa')}",
                "plus_minus": s.get("plusMinus"),
            },
        }

    # Sledeca: prva neodigrana utakmica tima u sezoni
    sada = datetime.now(timezone.utc).isoformat()
    utakmice = apisports(NBA_URL, "/games", team=tid, season=sezona)
    buduce = [g for g in utakmice if g["status"]["short"] == 1 and g["date"]["start"] > sada]
    if buduce:
        g = min(buduce, key=lambda x: x["date"]["start"])
        rezultat["sledeca"] = {
            "datum": g["date"]["start"],
            "mec": f"{g['teams']['visitors']['name']} @ {g['teams']['home']['name']}",
        }
    return rezultat


# ---------------------------------------------------------------- tenis

ZAVRSEN = {"post", "final", "finished", "completed", "retired", "walkover"}


def tenis(igrac):
    pid = igrac["player_id"]
    rezultat = {"ime": igrac["ime"], "sport": "tenis"}

    rang = balldontlie("/rankings", **{"player_ids[]": pid}).get("data", [])
    if rang:
        rezultat["rang"] = {"pozicija": rang[0]["rank"], "bodovi": rang[0]["points"]}

    mecevi = []
    for sezona in (date.today().year, date.today().year - 1):
        mecevi = balldontlie("/matches", season=sezona, per_page=100,
                             **{"player_ids[]": pid}).get("data", [])
        if mecevi:
            break

    def kada(m):
        return m.get("scheduled_time") or m["tournament"].get("start_date") or ""

    zavrseni = [m for m in mecevi if m.get("winner") or
                str(m.get("status_state", "")).lower() in ZAVRSEN]
    buduci = [m for m in mecevi if m not in zavrseni and not m.get("is_live")]

    if zavrseni:
        m = max(zavrseni, key=kada)
        protivnik = m["player2"] if m["player1"]["id"] == pid else m["player1"]
        rezultat["poslednja"] = {
            "datum": kada(m),
            "turnir": m["tournament"]["name"],
            "runda": m.get("round"),
            "protivnik": f"{protivnik.get('first_name', '')} {protivnik.get('last_name', '')}".strip(),
            "rezultat": m.get("score"),
            "pobeda": bool(m.get("winner")) and m["winner"]["id"] == pid,
        }
    if buduci:
        m = min(buduci, key=kada)
        protivnik = m["player2"] if m["player1"]["id"] == pid else m["player1"]
        rezultat["sledeca"] = {
            "datum": kada(m) or m.get("not_before_text"),
            "turnir": m["tournament"]["name"],
            "runda": m.get("round"),
            "protivnik": f"{(protivnik or {}).get('first_name', '')} {(protivnik or {}).get('last_name', '')}".strip() or "TBD",
        }
    return rezultat


# ---------------------------------------------------------------- trazenje ID-eva

def nadji(vrsta, upit):
    if vrsta == "fudbal":
        for p in apisports(FUDBAL_URL, "/players/profiles", search=upit):
            p = p["player"]
            print(f"player_id={p['id']:<8} {p['name']}  ({p.get('nationality')}, rodjen {p['birth']['date']})")
    elif vrsta == "tim":
        for t in apisports(FUDBAL_URL, "/teams", search=upit):
            print(f"team_id={t['team']['id']:<6} {t['team']['name']}  ({t['team']['country']})")
    elif vrsta == "kosarka":
        for p in apisports(NBA_URL, "/players", search=upit):
            print(f"player_id={p['id']:<6} {p['firstname']} {p['lastname']}")
        print("team_id za NBA: python sportisti_jutro.py --nadji nba_tim Denver")
    elif vrsta == "nba_tim":
        for t in apisports(NBA_URL, "/teams", search=upit):
            print(f"team_id={t['id']:<4} {t['name']}")
    elif vrsta == "tenis":
        for p in balldontlie("/players", search=upit).get("data", []):
            print(f"player_id={p['id']:<8} {p.get('first_name')} {p.get('last_name')}  ({p.get('country')})")
    else:
        print("Vrsta mora biti: fudbal, tim, kosarka, nba_tim, tenis")


# ---------------------------------------------------------------- glavni tok

def main():
    if len(sys.argv) >= 4 and sys.argv[1] == "--nadji":
        nadji(sys.argv[2], " ".join(sys.argv[3:]))
        return

    igraci = json.loads((OSNOVA / "igraci.json").read_text(encoding="utf-8"))
    obrade = [("fudbal", fudbal, ["player_id", "team_id"]),
              ("kosarka_nba", nba, ["player_id", "team_id"]),
              ("tenis", tenis, ["player_id"])]

    izvestaj = {"generisano": datetime.now(timezone.utc).isoformat(), "sportisti": []}
    for kljuc, funkcija, potrebno in obrade:
        for igrac in igraci.get(kljuc, []):
            if any(not igrac.get(p) for p in potrebno):
                print(f"PRESKACEM {igrac['ime']}: nedostaje {', '.join(potrebno)}")
                continue
            try:
                izvestaj["sportisti"].append(funkcija(igrac))
                print(f"OK  {igrac['ime']}")
            except Exception as e:  # jedan los igrac ne sme da obori ceo izvestaj
                print(f"GRESKA {igrac['ime']}: {e}")
                izvestaj["sportisti"].append({"ime": igrac["ime"], "greska": str(e)})

    folder = OSNOVA / "data"
    folder.mkdir(exist_ok=True)
    tekst = json.dumps(izvestaj, ensure_ascii=False, indent=2)
    (folder / f"{date.today().isoformat()}.json").write_text(tekst, encoding="utf-8")
    (folder / "latest.json").write_text(tekst, encoding="utf-8")
    print(f"\nSacuvano: data/{date.today().isoformat()}.json i data/latest.json")


if __name__ == "__main__":
    main()
