"""Golcü tahmini: sahadaki oyuncuların kalan sürede gol atma olasılığı.

Yöntem: oyuncunun sezonluk gol + isabetli şut üretimi (90 dk başına) → takım içindeki payı.
Takımın kalan beklenen golü bu paylara dağıtılır: P(oyuncu atar) = 1 − e^(−λ_takım · pay).
Canlıda bu maçta isabetli şut çeken oyuncunun payı artırılır.
"""
from __future__ import annotations

import math
import unicodedata

POZISYON_ONSEL = {"F": 0.30, "Attacker": 0.30, "M": 0.11, "Midfielder": 0.11,
                  "D": 0.04, "Defender": 0.04, "G": 0.0, "Goalkeeper": 0.0}


def _sade(ad: str) -> str:
    return unicodedata.normalize("NFKD", ad or "").encode("ascii", "ignore").decode().lower().strip()


def _sezon_istatistik(oyuncu: dict, lig_id: int) -> dict:
    """Oyuncunun bu sezonki istatistikleri (önce bu lig, yoksa tüm kayıtların toplamı)."""
    st = oyuncu.get("statistics") or []
    secili = [x for x in st if (x.get("league") or {}).get("id") == lig_id] or st
    dk = gol = isabet = pen = 0
    poz = None
    for x in secili:
        g = x.get("games") or {}
        dk += int(g.get("minutes") or 0)
        poz = poz or g.get("position")
        gol += int((x.get("goals") or {}).get("total") or 0)
        isabet += int((x.get("shots") or {}).get("on") or 0)
        pen += int((x.get("penalty") or {}).get("scored") or 0)
    return {"dakika": dk, "gol": gol, "isabetli_sut": isabet, "penalti_gol": pen, "pozisyon": poz}


def sahadakiler(fx: dict, takim_id: int) -> tuple[list[dict], bool]:
    """Kadro + oyuncu değişiklikleri + kırmızı kartlarla şu an sahada olanlar.
    (Değişiklik olayında 'player'/'assist' alanlarının yönü fark etmesin diye: ilk 11'de olan çıkmış,
    yedeklerde olan girmiş sayılır.)"""
    kadro = next((l for l in (fx.get("lineups") or []) if (l.get("team") or {}).get("id") == takim_id), None)
    if not kadro or not kadro.get("startXI"):
        return [], False
    ilk = {p["player"]["id"]: p["player"] for p in kadro["startXI"] if p.get("player", {}).get("id")}
    yedek = {p["player"]["id"]: p["player"] for p in (kadro.get("substitutes") or []) if p.get("player", {}).get("id")}
    saha = dict(ilk)
    for e in fx.get("events") or []:
        if (e.get("team") or {}).get("id") != takim_id:
            continue
        ids = [(e.get("player") or {}).get("id"), (e.get("assist") or {}).get("id")]
        if (e.get("type") or "").lower() == "subst":
            for i in ids:
                if i in ilk or (i in saha and i not in yedek):
                    saha.pop(i, None)
                elif i in yedek:
                    saha[i] = yedek[i]
        elif e.get("type") == "Card" and "Red" in (e.get("detail") or ""):
            saha.pop(ids[0], None)
    return list(saha.values()), True


def canli_isabet(fx: dict) -> dict[int, int]:
    out = {}
    for t in fx.get("players") or []:
        for p in t.get("players") or []:
            st = (p.get("statistics") or [{}])[0]
            out[p["player"]["id"]] = int(((st.get("shots") or {}).get("on")) or 0)
    return out


def golcu_tahmini(fx: dict, takim_id: int, oyuncular: list, lam_kalan: float, lig_id: int,
                  canli: bool) -> dict:
    sezon = {o["player"]["id"]: (o["player"], _sezon_istatistik(o, lig_id)) for o in oyuncular}
    saha, kadro_var = sahadakiler(fx, takim_id)
    if not kadro_var:      # kadro açıklanmadıysa: sezonda en çok süre alan 11 oyuncu
        sirali = sorted(sezon.values(), key=lambda x: x[1]["dakika"], reverse=True)[:11]
        saha = [{"id": p["id"], "name": p["name"]} for p, _ in sirali]
    isabet_canli = canli_isabet(fx) if canli else {}

    adaylar = []
    for p in saha:
        pid = p.get("id")
        bilgi, st = sezon.get(pid, ({"name": p.get("name"), "photo": None}, None))
        poz = (st or {}).get("pozisyon") or p.get("pos")
        onsel = POZISYON_ONSEL.get(poz, 0.08)
        if st and st["dakika"] > 0:
            uretim = st["gol"] + 0.3 * st["isabetli_sut"]
            oran90 = (uretim + onsel * 3) / (max(st["dakika"], 450) / 90 + 3)   # 3 maçlık önselle büzülmüş
        else:
            oran90 = onsel * 0.8
        if poz in ("G", "Goalkeeper"):
            oran90 = 0.0
        if isabet_canli.get(pid):
            oran90 *= 1 + 0.25 * isabet_canli[pid]
        adaylar.append({"id": pid, "ad": bilgi.get("name") or p.get("name"), "foto": bilgi.get("photo"),
                        "pozisyon": poz, "numara": p.get("number"),
                        "sezon_gol": (st or {}).get("gol", 0), "sezon_dk": (st or {}).get("dakika", 0),
                        "penalti_gol": (st or {}).get("penalti_gol", 0),
                        "mac_isabet": isabet_canli.get(pid, 0), "_oran": oran90})
    toplam = sum(a["_oran"] for a in adaylar) or 1
    for a in adaylar:
        pay = a.pop("_oran") / toplam
        a["pay"] = round(pay, 3)
        a["olasilik"] = round(1 - math.exp(-lam_kalan * pay), 3)
    adaylar.sort(key=lambda a: a["olasilik"], reverse=True)
    return {"kadro_aciklandi": kadro_var, "oyuncular": adaylar[:8]}


def isim_eslesir(a: str, b: str) -> bool:
    a, b = _sade(a), _sade(b)
    if not a or not b:
        return False
    sa, sb = a.replace(".", " ").split(), b.replace(".", " ").split()
    return sa[-1] == sb[-1] and (sa[0][0] == sb[0][0] or len(sa) == 1 or len(sb) == 1)
