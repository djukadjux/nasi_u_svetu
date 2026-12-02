import json, requests, time
H={"User-Agent":"Mozilla/5.0"}; S="https://site.api.espn.com/apis/site/v2/sports"
def get(u):
    r=requests.get(u,headers=H,timeout=25); r.raise_for_status(); return r.json()
out={"lige":{}, "primer_rostera":None, "tenis":{}}
SRB={"serbia","srb"}
def srb(a):
    vals=[str(a.get("citizenship") or ""), str((a.get("birthPlace") or {}).get("country") or ""), str((a.get("flag") or {}).get("alt") or ""), str(a.get("citizenshipCountry",{}).get("abbreviation","") if isinstance(a.get("citizenshipCountry"),dict) else "")]
    return any(v.strip().lower() in SRB for v in vals)
lige=["eng.1","eng.2","esp.1","esp.2","ita.1","ita.2","ger.1","ger.2","fra.1","fra.2","por.1","ned.1","bel.1","tur.1","ksa.1","gre.1","rus.1","aut.1","sui.1","sco.1","den.1","usa.1","chn.1","jpn.1","srb.1","cyp.1","uae.1","qat.1","ukr.1","pol.1","cze.1","rou.1","isr.1","bul.1","cro.1","hun.1","slo.1","svk.1","swe.1","nor.1"]
for lg in lige:
    t0=time.time()
    try: teams=get(f"{S}/soccer/{lg}/teams")["sports"][0]["leagues"][0]["teams"]
    except Exception as e: out["lige"][lg]={"err":repr(e)[:120]}; continue
    nadjeni=[]; bez_podatka=0; ukupno=0
    for t in teams:
        try: r=get(f"{S}/soccer/{lg}/teams/{t['team']['id']}/roster")
        except Exception as e: continue
        ath=r.get("athletes") or []
        if ath and "items" in ath[0]: ath=[x for g in ath for x in g["items"]]
        if out["primer_rostera"] is None and ath: out["primer_rostera"]={k:ath[0].get(k) for k in ("displayName","citizenship","birthPlace","flag","citizenshipCountry")}
        for a in ath:
            ukupno+=1
            if not (a.get("citizenship") or a.get("flag") or (a.get("birthPlace") or {}).get("country")): bez_podatka+=1
            if srb(a): nadjeni.append(f"{a.get('displayName')} ({t['team']['displayName']}) id={a.get('id')}")
    out["lige"][lg]={"timova":len(teams),"igraca":ukupno,"bez_drzave":bez_podatka,"srbi":nadjeni,"sek":round(time.time()-t0)}
for lg in ("atp","wta"):
    try:
        r=get(f"{S}/tennis/{lg}/rankings"); ranks=r["rankings"][0]["ranks"]
        out["tenis"][lg]={"broj":len(ranks),"primer":{k:ranks[0]["athlete"].get(k) for k in ("displayName","flag","citizenship","citizenshipCountry","birthPlace")},
          "srbi":[f"{x['current']}. {x['athlete'].get('displayName')} id={x['athlete'].get('id')}" for x in ranks if srb(x["athlete"])]}
    except Exception as e: out["tenis"][lg]={"err":repr(e)[:150]}
json.dump(out,open("probe_out.json","w"),ensure_ascii=False,indent=1)
