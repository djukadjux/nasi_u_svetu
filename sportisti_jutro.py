"""
Naši u svetu: povlači učinak srpskih sportista sa javnih ESPN podataka (bez API ključa).

  python sportisti_jutro.py                     -> pravi data/latest.json (+ data/YYYY-MM-DD.json)
  python sportisti_jutro.py --nadji Vlahovic    -> ispisuje ESPN ID i sport za upisivanje u igraci.json

Napomena: ESPN ove podatke ne nudi kao zvanični API, pa format može da se promeni.
Skript zato hvata greške po igraču, da jedan problem ne obori ceo izveštaj.
Osvežavanje: posle 07:00 i 20:00 (GitHub Actions proverava svaki sat, .github/workflows/osvezi.yml).
"""

import json
import sys
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from concurrent.futures import ThreadPoolExecutor

import requests

OSNOVA = Path(__file__).parent
WEB = "https://site.web.api.espn.com/apis/common/v3"
SITE = "https://site.api.espn.com/apis/site/v2/sports"
PUTANJA = {"fudbal": "soccer/all", "kosarka": "basketball/nba"}
SES = requests.Session()
SES.headers["User-Agent"] = "Mozilla/5.0 (nasi-u-svetu)"

NAZIVI = {
    # fudbal
    "totalGoals": "golovi", "goalAssists": "asist.", "totalShots": "šuteva",
    "shotsOnTarget": "u okvir", "foulsCommitted": "faulova", "foulsSuffered": "faulirano",
    "offsides": "ofsajda", "yellowCards": "žuti", "redCards": "crveni",
    "saves": "odbrana", "goalsConceded": "primljeno", "shotsFaced": "šuteva ka golu", "cleanSheet": "čista mreža",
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

    # Klub: iz sastava gde smo igrača našli (pouzdano); inače iz profila (ume da bude zastareo)
    if igrac.get("tim_id"):
        out["tim"], tid = igrac.get("tim"), igrac["tim_id"]
    else:
        tim = get(f"{WEB}/sports/{put}/athletes/{pid}").get("athlete", {}).get("team") or {}
        out["tim"], tid = tim.get("displayName"), tim.get("id")

    try:
        pregled = get(f"{WEB}/sports/{put}/athletes/{pid}/overview")
    except requests.HTTPError:
        pregled = {}  # ESPN nema pregled (npr. igrač bez nastupa u sezoni)

    # Poslednji nastup iz "Recent Games"
    gl = pregled.get("gameLog") or {}
    stat = (gl.get("statistics") or [{}])[0]
    imena = stat.get("names") or []
    po_mecu = {x["eventId"]: x.get("stats", []) for x in stat.get("events", [])}
    dogadjaji = [e for e in (gl.get("events") or {}).values() if e.get("id") in po_mecu]
    if dogadjaji:
        e = max(dogadjaji, key=lambda x: sat(x.get("gameDate")) or datetime.min.replace(tzinfo=timezone.utc))
        vrednosti = dict(zip(imena, po_mecu[e["id"]]))
        # Ako je igrao za drugi klub nego što profil kaže, uzmi klub sa same utakmice
        ev_tim = e.get("team") or {}
        moj = out["tim"]
        if ev_tim.get("id") and str(ev_tim["id"]) != str(tid):
            try:
                ev_ime = get(f"{SITE}/{put}/teams/{ev_tim['id']}")["team"]["displayName"]
            except Exception:
                ev_ime = ev_tim.get("displayName") or ev_tim.get("abbreviation") or ""
            if ev_ime.startswith("Serbia"):
                moj = ev_ime  # utakmica za reprezentaciju: klub ostaje isti
            else:
                out["tim"], tid, moj = ev_ime, str(ev_tim["id"]), ev_ime
        moj = moj or ev_tim.get("abbreviation", "")
        protivnik = (e.get("opponent") or {}).get("displayName", "?")
        if e.get("atVs") == "@":
            mec = f"{protivnik} {e.get('homeTeamScore')}:{e.get('awayTeamScore')} {moj}"
        else:
            mec = f"{moj} {e.get('homeTeamScore')}:{e.get('awayTeamScore')} {protivnik}"
        kljucevi = GLAVNE[sport]
        if "saves" in vrednosti:  # golman
            kljucevi = [k for k in ("saves", "goalsConceded", "shotsFaced") if k in vrednosti] or kljucevi
        glavne = [{"l": NAZIVI.get(k, k), "v": vrednosti[k]} for k in kljucevi if k in vrednosti]
        ostalo = [{"l": NAZIVI.get(k, k), "v": v} for k, v in vrednosti.items()
                  if k not in kljucevi and k not in ("appearances", "cleanSheet")]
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
        try:
            raspored_tima = get(url).get("events", [])
        except requests.HTTPError:
            raspored_tima = []  # ESPN nema raspored za taj tim
        for e in raspored_tima:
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


# ---------------------------------------------------------------- tenis (ATP i WTA)

_rang = {}
_mecevi = {}


def rang_lista(liga):
    if liga not in _rang:
        _rang[liga] = {}
        for lista in get(f"{SITE}/tennis/{liga}/rankings").get("rankings", [])[:1]:
            for r in lista.get("ranks", []):
                a = r.get("athlete") or {}
                _rang[liga][str(a.get("id"))] = {"pozicija": r.get("current"), "bodovi": r.get("points"),
                                                 "prethodna": r.get("previous"), "_athlete": a}
    return _rang[liga]


def mecevi(liga):
    """Mečevi singla sa rasporeda od prekjuče do prekosutra."""
    if liga in _mecevi:
        return _mecevi[liga]
    _mecevi[liga] = []
    danas = date.today()
    for pomak in range(-2, 3):
        dan = (danas + timedelta(days=pomak)).strftime("%Y%m%d")
        try:
            sb = get(f"{SITE}/tennis/{liga}/scoreboard?dates={dan}")
        except Exception:
            continue
        for turnir in sb.get("events", []):
            for grupa in turnir.get("groupings", []):
                if "single" not in ((grupa.get("grouping") or {}).get("displayName", "singles")).lower():
                    continue
                for m in grupa.get("competitions", []):
                    m["_turnir"] = turnir.get("name") or turnir.get("shortName")
                    _mecevi[liga].append(m)
    return _mecevi[liga]


def tenis(igrac):
    pid = str(igrac["espn_id"])
    liga = igrac.get("liga", "atp")
    out = {"ime": igrac["ime"], "sport": "tenis", "liga": liga.upper()}
    r = rang_lista(liga).get(pid)
    if r:
        out["rang"] = {k: v for k, v in r.items() if not k.startswith("_")}

    zavrseni, buduci, vidjeni = [], [], set()
    for m in mecevi(liga):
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
        setovi = [f"{int(a.get('value', 0))}-{int(b.get('value', 0))}"
                  for a, b in zip(ja.get("linescores") or [], on.get("linescores") or [])]
        out["poslednja"] = {
            "datum": m.get("date"), "takmicenje": m["_turnir"],
            "runda": (m.get("round") or {}).get("displayName"),
            "mec": f"vs {ime_prot}", "ishod": "pobeda" if ja.get("winner") else "poraz",
            "glavne": [{"l": "setovi", "v": " ".join(setovi)}] if setovi else [], "ostalo": [],
        }
    if buduci:
        m = min(buduci, key=lambda x: sat(x.get("date")) or datetime.max.replace(tzinfo=timezone.utc))
        _, _, ime_prot = opis(m)
        runda = (m.get("round") or {}).get("displayName")
        out["sledeca"] = {"datum": m.get("date"), "takmicenje": m["_turnir"],
                          "mec": f"vs {ime_prot}" + (f" · {runda}" if runda else "")}
    return out


# ---------------------------------------------------------------- automatsko otkrivanje

SRBIJA = {"serbia", "srb", "srbija"}


def je_srbin(a):
    mesto = a.get("birthPlace") or {}
    vrednosti = [a.get("citizenship"), mesto.get("country"), str(mesto.get("summary") or "").split(",")[-1]]
    for polje in ("flag", "citizenshipCountry", "country"):
        v = a.get(polje)
        if isinstance(v, dict):
            vrednosti += [v.get("alt"), v.get("abbreviation"), v.get("name")]
            if "/srb.png" in str(v.get("href", "")):
                return True
        elif v:
            vrednosti.append(v)
            if "/srb.png" in str(v):
                return True
    return any(str(x or "").strip().lower() in SRBIJA for x in vrednosti)


def sastav(putanja, tid):
    igraci = get(f"{SITE}/{putanja}/teams/{tid}/roster").get("athletes") or []
    if igraci and isinstance(igraci[0], dict) and "items" in igraci[0]:  # format po pozicijama
        igraci = [x for grupa in igraci for x in grupa.get("items", [])]
    return igraci


def timovi(putanja):
    return get(f"{SITE}/{putanja}/teams")["sports"][0]["leagues"][0]["teams"]


def fudbal_srbi(lige):
    nadjeni = []
    for liga in lige:
        try:
            spisak = timovi(f"soccer/{liga}")
        except Exception as e:
            print(f"  liga {liga} nedostupna: {e!r}")
            continue
        for t in spisak:
            try:
                for a in sastav(f"soccer/{liga}", t["team"]["id"]):
                    if je_srbin(a):
                        nadjeni.append({"ime": a.get("displayName"), "sport": "fudbal", "espn_id": str(a.get("id")),
                                        "tim": t["team"].get("displayName"), "tim_id": str(t["team"]["id"])})
            except Exception:
                continue
    return nadjeni


def nba_srbi():
    nadjeni = []
    for t in timovi("basketball/nba"):
        try:
            igraci = sastav("basketball/nba", t["team"]["id"])
        except Exception:
            continue
        for a in igraci:
            srbin = je_srbin(a)
            rodjen = str((a.get("birthPlace") or {}).get("country") or "").strip().lower()
            if not srbin and rodjen not in ("usa", "united states", ""):
                try:  # rođen van SAD: proveri državljanstvo na profilu igrača
                    srbin = je_srbin(get(f"{WEB}/sports/basketball/nba/athletes/{a.get('id')}").get("athlete", {}))
                except Exception:
                    pass
            if srbin:
                nadjeni.append({"ime": a.get("displayName"), "sport": "kosarka", "espn_id": str(a.get("id"))})
    return nadjeni


def tenis_srbi(lige):
    """Rang liste nemaju državu, pa proveravamo profil svakog igrača sa liste."""
    nadjeni = []
    for liga in lige:
        try:
            lista = rang_lista(liga)
        except Exception as e:
            print(f"  rang lista {liga} nedostupna: {e!r}")
            continue

        def provera(stavka):
            pid, r = stavka
            if je_srbin(r["_athlete"]):
                return pid, r["_athlete"]
            try:
                profil = get(f"https://sports.core.api.espn.com/v2/sports/tennis/leagues/{liga}/athletes/{pid}")
                return (pid, profil) if je_srbin(profil) else None
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=8) as ex:
            for rez in ex.map(provera, lista.items()):
                if rez:
                    pid, a = rez
                    nadjeni.append({"ime": a.get("displayName") or lista[pid]["_athlete"].get("displayName"),
                                    "sport": "tenis", "liga": liga, "espn_id": pid})
    return nadjeni


# ---------------------------------------------------------------- Evroliga i Evrokup (zvanični API, bez ključa)

EL = "https://api-live.euroleague.net"
TAKMICENJA = {"E": "Evroliga", "U": "Evrokup"}


def el_sezona(kod):
    d = date.today()
    return f"{kod}{d.year if d.month >= 7 else d.year - 1}"


def el_ime(sirovo):
    """'MICIC, VASILIJE' -> 'Vasilije Micic'"""
    if "," in sirovo:
        prezime, ime = [x.strip() for x in sirovo.split(",", 1)]
        sirovo = f"{ime} {prezime}"
    return " ".join(w.capitalize() for w in sirovo.split())


def evroliga(kodovi, iskljuci):
    rezultati = []
    for kod in kodovi:
        sezona = el_sezona(kod)
        naziv = TAKMICENJA.get(kod, kod)
        try:
            klubovi = get(f"{EL}/v2/competitions/{kod}/seasons/{sezona}/clubs").get("data", [])
            utakmice = get(f"{EL}/v2/competitions/{kod}/seasons/{sezona}/games").get("data", [])
        except Exception as e:
            print(f"  {naziv} nedostupna: {e!r}")
            continue

        # Srbi po klubovima
        igraci = []
        for k in klubovi:
            try:
                ljudi = get(f"{EL}/v2/competitions/{kod}/seasons/{sezona}/clubs/{k['code']}/people")
            except Exception:
                continue
            for x in (ljudi.get("data", ljudi) if isinstance(ljudi, dict) else ljudi):
                osoba = x.get("person") or {}
                drzave = {(osoba.get("country") or {}).get("code"), (osoba.get("birthCountry") or {}).get("code")}
                if x.get("type") == "J" and x.get("active", True) and "SRB" in drzave \
                        and f"el:{osoba.get('code')}" not in iskljuci:
                    igraci.append((osoba, k))
        print(f"Otkriveno ({naziv}): {len(igraci)}")

        boxovi = {}

        def box(gc):
            """Statistika igrača sa utakmice: {šifra igrača: stats}."""
            if gc not in boxovi:
                boxovi[gc] = {}
                try:
                    j = get(f"{EL}/v3/competitions/{kod}/seasons/{sezona}/games/{gc}/stats")
                    for strana in ("local", "road"):
                        for pl in (j.get(strana) or {}).get("players", []):
                            boxovi[gc][((pl.get("player") or {}).get("person") or {}).get("code")] = pl.get("stats") or {}
                except Exception:
                    pass
            return boxovi[gc]

        for osoba, klub in igraci:
            kc = klub["code"]
            out = {"ime": el_ime(osoba.get("name", "")), "sport": "kosarka", "tim": klub.get("name"),
                   "liga": naziv, "auto": True}
            moje = [g for g in utakmice if kc in ((g.get("local") or {}).get("club", {}).get("code"),
                                                   (g.get("road") or {}).get("club", {}).get("code"))]
            odigrane = sorted([g for g in moje if g.get("played")], key=lambda g: g.get("utcDate") or g.get("date") or "",
                              reverse=True)
            for g in odigrane[:8]:  # poslednja utakmica u kojoj je igrao
                st = box(g["gameCode"]).get(osoba.get("code"))
                if not st or not st.get("timePlayed"):
                    continue
                n = lambda k: str(int(st.get(k) or 0))
                dom, gost = g["local"], g["road"]
                pobeda = (dom["score"] > gost["score"]) == (dom["club"]["code"] == kc)
                out["poslednja"] = {
                    "datum": g.get("utcDate"), "takmicenje": naziv,
                    "mec": f"{dom['club']['name']} {dom['score']}:{gost['score']} {gost['club']['name']}",
                    "ishod": "pobeda" if pobeda else "poraz",
                    "uloga": "starter" if st.get("startFive") else "",
                    "glavne": [{"l": "poena", "v": n("points")}, {"l": "skokova", "v": n("totalRebounds")},
                               {"l": "asist.", "v": n("assistances")}, {"l": "PIR", "v": n("valuation")}],
                    "ostalo": [{"l": "minuta", "v": str(round((st.get("timePlayed") or 0) / 60))},
                               {"l": "dvojke", "v": f"{n('fieldGoalsMade2')}/{n('fieldGoalsAttempted2')}"},
                               {"l": "trojke", "v": f"{n('fieldGoalsMade3')}/{n('fieldGoalsAttempted3')}"},
                               {"l": "slobodna", "v": f"{n('freeThrowsMade')}/{n('freeThrowsAttempted')}"},
                               {"l": "ukradenih", "v": n("steals")}, {"l": "izgubljenih", "v": n("turnovers")},
                               {"l": "blokada", "v": n("blocksFavour")}, {"l": "+/-", "v": n("plusMinus")}],
                }
                break
            sada_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
            buduce = sorted([g for g in moje if not g.get("played") and (g.get("utcDate") or "") >= sada_iso],
                            key=lambda g: g["utcDate"])
            if buduce:
                g = buduce[0]
                out["sledeca"] = {"datum": g["utcDate"], "takmicenje": naziv,
                                  "mec": f"{g['local']['club']['name']} - {g['road']['club']['name']}"}
            rezultati.append(out)
        print(f"  {naziv}: statistika za {sum(1 for r in rezultati if r.get('liga') == naziv and r.get('poslednja'))}"
              f" od {len(igraci)} igrača")
    return rezultati


# ---------------------------------------------------------------- traženje ID-eva

def nadji(upit):
    j = get(f"{WEB}/search?query={urllib.parse.quote(upit)}&limit=8&type=player")
    sport_sr = {"soccer": "fudbal", "basketball": "kosarka", "tennis": "tenis"}
    for i in j.get("items", []):
        print(f'{{ "ime": "{i.get("displayName")}", "sport": "{sport_sr.get(i.get("sport"), i.get("sport"))}", '
              f'"espn_id": "{i.get("id")}" }}   ({i.get("league")})')


# ---------------------------------------------------------------- provera podataka pre objave

def broj(v):
    try:
        return float(str(v).replace("%", "").split("/")[0])
    except (TypeError, ValueError):
        return None


def proveri(izvestaj, prethodni):
    """Uklanja sumnjive podatke da ne odu na sajt i vraća spisak upozorenja.
    Pravilo: bolje prazno polje nego netačan podatak."""
    upozorenja = []
    sada = datetime.now(timezone.utc)
    stari = {(s.get("ime"), s.get("sport")): s for s in (prethodni or {}).get("sportisti", [])}
    vidjeni = {}
    cist = []

    for s in izvestaj["sportisti"]:
        ime = s.get("ime")
        kljuc = (ime, s.get("sport"))
        # 1. duplikati (isti igrač iz dva izvora)
        if kljuc in vidjeni:
            upozorenja.append(f"{ime}: duplikat, preskočen")
            continue
        vidjeni[kljuc] = True

        p = s.get("poslednja")
        if p:
            d = sat(p.get("datum"))
            # 2. poslednja utakmica ne sme biti u budućnosti ni starija od godinu dana
            if not d or d > sada + timedelta(hours=3):
                upozorenja.append(f"{ime}: poslednja utakmica ima datum u budućnosti ({p.get('datum')}), uklonjena")
                s.pop("poslednja")
                p = None
            elif d < sada - timedelta(days=365):
                upozorenja.append(f"{ime}: nije igrao više od godinu dana ({p.get('datum')[:10]}), stara utakmica sklonjena")
                s.pop("poslednja")
                p = None
        if p and s.get("tim") and s.get("sport") != "tenis":
            # 3. utakmica mora biti utakmica igračevog kluba (greška Petrović / Radnički Niš)
            if s["tim"] not in p.get("mec", "") and "Serbia" not in p.get("mec", ""):
                upozorenja.append(f"{ime}: klub '{s['tim']}' ne učestvuje u '{p.get('mec')}', utakmica uklonjena")
                s.pop("poslednja")
                p = None
        if p:
            # 4. statistika mora imati smisla (bez negativnih vrednosti osim +/- i PIR, minuti u granicama)
            for x in p.get("glavne", []) + p.get("ostalo", []):
                v = broj(x.get("v"))
                if v is None:
                    continue
                if v < 0 and x.get("l") not in ("+/-", "PIR"):
                    upozorenja.append(f"{ime}: negativna vrednost {x}")
                    x["v"] = "–"
                if x.get("l") == "minuta" and v > 70:
                    upozorenja.append(f"{ime}: nemoguće minuta ({v})")
                    x["v"] = "–"
                if x.get("l") == "poena" and v > 90:
                    upozorenja.append(f"{ime}: nemoguće poena ({v})")
                    x["v"] = "–"
        n = s.get("sledeca")
        if n:
            d = sat(n.get("datum"))
            # 5. sledeća utakmica mora biti u budućnosti i u razumnom roku
            if not d or d < sada - timedelta(hours=3) or d > sada + timedelta(days=120):
                upozorenja.append(f"{ime}: nemoguć datum sledeće utakmice ({n.get('datum')}), uklonjena")
                s.pop("sledeca")
            elif s.get("tim") and s.get("sport") != "tenis" and s["tim"] not in n.get("mec", ""):
                upozorenja.append(f"{ime}: klub '{s['tim']}' ne igra '{n.get('mec')}', sledeća uklonjena")
                s.pop("sledeca")
        # 6. promena kluba u odnosu na prethodno osvežavanje: samo zabeleži (transferi su normalni)
        st = stari.get(kljuc)
        if st and st.get("tim") and s.get("tim") and st["tim"] != s["tim"]:
            upozorenja.append(f"{ime}: promena kluba {st['tim']} -> {s['tim']}")
        cist.append(s)

    izvestaj["sportisti"] = cist
    return upozorenja


# ---------------------------------------------------------------- glavni tok

def obradi(igrac):
    try:
        if igrac["sport"] == "tenis":
            rez = tenis(igrac)
        elif igrac["sport"] in ("fudbal", "kosarka"):
            rez = timski(igrac)
        else:
            raise ValueError(f"nepoznat sport {igrac['sport']}")
        if igrac.get("auto"):
            rez["auto"] = True
        return rez
    except Exception as e:
        print(f"GREŠKA {igrac['ime']}: {e!r}")
        return {"ime": igrac["ime"], "sport": igrac.get("sport"), "greska": str(e)}


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--nadji":
        nadji(" ".join(sys.argv[2:]))
        return

    podesavanja = json.loads((OSNOVA / "igraci.json").read_text(encoding="utf-8"))
    auto = podesavanja.get("automatski", {})
    igraci = list(podesavanja["sportisti"])
    izvestaj = {"generisano": datetime.now(timezone.utc).isoformat(), "sportisti": []}

    poznati = {str(i["espn_id"]) for i in igraci} | {str(x) for x in podesavanja.get("iskljuci", [])}
    otkriveni = []
    for naziv, funkcija in (("fudbal", lambda: fudbal_srbi(auto.get("fudbal_lige", []))),
                            ("NBA", nba_srbi if auto.get("nba", True) else list),
                            ("tenis", lambda: tenis_srbi(auto.get("tenis", ["atp"])))):
        try:
            nadjeni = funkcija()
            print(f"Otkriveno ({naziv}): {len(nadjeni)}")
            otkriveni += nadjeni
        except Exception as e:
            print(f"Automatsko otkrivanje ({naziv}) nije uspelo: {e!r}")
    for n in otkriveni:
        if n["espn_id"] not in poznati:
            poznati.add(n["espn_id"])
            n["auto"] = True
            igraci.append(n)

    with ThreadPoolExecutor(max_workers=6) as ex:  # paralelno, da ne traje predugo
        izvestaj["sportisti"] = list(ex.map(obradi, igraci))

    # Evroliga / Evrokup: svoj izvor, svoja obrada
    if auto.get("evroliga"):
        try:
            izvestaj["sportisti"] += evroliga(auto["evroliga"], {str(x) for x in podesavanja.get("iskljuci", [])})
        except Exception as e:
            print(f"Evroliga nije uspela: {e!r}")
    folder = OSNOVA / "data"
    folder.mkdir(exist_ok=True)
    try:
        prethodni = json.loads((folder / "latest.json").read_text(encoding="utf-8"))
    except Exception:
        prethodni = None

    upozorenja = proveri(izvestaj, prethodni)
    for u in upozorenja:
        print(f"PROVERA {u}")
    (folder / "provera.txt").write_text(
        f"Provera {datetime.now(timezone.utc).isoformat()}\n" + "\n".join(upozorenja or ["Sve u redu."]) + "\n",
        encoding="utf-8")

    gresaka = sum(1 for s in izvestaj["sportisti"] if s.get("greska"))
    print(f"Ukupno {len(izvestaj['sportisti'])} sportista, grešaka: {gresaka}, upozorenja: {len(upozorenja)}")

    # Zaštita: ako je izvor pokvaren (mnogo grešaka ili naglo manje sportista), ne diraj sajt
    if prethodni:
        pre = len(prethodni.get("sportisti", []))
        if gresaka > 0.25 * max(len(izvestaj["sportisti"]), 1) or len(izvestaj["sportisti"]) < 0.7 * pre:
            print(f"ZAUSTAVLJENO: {gresaka} grešaka, {len(izvestaj['sportisti'])} sportista (pre: {pre}). "
                  f"Sajt zadržava prethodne podatke.")
            sys.exit(1)
    tekst = json.dumps(izvestaj, ensure_ascii=False, separators=(",", ":"))
    (folder / f"{date.today().isoformat()}.json").write_text(tekst, encoding="utf-8")
    (folder / "latest.json").write_text(tekst, encoding="utf-8")
    print("Sačuvano u data/latest.json")


if __name__ == "__main__":
    main()
