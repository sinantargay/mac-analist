"""⏱️ Yarı payı sınaması: golün ilk yarıya düşme payı takıma / lige göre ayarlanırsa tahmin iyileşir mi?

Bugünkü model her maçta aynı payı kullanır (model._dk_agirlik: İY ≈ %41, 2Y ≈ %59).
Bu sınama, diskteki bitmiş maç detaylarından (veri/mac_detay/*.json, devre ve maç sonu skoru) şunu ölçer:
  maçtaki toplam gol N biliniyorsa, ilk yarı gol sayısı H ~ Binom(N, p).
  p için dört aday karşılaştırılır (hepsi o maçı DIŞARIDA bırakarak, yalnız ÖNCEKİ maçlardan hesaplanır):
    sabit  : modelin temel payı
    genel  : bütün önceki maçlardaki gerçek pay (az veride sabite doğru büzülür)
    lig    : o ligin önceki maçlarındaki pay (az veride genel paya doğru büzülür)
    takim  : iki takımın önceki maçlarındaki pay (az veride lige / sabite doğru büzülür)
  Ölçüt: ortalama log-olabilirlik farkı (sabite göre) ve %95 güven aralığı. Aralık sıfırın üstünde değilse
  "iyileşme kanıtlanmadı" denir ve model değiştirilmez.
Model dosyalarına dokunmaz; yalnız ölçer.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

VERI = Path(__file__).with_name("veri")
BUZULME_LIG = 60.0       # lig payı: 60 golün ağırlığı kadar sabite çekilir
BUZULME_TAKIM = 40.0     # takım payı: 40 golün ağırlığı kadar lig payına çekilir


def sabit_pay() -> float:
    """Modelin AYARSIZ (temel) ilk yarı payı: İY ağırlığı 0.85 × 45 dk, 2Y ağırlığı 1.15 × 48 dk."""
    import model as M
    iy = M.IY_AGIRLIK * 45
    return iy / (iy + M.IIY_AGIRLIK * 48)


def maclari_oku(klasor: Path | None = None) -> list[dict]:
    klasor = klasor or (VERI / "mac_detay")
    out = []
    for p in sorted(klasor.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            ht, ft = d["score"]["halftime"], d["score"]["fulltime"]
            if None in (ht.get("home"), ht.get("away"), ft.get("home"), ft.get("away")):
                continue
            if (d["fixture"]["status"]["short"]) not in ("FT", "AET", "PEN"):
                continue
            out.append({"fid": d["fixture"]["id"], "ts": d["fixture"].get("timestamp") or 0,
                        "lig": d["league"]["id"], "lig_ad": d["league"].get("name"),
                        "ev": d["teams"]["home"]["id"], "dep": d["teams"]["away"]["id"],
                        "h": ht["home"] + ht["away"], "n": ft["home"] + ft["away"]})
        except Exception:
            continue
    out.sort(key=lambda m: (m["ts"], m["fid"]))
    return out


def _ll(h: int, n: int, p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return h * math.log(p) + (n - h) * math.log(1 - p)          # binom katsayısı her adayda aynı: düşer


def sina(maclar: list[dict] | None = None, en_az_onceki: int = 0) -> dict:
    maclar = maclari_oku() if maclar is None else maclar
    p0 = sabit_pay()
    lig_h, lig_n, tk_h, tk_n = {}, {}, {}, {}
    fark_genel, fark_lig, fark_takim, top_h, top_n = [], [], [], 0, 0
    for m in maclar:                                     # zaman sırasıyla: yalnız önceki maçlar kullanılır
        h, n = m["h"], m["n"]
        if n > 0:
            p_genel = (top_h + BUZULME_LIG * p0) / (top_n + BUZULME_LIG)
            lh, ln = lig_h.get(m["lig"], 0), lig_n.get(m["lig"], 0)
            p_lig = (lh + BUZULME_LIG * p_genel) / (ln + BUZULME_LIG)
            pt = []
            for t in (m["ev"], m["dep"]):
                th, tn = tk_h.get(t, 0), tk_n.get(t, 0)
                pt.append((th + BUZULME_TAKIM * p_lig) / (tn + BUZULME_TAKIM))
            p_tk = sum(pt) / 2
            ll0 = _ll(h, n, p0)
            fark_genel.append((_ll(h, n, p_genel) - ll0) / n)
            fark_lig.append((_ll(h, n, p_lig) - ll0) / n)
            fark_takim.append((_ll(h, n, p_tk) - ll0) / n)
        for anahtar, sz_h, sz_n in ((m["lig"], lig_h, lig_n), (m["ev"], tk_h, tk_n), (m["dep"], tk_h, tk_n)):
            sz_h[anahtar] = sz_h.get(anahtar, 0) + h
            sz_n[anahtar] = sz_n.get(anahtar, 0) + n
        top_h, top_n = top_h + h, top_n + n

    def ozet(L):
        k = len(L)
        if k < 2:
            return {"n": k}
        o = sum(L) / k
        sd = math.sqrt(sum((x - o) ** 2 for x in L) / (k - 1))
        alt, ust = o - 1.96 * sd / math.sqrt(k), o + 1.96 * sd / math.sqrt(k)
        return {"n": k, "gol_basina_logolab_farki": round(o, 5), "alt": round(alt, 5), "ust": round(ust, 5),
                "karar": "iyileşme kanıtlandı" if alt > 0 else ("kötüleşme" if ust < 0 else "iyileşme kanıtlanmadı")}

    return {"mac": len(maclar), "gol": top_n, "gercek_iy_payi": round(top_h / top_n, 4) if top_n else None,
            "model_iy_payi": round(p0, 4), "genel_pay": ozet(fark_genel), "lig_payi": ozet(fark_lig), "takim_payi": ozet(fark_takim),
            "not": "Fark > 0 → aday, sabit paydan daha iyi tahmin ediyor. Aralığın alt ucu sıfırın üstünde değilse kanıt yok."}


def ayar_kaydet(sonuc: dict | None = None) -> dict:
    """Sınamayı çalıştırır, sonucu veri/yari_ayar.json'a yazar ve modele uygular.
    Düzeltme yalnız "genel pay" ileriye dönük sınamada kanıtlandıysa açılır; kanıt kaybolursa kapanır."""
    import time
    import model as M
    s = sonuc or sina()
    p0, p = s["model_iy_payi"], s.get("gercek_iy_payi")
    kanit = (s.get("genel_pay") or {}).get("karar") == "iyileşme kanıtlandı" and p is not None
    carpan = (p * M.IIY_AGIRLIK * 48) / ((1 - p) * M.IY_AGIRLIK * 45) if kanit else 1.0
    d = {**s, "kanitlandi": kanit, "iy_carpani": round(carpan, 4), "zaman": time.strftime("%Y-%m-%d %H:%M"),
         "uygulanan_iy_payi": round(p, 4) if kanit else p0}
    VERI.mkdir(parents=True, exist_ok=True)
    gecici = VERI / "yari_ayar.tmp"
    gecici.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    gecici.replace(VERI / "yari_ayar.json")
    M.IY_CARPAN = min(max(carpan, 0.8), 1.3) if kanit else 1.0
    return d


def rapor() -> dict:
    try:
        return json.loads((VERI / "yari_ayar.json").read_text(encoding="utf-8"))
    except Exception:
        return {"karar": "henüz sınanmadı"}


def dongu(aralik_sn: int = 24 * 3600) -> None:
    import time
    import traceback
    time.sleep(300)
    while True:
        try:
            d = ayar_kaydet()
            print("⏱️ Yarı payı sınaması:", d["mac"], "maç, genel:", (d.get("genel_pay") or {}).get("karar"))
        except Exception:
            traceback.print_exc()
        time.sleep(aralik_sn)


if __name__ == "__main__":
    import sys
    k = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    print(json.dumps(sina(maclari_oku(k)), ensure_ascii=False, indent=2))
