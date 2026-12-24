"""📒 Yayınlanan tahmin defteri: sistemin kullanıcıya gösterdiği HER bahis tahmini maç başlamadan kaydedilir,
maç bitince kendiliğinden sonuçlandırılır. Amaç: "performansımız ne?" sorusuna seçmeden, silmeden cevap vermek.

Kaynaklar:
  yorumcu_iyms   🎙 Yorumcunun İY/MS bahsi (tek seçim)
  yorumcu_cift   🛡 Daha sağlamı: aynı maç sonucuna giden iki İY/MS (iki ayrı bahis, tutar oranla bölünür)
  on_karar       🗒 Maç öncesi yorumun "oyna/izle" kararı
  sl_masa        🏆 Şampiyonlar Ligi tahmin masası (ajan + denetçi) seçimleri

Kurallar: bir maçın tahmini başlama saatine kadar güncellenebilir (son hali sayılır); başladıktan sonra
dokunulmaz, hiçbir kayıt silinmez. Birim tutar 1: kazanırsa oran-1, kaybederse -1, iade 0.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone

DOSYA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "veri", "yayinlanan.json")
_KILIT = threading.Lock()
KAYNAK_AD = {"yorumcu_iyms": "🎙 Yorumcunun İY/MS bahsi", "yorumcu_cift": "🛡 İY/MS daha sağlamı (iki bahis)",
             "on_karar": "🗒 Maç öncesi karar", "sl_masa": "🏆 ŞL tahmin masası",
             "ist_gol": "📈 İstatistikçi · gol", "ist_korner": "📈 İstatistikçi · korner", "ist_kart": "📈 İstatistikçi · kart", "en_saglam": "🛡 Günün en sağlam seçimleri"}


def _oku() -> dict:
    try:
        with open(DOSYA, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"kayitlar": []}


def _yaz(d: dict) -> None:
    os.makedirs(os.path.dirname(DOSYA), exist_ok=True)
    gecici = DOSYA + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(gecici, DOSYA)


def _baslamis(saat: str | None) -> bool:
    if not saat:
        return False
    try:
        return datetime.fromisoformat(saat).timestamp() <= time.time()
    except ValueError:
        return False


def kaydet(fid: int, mac: str, saat: str | None, kaynak: str, baslik: str, kural: dict,
           oran: float | None, p: float | None, not_: str = "") -> bool:
    """Başlamamış maç için tahmini kaydeder/günceller. Başlamışsa False (dokunulmaz)."""
    if not kural or _baslamis(saat):
        return False
    anahtar = f"{int(fid)}|{kaynak}|{baslik if kaynak == 'sl_masa' else ''}"
    with _KILIT:
        d = _oku()
        eski = next((k for k in d["kayitlar"] if k["anahtar"] == anahtar), None)
        yeni = {"anahtar": anahtar, "fid": int(fid), "mac": mac, "saat": saat, "kaynak": kaynak, "baslik": baslik,
                "kural": kural, "oran": round(oran, 2) if oran else None, "p": round(p, 3) if p is not None else None,
                "not": not_, "durum": "bekliyor", "zaman": time.time()}
        if eski:
            if eski["durum"] != "bekliyor":
                return False
            if all(eski.get(k) == yeni[k] for k in ("baslik", "kural", "oran")):
                return True
            eski.update(yeni)
        else:
            d["kayitlar"].append(yeni)
        _yaz(d)
    return True


def _sonuc(kural: dict, fx: dict) -> str:
    import kayit
    if kural.get("tip") == "istat":
        import istatistik
        return istatistik.sonuc(kural, fx)
    if kural.get("tip") == "veya":                       # iki ayrı bahis: biri tutarsa kazanır
        s = [kayit.sonuc_hesapla(k, fx) for k in kural["kurallar"]]
        if "belirsiz" in s:
            return "belirsiz"
        return "kazandi" if "kazandi" in s else "kaybetti"
    return kayit.sonuc_hesapla(kural, fx)


def coz(api, en_fazla: int = 40) -> int:
    """Bitmiş maçların bekleyen kayıtlarını sonuçlandırır (başlangıçtan 2 saat sonra denenir)."""
    with _KILIT:
        bekleyen = [k for k in _oku()["kayitlar"] if k["durum"] == "bekliyor" and k.get("saat")]
    sinir = time.time() - 2 * 3600
    import kayit
    fidler, ilk_saat = [], {}
    for k in bekleyen:
        try:
            if datetime.fromisoformat(k["saat"]).timestamp() < sinir and k["fid"] not in fidler:
                fidler.append(k["fid"])
                ilk_saat[k["fid"]] = k["saat"]
        except ValueError:
            pass
    sonuc = {}
    for fid in fidler[:en_fazla]:
        try:
            fx = api.mac(fid)
        except Exception:
            continue
        if (fx["fixture"]["status"]["short"] or "") in ("FT", "AET", "PEN"):
            sonuc[fid] = fx
        elif fx["fixture"]["status"]["short"] in ("CANC", "ABD", "AWD", "WO", "PST"):
            sonuc[fid] = "iptal"
        elif kayit.ertelendi_mi(fx, ilk_saat[fid]):       # 48 saatten uzun ertelendi: iade
            sonuc[fid] = "iptal"
    n = 0
    with _KILIT:
        d = _oku()
        for k in d["kayitlar"]:
            fx = sonuc.get(k["fid"])
            if k["durum"] != "bekliyor" or fx is None:
                continue
            r = "iade" if fx == "iptal" else _sonuc(k["kural"], fx)
            if r == "belirsiz" and time.time() - (k.get("zaman") or 0) > 3 * 86400:
                r = "iade"                                    # 3 günde istatistik gelmediyse: sayılmaz
            if r in ("kazandi", "kaybetti", "iade"):
                k["durum"] = r
                if fx != "iptal":
                    sk = (fx.get("score") or {})
                    ht, ft = sk.get("halftime") or {}, sk.get("fulltime") or fx.get("goals") or {}
                    k["skor"] = f"İY {ht.get('home')}-{ht.get('away')} · MS {ft.get('home')}-{ft.get('away')}"
                k["cozum"] = time.time()
                n += 1
        if n:
            _yaz(d)
    return n


def ozet() -> dict:
    d = _oku()
    out = {}
    for k in d["kayitlar"]:
        o = out.setdefault(k["kaynak"], {"ad": KAYNAK_AD.get(k["kaynak"], k["kaynak"]), "toplam": 0, "bekliyor": 0,
                                          "cozulen": 0, "kazandi": 0, "iade": 0, "kar": 0.0, "p_toplam": 0.0})
        o["toplam"] += 1
        if k["durum"] == "bekliyor":
            o["bekliyor"] += 1
            continue
        if k["durum"] == "iade":
            o["iade"] += 1
            continue
        o["cozulen"] += 1
        o["p_toplam"] += k.get("p") or 0
        if k.get("oran"):
            o["oranli"] = o.get("oranli", 0) + 1
            o["kar"] += (k["oran"] - 1) if k["durum"] == "kazandi" else -1
        if k["durum"] == "kazandi":
            o["kazandi"] += 1
    for o in out.values():
        n = o["cozulen"]
        o["isabet"] = round(o["kazandi"] / n, 3) if n else None
        o["beklenen_isabet"] = round(o.pop("p_toplam") / n, 3) if n else None
        o["roi"] = round(o["kar"] / o["oranli"], 3) if o.get("oranli") else None
        o["kar"] = round(o["kar"], 2)
        o["yeterli"] = n >= 50
    son = sorted(d["kayitlar"], key=lambda k: (k.get("saat") or "", k["kaynak"]), reverse=True)[:60]
    return {"kaynaklar": out, "son": son}
