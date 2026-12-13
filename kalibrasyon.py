"""Kendi kendini düzelten kalibrasyon.

Sinyal karnesindeki sonuçlanmış (tekilleştirilmiş) sinyallerden, her kategori için
  p_düzeltilmiş = a + b · p_model
doğrusunu öğrenir. Az veriyle aşırı düzeltme yapmamak için 'önsel' olarak köşegen
(p_düzeltilmiş = p_model) üzerinde ÖNSEL_AGIRLIK kadar sahte gözlem eklenir:
veri az iken düzeltme küçük, veri arttıkça gerçek sonuçlara yaklaşır.
30 dakikada bir yeniden hesaplanır ve veri/kalibrasyon.json'a yazılır.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path

KLASOR = Path(__file__).with_name("veri")
DOSYA = KLASOR / "kalibrasyon.json"
DB = KLASOR / "sinyal_karnesi.db"
ONSEL_AGIRLIK = 120          # köşegene verilen sahte gözlem sayısı
YENILEME_SN = 1800
KATEGORILER = ("Gol", "Korner", "Kart", "Golcü", "Değerli oran")

_kilit = threading.Lock()
_durum: dict = {"zaman": 0, "katsayi": {}}


def tekil_satirlar(c: sqlite3.Connection) -> list[tuple]:
    """Aynı maçta aynı bahsin tekrar kayıtlarını (oran değişimiyle oluşan) tek kayda indirir: ilk kayıt kalır."""
    kolonlar = {r[1] for r in c.execute("PRAGMA table_info(sinyal)")}
    p_kol = "COALESCE(olasilik_ham, olasilik)" if "olasilik_ham" in kolonlar else "olasilik"
    rows = c.execute(f"""SELECT fixture_id, anahtar, seviye, baslik, kategori, {p_kol}, sonuc, zaman
                        FROM sinyal WHERE sonuc IN ('kazandi','kaybetti') ORDER BY zaman""").fetchall()
    gorulen, out = set(), []
    for r in rows:
        k = (r[0], r[1], r[2], re.sub(r"\s*@\s*[\d.]+", "", r[3]))
        if k in gorulen:
            continue
        gorulen.add(k)
        out.append(r)
    return out


def _uydur(noktalar: list[tuple[float, int]]) -> tuple[float, float, int]:
    """Ağırlıklı en küçük kareler; köşegen önseliyle."""
    xs, ys, ws = [], [], []
    for p, y in noktalar:
        xs.append(p); ys.append(float(y)); ws.append(1.0)
    for i in range(11):                         # önsel: 0.05..0.95 köşegen noktaları
        p = 0.05 + 0.09 * i
        xs.append(p); ys.append(p); ws.append(ONSEL_AGIRLIK / 11)
    W = sum(ws)
    mx = sum(w * x for w, x in zip(ws, xs)) / W
    my = sum(w * y for w, y in zip(ws, ys)) / W
    sxx = sum(w * (x - mx) ** 2 for w, x in zip(ws, xs))
    sxy = sum(w * (x - mx) * (y - my) for w, x, y in zip(ws, xs, ys))
    b = sxy / sxx if sxx else 1.0
    b = max(0.5, min(b, 1.2))
    a = my - b * mx
    return round(a, 4), round(b, 4), len(noktalar)


def yeniden_hesapla() -> dict:
    if not DB.exists():
        return {}
    c = sqlite3.connect(DB, timeout=10)
    try:
        rows = tekil_satirlar(c)
    finally:
        c.close()
    katsayi = {}
    for k in KATEGORILER:
        nok = [(r[5], r[6] == "kazandi") for r in rows if r[4] == k]
        a, b, n = _uydur(nok)
        katsayi[k] = {"a": a, "b": b, "n": n,
                      "ornek": {str(p): round(min(max(a + b * p, 0.01), 0.99), 3) for p in (0.5, 0.7, 0.85)}}
    veri = {"zaman": time.time(), "katsayi": katsayi}
    KLASOR.mkdir(exist_ok=True)
    DOSYA.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
    return veri


def _guncel() -> dict:
    global _durum
    if time.time() - _durum["zaman"] < YENILEME_SN:
        return _durum
    with _kilit:
        if time.time() - _durum["zaman"] < YENILEME_SN:
            return _durum
        try:
            _durum = yeniden_hesapla() or {"zaman": time.time(), "katsayi": {}}
        except Exception:
            _durum = {"zaman": time.time(), "katsayi": {}}
    return _durum


def duzelt(p: float, kategori: str) -> float:
    k = _guncel()["katsayi"].get(kategori)
    if not k:
        return p
    q = k["a"] + k["b"] * p
    return round(min(max(q, 0.01), 0.99), 3)


def ozet() -> dict:
    return _guncel()
