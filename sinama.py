"""Geriye dönük sınama: ilk yarı / ikinci yarı modelini bitmiş maçlarda dener.

Disiplin: bir kupon modeli, gerçekleşmiş maçlarda ölçülmeden "güvenilir" sayılmaz.
Her bitmiş maç için maç önü beklenen goller (takım sezon istatistikleri) → yarilar modeli →
her pazar seçeneğinin olasılığı; gerçekleşen İY/MS skoruyla karşılaştırılır.

Ölçüler:
- Brier skoru (düşük = iyi) ve "temel" karşılaştırması: örneklemdeki ortalama oranı herkese veren saf tahmin.
  Model temelden iyi değilse o pazarda kupon önerilmemeli.
- Kalibrasyon: %60 dediğimiz olaylar gerçekten ~%60 mı gerçekleşmiş (olasılık kovaları).
- Piyasa kıyası: maç önü oranları alınabilen maçlarda, piyasanın (marjı çıkarılmış) Brier skoru.

Not: takım istatistikleri her maç için o maçtan bir gün öncesine kadar kesilir (teams/statistics?date=);
böylece model sınanan maçın sonucunu ya da sonraki maçları "görmez" (geleceğe bakma yanlılığı yok).
"""
from __future__ import annotations

import json
import threading
import time
import traceback
from datetime import date, timedelta
from pathlib import Path

VERI = Path(__file__).parent / "veri" / "sinama.json"
CALISIYOR = threading.Event()

# Sınanan pazarlar: (pazar, secim, cizgi)
PAZARLAR = [("İY Alt/Üst", "Üst", 0.5), ("İY Alt/Üst", "Üst", 1.5), ("İY 1X2", "1", None), ("İY 1X2", "X", None),
            ("İY 1X2", "2", None), ("İY KG", "Var", None), ("2Y Alt/Üst", "Üst", 0.5), ("2Y Alt/Üst", "Üst", 1.5),
            ("2Y 1X2", "1", None), ("2Y 1X2", "X", None), ("2Y 1X2", "2", None), ("2Y KG", "Var", None),
            ("Golcü Yarı", "2Y", None), ("İki Yarıda Gol", "Var", None)]
ONEMLI = {2, 3, 848, 203, 204, 206, 39, 140, 135, 78, 61, 88, 94, 144, 40, 79, 136, 141, 62, 197, 179, 45, 143, 137, 81, 66}


def _anahtar(p, s, c) -> str:
    return f"{p} {c if c is not None else ''} {s}".replace("  ", " ").strip()


def _gerceklesti(p, s, c, ht, ft) -> bool | None:
    import yarilar
    fx = {"score": {"halftime": {"home": ht[0], "away": ht[1]}, "fulltime": {"home": ft[0], "away": ft[1]}},
          "goals": {"home": ft[0], "away": ft[1]}}
    r = yarilar.yari_sonuc({"pazar": p, "secim": s, "cizgi": c}, fx)
    return None if r == "belirsiz" else r == "kazandi"


def _piyasa(api, fid: int) -> dict:
    """Maç önü oranlarından yarı pazarlarının marjı çıkarılmış olasılıkları."""
    import yarilar
    try:
        r = api.oranlar(fid)
    except Exception:
        return {}
    if not r:
        return {}
    gruplar: dict[tuple, dict] = {}
    ms: dict[str, list] = {}
    for b in (r[0].get("bookmakers") or [])[:3]:
        for bet in b.get("bets") or []:
            ad = (bet.get("name") or "").strip().lower()
            if ad in ("match winner", "double chance"):
                for v in bet.get("values") or []:
                    k = {"home": "1", "draw": "X", "away": "2", "home/draw": "1X", "draw/away": "X2", "home/away": "12"}.get(
                        str(v.get("value", "")).strip().lower())
                    try:
                        if k:
                            ms.setdefault(k, []).append(float(v.get("odd")))
                    except (TypeError, ValueError):
                        pass
                continue
            for v in bet.get("values") or []:
                try:
                    o = float(v.get("odd"))
                except (TypeError, ValueError):
                    continue
                k = yarilar.oran_ayikla(bet.get("name") or "", str(v.get("value", "")), v.get("handicap"))
                if not k or o <= 1:
                    continue
                g = gruplar.setdefault((k["pazar"], k.get("cizgi")), {})
                g.setdefault(k["secim"], []).append(o)
    out = {}
    for (p, c), secenekler in gruplar.items():
        ort = {s: sum(v) / len(v) for s, v in secenekler.items()}
        beklenen = {"İY 1X2": 3, "2Y 1X2": 3, "Golcü Yarı": 3, "İY/MS": 9}.get(p, 2)
        if len(ort) != beklenen:
            continue
        ters = {s: 1 / o for s, o in ort.items()}
        t = sum(ters.values())
        for s, x in ters.items():
            out[_anahtar(p, s, c)] = x / t
    out["_ms_oran"] = {k: sum(v) / len(v) for k, v in ms.items()}
    return out


def sina(api, gun_sayisi: int = 7, en_fazla: int = 160, piyasa: bool = True) -> dict:
    import analyzer
    import model as M
    import yarilar
    maclar = []
    for i in range(1, gun_sayisi + 1):
        g = (date.today() - timedelta(days=i)).isoformat()
        try:
            maclar += [f for f in api.gunun_maclari(g) if f["fixture"]["status"]["short"] == "FT"
                       and f["league"]["id"] in ONEMLI and ((f.get("score") or {}).get("halftime") or {}).get("home") is not None]
        except Exception:
            continue
    maclar = maclar[:en_fazla]
    kayitlar, surprizler = [], []
    for f in maclar:
        try:
            lig, tk = f["league"], f["teams"]
            # Geleceğe bakma yanlılığını önle: yalnızca maçtan ÖNCEKİ günün sonuna kadarki istatistikler
            once = (date.fromisoformat(f["fixture"]["date"][:10]) - timedelta(days=1)).isoformat()
            ist_ev = api.takim_istatistik(lig["id"], lig["season"], tk["home"]["id"], tarih=once)
            ist_dep = api.takim_istatistik(lig["id"], lig["season"], tk["away"]["id"], tarih=once)
            if not ist_ev or not ist_dep:
                continue
            lh, la = M.mac_oncesi_beklenen(analyzer.takim_profili(tk["home"]["name"], ist_ev),
                                           analyzer.takim_profili(tk["away"]["name"], ist_dep))
            mat = yarilar.yari_matrisleri(lh, la, "NS", None, (0, 0), None)
            ht = (f["score"]["halftime"]["home"], f["score"]["halftime"]["away"])
            ft = (f["score"]["fulltime"]["home"], f["score"]["fulltime"]["away"]) if (f["score"].get("fulltime") or {}).get("home") is not None \
                else (f["goals"]["home"], f["goals"]["away"])
            pz = _piyasa(api, f["fixture"]["id"]) if piyasa else {}
            sur = _surpriz_kaydi(lh, la, pz.get("_ms_oran") or {}, ft, ist_ev, ist_dep)
            if sur:
                surprizler.append(sur)
            for p, s, c in PAZARLAR:
                o = yarilar.yari_olasiligi(mat, {"pazar": p, "secim": s, "cizgi": c})
                g = _gerceklesti(p, s, c, ht, ft)
                if o is None or g is None:
                    continue
                k = _anahtar(p, s, c)
                kayitlar.append({"pazar": k, "p": o, "g": 1 if g else 0, "piyasa": pz.get(k)})
        except Exception:
            traceback.print_exc()
            continue
    d = ozetle(kayitlar, len(maclar))
    d["surpriz"] = surpriz_ozet(surprizler)
    d["sizintisiz"] = True          # istatistikler maç tarihinden önceye kesildi
    return d


def _surpriz_kaydi(lh, la, oran: dict, ft, ist_ev, ist_dep) -> dict | None:
    """gunluk.surpriz_degerlendir ile AYNI kural: piyasa favorisi ≥%50, model en az 7 puan daha düşük (ya da ters favori),
    iki takım da bu turnuvada ≥10 maç oynamış."""
    import model as M
    if not all(oran.get(k) for k in ("1", "X", "2")):
        return None
    n_ev = int(((ist_ev or {}).get("fixtures") or {}).get("played", {}).get("total") or 0)
    n_dep = int(((ist_dep or {}).get("fixtures") or {}).get("played", {}).get("total") or 0)
    ters = {k: 1 / oran[k] for k in ("1", "X", "2")}
    t = sum(ters.values())
    pz = {k: v / t for k, v in ters.items()}
    fav = "1" if pz["1"] >= pz["2"] else "2"
    m = M.skor_matrisi(lh, la)
    md = {"1": sum(v for (h, a), v in m.items() if h > a), "X": sum(v for (h, a), v in m.items() if h == a),
          "2": sum(v for (h, a), v in m.items() if h < a)}
    sonuc = "1" if ft[0] > ft[1] else "X" if ft[0] == ft[1] else "2"
    kayit = {"fav": fav, "p_piyasa": pz[fav], "p_model": md[fav], "fav_kazandi": sonuc == fav,
             "az_veri": min(n_ev, n_dep) < 10}
    model_fav = max(md, key=md.get)
    kayit["aday"] = (pz[fav] >= 0.50 and not kayit["az_veri"]
                     and (pz[fav] - md[fav] >= 0.07 or (model_fav != fav and md[model_fav] - md[fav] > 0.03)))
    kayit["aday_az_veri"] = (pz[fav] >= 0.50 and kayit["az_veri"] and pz[fav] - md[fav] >= 0.07)
    karsi = "X2" if fav == "1" else "1X"
    kayit["cs_oran"] = oran.get(karsi)
    return kayit


def surpriz_ozet(kayitlar: list[dict]) -> dict:
    """Sürpriz yönteminin kanıtı: aday maçlarda favori piyasanın beklediğinden belirgin az mı kazandı,
    favoriye karşı çifte şans (piyasa oranıyla) uzun vadede kazandırdı mı?"""
    def grup(rs):
        if not rs:
            return {"n": 0}
        n = len(rs)
        cs = [r for r in rs if r.get("cs_oran")]
        roi = (sum((r["cs_oran"] - 1) if not r["fav_kazandi"] else -1 for r in cs) / len(cs)) if cs else None
        return {"n": n, "fav_gercek": round(sum(r["fav_kazandi"] for r in rs) / n, 3),
                "piyasa_ort": round(sum(r["p_piyasa"] for r in rs) / n, 3),
                "model_ort": round(sum(r["p_model"] for r in rs) / n, 3),
                "cs_roi": round(roi, 3) if roi is not None else None, "cs_n": len(cs)}
    aday_k = [r for r in kayitlar if r["aday"]]
    aday = grup(aday_k)
    az = grup([r for r in kayitlar if r["aday_az_veri"]])
    kontrol = grup([r for r in kayitlar if not r["aday"] and not r["aday_az_veri"] and r["p_piyasa"] >= 0.5])
    # Anlamlılık: favori kazanma sayısının piyasa beklentisinden sapması (z puanı)
    z = None
    if aday_k:
        beklenen = sum(r["p_piyasa"] for r in aday_k)
        varyans = sum(r["p_piyasa"] * (1 - r["p_piyasa"]) for r in aday_k) or 1e-9
        z = round((beklenen - sum(r["fav_kazandi"] for r in aday_k)) / varyans ** 0.5, 2)
    aday["z"] = z
    fark_aday = (aday.get("piyasa_ort", 0) - aday.get("fav_gercek", 0)) if aday["n"] else 0
    fark_kontrol = (kontrol.get("piyasa_ort", 0) - kontrol.get("fav_gercek", 0)) if kontrol["n"] else 0
    if aday["n"] < 100:
        karar, kanit = (f"kanıtlanmadı: yetersiz örnek ({aday['n']} aday maç; en az 100 gerekli"
                        + (f"; kontrol grubundaki favoriler de piyasanın {round(fark_kontrol*100)} puan altında kaldı, yani bu dönem genel olarak favoriler kötü gitti" if fark_kontrol > 0.03 else "")
                        + ")"), False
    elif z is None or z < 2:
        karar, kanit = f"kanıtlanmadı: fark istatistiksel olarak anlamlı değil (z={z}; en az 2 gerekli)", False
    elif fark_aday - fark_kontrol < 0.05:
        karar, kanit = "kanıtlanmadı: aday maçlar, sürpriz işareti olmayan favorilerden belirgin farklı değil", False
    elif (aday["cs_roi"] or -1) <= 0:
        karar, kanit = "kanıtlanmadı: favoriye karşı bahis piyasa oranlarıyla kârlı değil", False
    else:
        karar, kanit = "kanıtlandı: aday maçlarda favori anlamlı şekilde az kazandı, kontrol grubundan farklı ve karşı bahis kârlı", True
    return {"aday": aday, "az_veri_adaylari": az, "kontrol": kontrol, "karar": karar, "kanitlandi": kanit,
            "toplam_mac": len(kayitlar)}


def ozetle(kayitlar: list[dict], mac_sayisi: int) -> dict:
    out = {"zaman": time.time(), "mac_sayisi": mac_sayisi, "pazarlar": []}
    for k in dict.fromkeys(r["pazar"] for r in kayitlar):
        rs = [r for r in kayitlar if r["pazar"] == k]
        n = len(rs)
        ort = sum(r["g"] for r in rs) / n
        brier = sum((r["p"] - r["g"]) ** 2 for r in rs) / n
        temel = sum((ort - r["g"]) ** 2 for r in rs) / n
        pr = [r for r in rs if r["piyasa"] is not None]
        kova = []
        for alt, ust in ((0, .3), (.3, .45), (.45, .55), (.55, .7), (.7, 1.01)):
            b = [r for r in rs if alt <= r["p"] < ust]
            if len(b) >= 3:
                kova.append({"aralik": f"%{int(alt*100)}–{min(int(ust*100), 100)}", "n": len(b),
                             "tahmin": round(sum(r["p"] for r in b) / len(b), 3), "gercek": round(sum(r["g"] for r in b) / len(b), 3)})
        out["pazarlar"].append({
            "pazar": k, "n": n, "gerceklesme": round(ort, 3), "ort_tahmin": round(sum(r["p"] for r in rs) / n, 3),
            "brier": round(brier, 4), "temel_brier": round(temel, 4),
            "beceri": round(1 - brier / temel, 3) if temel > 0 else None,
            "piyasa_n": len(pr),
            "piyasa_brier": round(sum((r["piyasa"] - r["g"]) ** 2 for r in pr) / len(pr), 4) if pr else None,
            "model_brier_ayni": round(sum((r["p"] - r["g"]) ** 2 for r in pr) / len(pr), 4) if pr else None,
            "kovalar": kova,
            "karar": _karar(n, brier, temel, ort, sum(r["p"] for r in rs) / n)})
    return out


def _karar(n, brier, temel, gercek, tahmin) -> str:
    if n < 25:
        return "yetersiz örnek"
    if brier <= temel * 0.99 and abs(gercek - tahmin) <= 0.06:
        return "güvenilir"
    if abs(gercek - tahmin) > 0.10:
        return "sapmalı: kalibrasyon gerekli"
    return "temelden iyi değil: kuponda düşük ağırlık"


def yukle() -> dict | None:
    try:
        return json.loads(VERI.read_text(encoding="utf-8"))
    except Exception:
        return None


def arkaplan(api, gun_sayisi: int = 7) -> bool:
    if CALISIYOR.is_set():
        return False
    CALISIYOR.set()

    def is_():
        try:
            d = sina(api, gun_sayisi)
            VERI.parent.mkdir(exist_ok=True)
            gecici = VERI.with_suffix(".tmp")
            gecici.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            gecici.replace(VERI)
        except Exception:
            traceback.print_exc()
        finally:
            CALISIYOR.clear()
    threading.Thread(target=is_, daemon=True).start()
    return True
