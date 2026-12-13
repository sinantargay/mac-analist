"""Hakem ve lig kart istatistikleri.

API-Football'da hazır hakem istatistiği yok; ligin son ~120 bitmiş maçını 20'şerli
gruplar halinde çekip (lig başına ~7 istek) hakem başına kart ortalamasını kendimiz
hesaplıyoruz. Sonuç 'veri/' klasörüne kaydedilir ve 24 saat geçerlidir.
Hesap arka planda yapılır; hazır olana kadar lig ortalaması kullanılır.
"""
from __future__ import annotations

import json
import queue
import re
import threading
import time
import unicodedata
from pathlib import Path

KLASOR = Path(__file__).with_name("veri")
GECERLILIK_SN = 24 * 3600
SON_MAC = 120

VARSAYILAN_LIG = {"sari_mac": 4.2, "kirmizi_mac": 0.18, "mac_sayisi": 0}


def hakem_anahtari(ad: str | None) -> str | None:
    """'Michael Oliver, England' ve 'M. Oliver' aynı anahtara düşsün: ilk harf + soyad."""
    if not ad:
        return None
    ad = ad.split(",")[0].strip()
    ad = unicodedata.normalize("NFKD", ad).encode("ascii", "ignore").decode().lower()
    parcalar = [p for p in re.split(r"[\s.]+", ad) if p]
    if not parcalar:
        return None
    return (parcalar[0][0] + "_" + parcalar[-1]) if len(parcalar) > 1 else parcalar[0]


def _kart_say(f: dict) -> tuple[int, int] | None:
    sari = kirmizi = 0
    bulundu = False
    for b in f.get("statistics") or []:
        for s in b.get("statistics", []):
            if s.get("type") == "Yellow Cards":
                sari += int(s.get("value") or 0); bulundu = True
            elif s.get("type") == "Red Cards":
                kirmizi += int(s.get("value") or 0); bulundu = True
    if not bulundu:
        olaylar = [e for e in (f.get("events") or []) if e.get("type") == "Card"]
        if not olaylar:
            return None
        for e in olaylar:
            if "Red" in (e.get("detail") or ""):
                kirmizi += 1
            else:
                sari += 1
    return sari, kirmizi


class HakemVerisi:
    def __init__(self, api):
        self.api = api
        KLASOR.mkdir(exist_ok=True)
        self._bellek: dict[tuple, dict] = {}
        self._kuyruk: "queue.Queue[tuple]" = queue.Queue()
        self._bekleyen: set[tuple] = set()
        threading.Thread(target=self._isci, daemon=True).start()

    # ------------------------------------------------------------ dışa açık
    def lig_ve_hakem(self, lig: int, sezon: int, hakem_adi: str | None) -> dict:
        veri = self._yukle(lig, sezon)
        if veri is None:
            self._iste(lig, sezon)
            return {"hazir": False, "lig": VARSAYILAN_LIG, "hakem": None, "hakem_adi": hakem_adi}
        k = hakem_anahtari(hakem_adi)
        h = veri["hakemler"].get(k) if k else None
        return {"hazir": True, "lig": veri["lig"], "hakem": h, "hakem_adi": hakem_adi}

    # ------------------------------------------------------------ iç işler
    def _dosya(self, lig, sezon) -> Path:
        return KLASOR / f"hakem_{lig}_{sezon}.json"

    def _yukle(self, lig, sezon) -> dict | None:
        k = (lig, sezon)
        v = self._bellek.get(k)
        if v and time.time() - v["zaman"] < GECERLILIK_SN:
            return v
        d = self._dosya(lig, sezon)
        if d.exists():
            try:
                v = json.loads(d.read_text(encoding="utf-8"))
                if time.time() - v["zaman"] < GECERLILIK_SN and v.get("surum", 1) >= 2:
                    self._bellek[k] = v
                    return v
            except Exception:
                pass
        return None

    def _iste(self, lig, sezon):
        k = (lig, sezon)
        if k not in self._bekleyen:
            self._bekleyen.add(k)
            self._kuyruk.put(k)

    def _isci(self):
        while True:
            lig, sezon = self._kuyruk.get()
            try:
                self._hesapla(lig, sezon)
            except Exception:
                pass
            finally:
                self._bekleyen.discard((lig, sezon))

    def _hesapla(self, lig, sezon):
        bitmis = self.api.get("fixtures", ttl=GECERLILIK_SN, league=lig, season=sezon, status="FT-AET-PEN")
        bitmis.sort(key=lambda f: f["fixture"].get("timestamp") or 0, reverse=True)
        bitmis = bitmis[:SON_MAC]
        detay = self.api.maclar_detay([f["fixture"]["id"] for f in bitmis]) if bitmis else {}

        hakemler: dict[str, dict] = {}
        top_s = top_k = n = 0
        for f in bitmis:
            d = detay.get(f["fixture"]["id"])
            sayi = _kart_say(d) if d else None
            if sayi is None:
                continue
            s, kr = sayi
            n += 1; top_s += s; top_k += kr
            k = hakem_anahtari(f["fixture"].get("referee"))
            if not k:
                continue
            h = hakemler.setdefault(k, {"ad": f["fixture"]["referee"].split(",")[0].strip(),
                                        "mac": 0, "sari": 0, "kirmizi": 0, "ev": 0, "ber": 0, "dep": 0, "penalti": 0})
            h["mac"] += 1; h["sari"] += s; h["kirmizi"] += kr
            g = f.get("goals") or {}
            if g.get("home") is not None:
                h["ev" if g["home"] > g["away"] else "ber" if g["home"] == g["away"] else "dep"] += 1
            h["penalti"] += sum(1 for e in (d.get("events") or []) if e.get("type") == "Goal"
                                and "Penalty" in (e.get("detail") or "") or (e.get("detail") or "") == "Missed Penalty")
        for h in hakemler.values():
            h["sari_mac"] = round(h["sari"] / h["mac"], 2)
            h["kirmizi_mac"] = round(h["kirmizi"] / h["mac"], 3)
            h["ev_yuzde"] = round(h["ev"] / h["mac"], 3)
            h["ber_yuzde"] = round(h["ber"] / h["mac"], 3)
            h["dep_yuzde"] = round(h["dep"] / h["mac"], 3)
            h["penalti_mac"] = round(h["penalti"] / h["mac"], 3)
        lig_ozet = ({"sari_mac": round(top_s / n, 2), "kirmizi_mac": round(top_k / n, 3), "mac_sayisi": n}
                    if n >= 10 else VARSAYILAN_LIG)
        veri = {"zaman": time.time(), "surum": 2, "lig": lig_ozet, "hakemler": hakemler}
        self._dosya(lig, sezon).write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
        self._bellek[(lig, sezon)] = veri


_ornekler: dict[int, HakemVerisi] = {}


def yonetici(api) -> HakemVerisi:
    k = id(api)
    if k not in _ornekler:
        _ornekler[k] = HakemVerisi(api)
    return _ornekler[k]
