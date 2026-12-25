"""Maçın gidişatı: her analizde istatistik anlık görüntüsü saklanır, son X dakikadaki değişim hesaplanır."""
from __future__ import annotations

import threading
import time

_kilit = threading.Lock()
_gecmis: dict[int, list[dict]] = {}      # fixture_id -> anlık görüntüler (dakika sırasıyla)
TUTULAN = 240


def kaydet(fid: int, a: dict):
    c = a.get("canli")
    if not c:
        return
    k = a.get("korner") or {}
    kt = a.get("kart") or {}
    o = a.get("olasiliklar") or {}
    z = a.get("zamanlama") or {}
    an = {
        "t": time.time(), "dk": c["dakika"], "skor": c["skor"],
        "sut": dict(c.get("toplam_sut") or {}), "isabet": dict(c.get("isabetli_sut") or {}),
        "xg": dict(c.get("xg") or {}),
        "korner": {"ev": k.get("ev"), "dep": k.get("dep")} if not k.get("veri_yok") else {},
        "kart": {"ev": (kt.get("takim") or {}).get("ev", {}).get("mevcut"),
                 "dep": (kt.get("takim") or {}).get("dep", {}).get("mevcut")} if kt else {},
        "p_ev_gol": z.get("ev_gol_atar"), "p_dep_gol": z.get("dep_gol_atar"),
        "p1": (o.get("1X2") or {}).get("1"), "p2": (o.get("1X2") or {}).get("2"),
    }
    with _kilit:
        g = _gecmis.setdefault(fid, [])
        if g and g[-1]["dk"] == an["dk"] and g[-1]["skor"] == an["skor"]:
            g[-1] = an           # aynı dakikada son hali tut
        else:
            g.append(an)
        del g[:-TUTULAN]


def _fark(yeni: dict, eski: dict, alan: str, taraf: str):
    a, b = (yeni.get(alan) or {}).get(taraf), (eski.get(alan) or {}).get(taraf)
    if a is None or b is None:
        return None
    return max(round(a - b, 2), 0)        # istatistik geriye gitmez (API düzeltmelerine karşı)


def ozet(fid: int, son_dk: int = 10) -> dict | None:
    with _kilit:
        g = list(_gecmis.get(fid) or [])
    if len(g) < 2:
        return None
    yeni = g[-1]
    eski = next((x for x in reversed(g) if yeni["dk"] - x["dk"] >= son_dk), g[0])
    aralik = yeni["dk"] - eski["dk"]
    if aralik < 3:
        return None
    d = {"aralik_dk": aralik, "bas_dk": eski["dk"], "bit_dk": yeni["dk"], "skor_once": eski["skor"], "skor_simdi": yeni["skor"]}
    for alan in ("sut", "isabet", "xg", "korner", "kart"):
        d[alan] = {"ev": _fark(yeni, eski, alan, "ev"), "dep": _fark(yeni, eski, alan, "dep")}
    for p in ("p_ev_gol", "p_dep_gol", "p1", "p2"):
        if yeni.get(p) is not None and eski.get(p) is not None:
            d[p] = {"once": eski[p], "simdi": yeni[p]}

    # Baskı puanı: şut + 2×isabet + 1.5×korner + 4×xG (son aralıkta)
    def puan(t):
        v = lambda alan: (d[alan][t] or 0)
        return v("sut") + 2 * v("isabet") + 1.5 * v("korner") + 4 * v("xg")
    pe, pd = puan("ev"), puan("dep")
    d["baski"] = {"ev": round(pe, 1), "dep": round(pd, 1),
                  "taraf": "ev" if pe > pd * 1.5 and pe >= 3 else "dep" if pd > pe * 1.5 and pd >= 3 else "dengeli"}
    return d


def son_olaylar(fx: dict, dakika: int, pencere: int = 15, olay_listesi: list | None = None) -> list[str]:
    ev_id = fx["teams"]["home"]["id"]
    # analyzer.skorla_uzlastir'ın skora yansımadı dediği goller burada da "GOL" yazılmaz
    suphe = {(o["dk"], o["ek"], o["taraf"], o["oyuncu"]) for o in (olay_listesi or []) if o.get("tip") == "suphe"}
    adlar = {fx["teams"]["home"]["id"]: fx["teams"]["home"]["name"], fx["teams"]["away"]["id"]: fx["teams"]["away"]["name"]}
    out = []
    for e in fx.get("events") or []:
        t = e.get("time") or {}
        dk = int(t.get("elapsed") or 0) + int(t.get("extra") or 0)
        if dk < dakika - pencere:
            continue
        tip, det = e.get("type"), e.get("detail") or ""
        oy = (e.get("player") or {}).get("name") or ""
        takim = adlar.get((e.get("team") or {}).get("id"), "")
        taraf = "ev" if (e.get("team") or {}).get("id") == ev_id else "dep"
        if tip == "Goal" and "Missed" not in det and \
                (int(t.get("elapsed") or 0), int(t.get("extra") or 0), taraf, (e.get("player") or {}).get("name")) in suphe:
            out.append(f"{dk}' ❔ {takim} golü skora yansımadı (iptal edilmiş olabilir)")
        elif tip == "Goal" and "Missed" not in det:
            out.append(f"{dk}' ⚽ GOL {takim}" + (f" ({oy})" if oy else "") + (" [penaltı]" if "Penalty" in det else "")
                       + (" [kendi kalesine]" if "Own" in det else ""))
        elif tip == "Goal":
            out.append(f"{dk}' ❌ Kaçan penaltı {takim}" + (f" ({oy})" if oy else ""))
        elif tip == "Card":
            out.append(f"{dk}' {'🟥' if 'Red' in det else '🟨'} {takim}" + (f" ({oy})" if oy else ""))
        elif tip == "Var":
            out.append(f"{dk}' 📺 VAR {takim}: {det}")
        elif (tip or "").lower() == "subst":
            out.append(f"{dk}' 🔄 Değişiklik {takim}")
    return out[-8:]
