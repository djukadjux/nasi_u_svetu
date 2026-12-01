"""
Naši u svetu: povlači učinak srpskih sportista sa javnih ESPN podataka (bez API ključa).

  python sportisti_jutro.py                     -> pravi data/latest.json (+ data/YYYY-MM-DD.json)
  python sportisti_jutro.py --nadji Vlahovic    -> ispisuje ESPN ID i sport za upisivanje u igraci.json

Napomena: ESPN ove podatke ne nudi kao zvanični API, pa format može da se promeni.
Skript zato hvata greške po igraču, da jedan problem ne obori ceo izveštaj.
"""

import json
import sys
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

OSNOVA = Path(__file__).parent
WEB = "https://site.web.api.espn.com/apis/common/v3"
SITE = "https://site.api.espn.com/apis/site/v2/sports"
PUTANJA = {"fudbal": "soccer/all", "kosarka": "basketball/nba", "tenis": "tennis/atp"}
SES = requests.Session()
SES.headers["User-Agent"] = "Mozilla/5.0 (nasi-u-svetu)"

NAZIVI = {
    # fudbal
    "totalGoals": "golovi", "goalAssists": "asist.", "totalShots": "šuteva",
    "shotsOnTarget": "u okvir", "foulsCommitted": "faulova", "foulsSuffered": "faulirano",
    "offsides": "ofsajda", "yellowCards": "žuti", "redCards": "crveni",
    # košarka
    "points": "poena", "totalRebounds": "skokova", "assists": "asist.", "minutes": "minuta",
    "fieldGoalPct": "šut %", "threePointPct": "trojke %", "freeThrowPct": "slobodna %",
    "steals": "ukradenih", "blocks": "blokada", "turnovers": "izgubljenih", "fouls": "faulova",
}
GLAVNE = {
    "fudbal": ["totalGoals", "goalAssists", "shotsOnTarget", "totalShots"],
    "kosarka": ["points", "totalRebounds", "assists", "minutes"],
}
ISHOD = {"W": "pobeda", "L": "poraz", "D": "nerešeno", "T": "nerešeno"}


def get(url):
    r = SES.get(url, timeout=25)
    r.raise_for_status()
    return r.json()


def sat(s):
    """ESPN datum -> datetime (UTC)."""
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        try:
            return datetime.strptime(s[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def mec_iz_dogadjaja(e):
    """Naziv utakmice 'Domaćin - Gost' iz ESPN događaja (nextGame ili raspored)."""
    comps = e.get("competitors") or (e.get("competitions") or [{}])[0].get("competitors") or []
    dom = gost = None
    for c in comps:
        ime = c.get("displayName") or (c.get("team") or {}).get("displayName")
        if c.get("homeAway") == "home":
            dom = ime
        elif c.get("homeAway") == "away":
            gost = ime
    if dom and gost:
        return f"{dom} - {gost}"
    ime = e.get("name", "")
    if " at " in ime:
        g, d = ime.split(" at ", 1)
        return f"{d} - {g}"
    return ime


# ---------------------------------------------------------------- fudbal i NBA

def timski(igrac):
    sport, pid = igrac["sport"], igrac["espn_id"]
    put = PUTANJA[sport]
    out = {"ime": igrac["ime"], "sport": sport}

    sportista = get(f"{WEB}/sports/{put}/athletes/{pid}").get("athlete", {})
    tim = sportista.get("team") or {}
    out["tim"] = tim.get("displayName")
    tid = tim.get("id")

    pregled = get(f"{WEB}/sports/{put}/athletes/{pid}/overview")

    # Poslednji nastup iz "Recent Games"
    gl = pregled.get("gameLog") or {}
    stat = (gl.get("statistics") or [{}])[0]
    imena = stat.get("names") or []
    po_mecu = {x["eventId"]: x.get("stats", []) for x in stat.get("events", [])}
    dogadjaji = [e for e in (gl.get("events") or {}).values() if e.get("id") in po_mecu]
    if dogadjaji:
        e = max(dogadjaji, key=lambda x: sat(x.get("gameDate")) or datetime.min.replace(tzinfo=timezone.utc))
        vrednosti = dict(zip(imena, po_mecu[e["id"]]))
        protivnik = (e.get("opponent") or {}).get("displayName", "?")
        moj = out["tim"] or (e.get("team") or {}).get("abbreviation", "")
        if e.get("atVs") == "@":
            mec = f"{protivnik} {e.get('homeTeamScore')}:{e.get('awayTeamScore')} {moj}"
        else:
            mec = f"{moj} {e.get('homeTeamScore')}:{e.get('awayTeamScore')} {protivnik}"
        glavne = [{"l": NAZIVI[k], "v": vrednosti[k]} for k in GLAVNE[sport] if k in vrednosti]
        ostalo = [{"l": NAZIVI.get(k, k), "v": v} for k, v in vrednosti.items()
                  if k not in GLAVNE[sport] and k != "appearances"]
        if sport == "fudbal":
            ostalo = [o for o in ostalo if o["v"] not in ("0", "", None)]
        out["poslednja"] = {
            "datum": e.get("gameDate"),
            "takmicenje": e.get("leagueShortName") or e.get("leagueName"),
            "mec": mec,
            "ishod": ISHOD.get(e.get("gameResult"), ""),
            "uloga": {"Started": "starter", "Sub": "ušao sa klupe"}.get(vrednosti.get("appearances"), ""),
            "glavne": glavne,
            "ostalo": ostalo,
        }

    # Sledeća utakmica: prvo iz pregleda, ako tamo nije buduća -> raspored tima
    sledeca = None
    ng = (pregled.get("nextGame") or {}).get("league") or {}
    for e in ng.get("events") or []:
        st = e.get("status")
        stanje = st if isinstance(st, str) else ((st or {}).get("type") or {}).get("state")
        if stanje == "pre":
            sledeca = {"datum": e.get("date"), "takmicenje": ng.get("shortName") or ng.get("name"),
                       "mec": mec_iz_dogadjaja(e)}
            break
    if not sledeca and tid:
        url = (f"{SITE}/soccer/all/teams/{tid}/schedule?fixture=true" if sport == "fudbal"
               else f"{SITE}/basketball/nba/teams/{tid}/schedule")
        sada = datetime.now(timezone.utc)
        buduce = []
        for e in get(url).get("events", []):
            komp = (e.get("competitions") or [{}])[0]
            stanje = ((komp.get("status") or {}).get("type") or {}).get("state")
            d = sat(e.get("date"))
            if stanje == "pre" and d and d > sada:
                buduce.append((d, e))
        if buduce:
            d, e = min(buduce, key=lambda x: x[0])
            liga = e.get("league") if isinstance(e.get("league"), dict) else {}
            sledeca = {"datum": e.get("date"), "takmicenje": liga.get("shortName") or liga.get("name") or "NBA",
                       "mec": mec_iz_dogadjaja(e)}
    if sledeca:
        out["sledeca"] = sledeca
    return out


# ---------------------------------------------------------------- tenis

_rang = None
_rezultati = None


def atp_rang():
    global _rang
    if _rang is None:
        _rang = {}
        for lista in get(f"{SITE}/tennis/atp/rankings").get("rankings", [])[:1]:
            for r in lista.get("ranks", []):
                a = r.get("athlete") or {}
                _rang[str(a.get("id"))] = {"pozicija": r.get("current"), "bodovi": r.get("points"),
                                           "prethodna": r.get("previous")}
    return _rang


def atp_mecevi():
    """Mečevi sa ATP rasporeda od juče do prekosutra."""
    global _rezultati
    if _rezultati is not None:
        return _rezultati
    _rezultati = []
    danas = date.today()
    for pomak in range(-2, 3):
        dan = (danas + timedelta(days=pomak)).strftime("%Y%m%d")
        try:
            sb = get(f"{SITE}/tennis/atp/scoreboard?dates={dan}")
        except Exception:
            continue
        for turnir in sb.get("events", []):
            for grupa in turnir.get("groupings", []):
                if "single" not in ((grupa.get("grouping") or {}).get("displayName", "singles")).lower():
                    continue
                for m in grupa.get("competitions", []):
                    m["_turnir"] = turnir.get("name") or turnir.get("shortName")
                    _rezultati.append(m)
    return _rezultati


def tenis(igrac):
    pid = str(igrac["espn_id"])
    out = {"ime": igrac["ime"], "sport": "tenis"}
    r = atp_rang().get(pid)
    if r:
        out["rang"] = r

    zavrseni, buduci, vidjeni = [], [], set()
    for m in atp_mecevi():
        igraci = m.get("competitors") or []
        ids = [str((c.get("athlete") or {}).get("id") or c.get("id")) for c in igraci]
        if pid not in ids or m.get("id") in vidjeni:
            continue
        vidjeni.add(m.get("id"))
        stanje = (((m.get("status") or {}).get("type")) or {}).get("state")
        (zavrseni if stanje == "post" else buduci if stanje == "pre" else []).append(m)

    def opis(m):
        igraci = m.get("competitors") or []
        ja = next(c for c in igraci if str((c.get("athlete") or {}).get("id") or c.get("id")) == pid)
        on = next((c for c in igraci if c is not ja), {})
        return ja, on, ((on.get("athlete") or {}).get("displayName") or "TBD")

    if zavrseni:
        m = max(zavrseni, key=lambda x: sat(x.get("date")) or datetime.min.replace(tzinfo=timezone.utc))
        ja, on, ime_prot = opis(m)
        setovi = []
        for a, b in zip(ja.get("linescores") or [], on.get("linescores") or []):
            setovi.append(f"{int(a.get('value', 0))}-{int(b.get('value', 0))}")
        out["poslednja"] = {
            "datum": m.get("date"), "takmicenje": m["_turnir"],
            "runda": (m.get("round") or {}).get("displayName"),
            "mec": f"vs {ime_prot}", "ishod": "pobeda" if ja.get("winner") else "poraz",
            "glavne": [{"l": "setovi", "v": " ".join(setovi)}] if setovi else [], "ostalo": [],
        }
    if buduci:
        m = min(buduci, key=lambda x: sat(x.get("date")) or datetime.max.replace(tzinfo=timezone.utc))
        _, _, ime_prot = opis(m)
        out["sledeca"] = {"datum": m.get("date"), "takmicenje": m["_turnir"],
                          "mec": f"vs {ime_prot}" + (f" · {(m.get('round') or {}).get('displayName')}"
                                                     if m.get("round") else "")}
    return out


# ---------------------------------------------------------------- automatsko otkrivanje (NBA)

DIAG = {}
SRBIJA = {"serbia", "srb", "srbija"}


def je_srbin(a):
    drzavljanstvo = str(a.get("citizenship") or "").strip().lower()
    rodjen = str((a.get("birthPlace") or {}).get("country") or "").strip().lower()
    zastava = str((a.get("flag") or {}).get("alt") or "").strip().lower()
    return bool({drzavljanstvo, rodjen, zastava} & SRBIJA)


def nba_srbi():
    """Prolazi kroz sastave svih NBA timova i vraća igrače iz Srbije."""
    nadjeni = []
    timovi = get(f"{SITE}/basketball/nba/teams")["sports"][0]["leagues"][0]["teams"]
    for t in timovi:
        tid = t["team"]["id"]
        try:
            sastav = get(f"{SITE}/basketball/nba/teams/{tid}/roster")
        except Exception as e:
            print(f"  sastav tima {tid} nedostupan: {e!r}")
            continue
        igraci = sastav.get("athletes") or []
        if igraci and isinstance(igraci[0], dict) and "items" in igraci[0]:  # stariji format po pozicijama
            igraci = [x for grupa in igraci for x in grupa.get("items", [])]
        for a in igraci:
            srbin = je_srbin(a)
            if str(a.get("id")) == "4997528":
                DIAG["roster"] = {k: a.get(k) for k in ("displayName", "citizenship", "birthPlace", "flag")}
                try:
                    pr = get(f"{WEB}/sports/basketball/nba/athletes/4997528").get("athlete", {})
                    DIAG["profil"] = {k: pr.get(k) for k in ("citizenship", "displayBirthPlace", "birthPlace", "flag", "citizenshipCountry")}
                except Exception as e:
                    DIAG["err"] = repr(e)
            rodjen = str((a.get("birthPlace") or {}).get("country") or "").strip().lower()
            if not srbin and rodjen not in ("usa", "united states", ""):
                # rođen van SAD: proveri državljanstvo na profilu igrača (npr. Jović, rođen u Engleskoj)
                try:
                    profil = get(f"{WEB}/sports/basketball/nba/athletes/{a.get('id')}").get("athlete", {})
                    srbin = je_srbin(profil)
                except Exception:
                    pass
            if srbin:
                nadjeni.append({"ime": a.get("displayName") or a.get("fullName"), "sport": "kosarka",
                                "espn_id": str(a.get("id")), "auto": True})
    return nadjeni


# ---------------------------------------------------------------- traženje ID-eva

def nadji(upit):
    j = get(f"{WEB}/search?query={urllib.parse.quote(upit)}&limit=8&type=player")
    sport_sr = {"soccer": "fudbal", "basketball": "kosarka", "tennis": "tenis"}
    for i in j.get("items", []):
        print(f'{{ "ime": "{i.get("displayName")}", "sport": "{sport_sr.get(i.get("sport"), i.get("sport"))}", '
              f'"espn_id": "{i.get("id")}" }}   ({i.get("league")})')


# ---------------------------------------------------------------- glavni tok

def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--nadji":
        nadji(" ".join(sys.argv[2:]))
        return

    podesavanja = json.loads((OSNOVA / "igraci.json").read_text(encoding="utf-8"))
    igraci = podesavanja["sportisti"]
    izvestaj = {"generisano": datetime.now(timezone.utc).isoformat(), "sportisti": []}

    # NBA: automatski dodaj Srbe koji nisu na spisku
    if podesavanja.get("automatski_nba", True):
        poznati = {str(i["espn_id"]) for i in igraci}
        poznati |= {str(x) for x in podesavanja.get("iskljuci", [])}
        try:
            svi = nba_srbi()
            izvestaj["nba_srbi_u_ligi"] = [n["ime"] for n in svi]
            izvestaj["diag"] = DIAG
            novi = [n for n in svi if n["espn_id"] not in poznati]
            for n in novi:
                print(f"NOVO   {n['ime']} (NBA, automatski dodat)")
            igraci = igraci + novi
            izvestaj["automatski_dodati"] = [n["ime"] for n in novi]
        except Exception as e:
            print(f"Automatsko otkrivanje NBA nije uspelo: {e!r}")
    for igrac in igraci:
        try:
            if igrac["sport"] == "tenis":
                izvestaj["sportisti"].append(tenis(igrac))
            elif igrac["sport"] in ("fudbal", "kosarka"):
                rez = timski(igrac)
                if igrac.get("auto"):
                    rez["auto"] = True
                izvestaj["sportisti"].append(rez)
            else:
                raise ValueError(f"nepoznat sport {igrac['sport']}")
            print(f"OK     {igrac['ime']}")
        except Exception as e:
            print(f"GREŠKA {igrac['ime']}: {e!r}")
            izvestaj["sportisti"].append({"ime": igrac["ime"], "sport": igrac.get("sport"), "greska": str(e)})

    folder = OSNOVA / "data"
    folder.mkdir(exist_ok=True)
    tekst = json.dumps(izvestaj, ensure_ascii=False, indent=1)
    (folder / f"{date.today().isoformat()}.json").write_text(tekst, encoding="utf-8")
    (folder / "latest.json").write_text(tekst, encoding="utf-8")
    print("Sačuvano u data/latest.json")


if __name__ == "__main__":
    main()
