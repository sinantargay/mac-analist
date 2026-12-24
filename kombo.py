"""🧪 KG Var + 2.5 Üst kombo kuponu (DENEME modu) — ajan + denetçi

Kullanıcı isteği (20.12.2026): 3 maçlık, toplam oranı en az 3.00 olan, "Maç sonu karşılıklı gol + 2.5 üst" kombo
kuponu; az bilinen ligler dahil; takımların güç ve performansına bakılarak; sunulmadan önce denetçiden geçsin.

DÜRÜSTLÜK İLKESİ (değiştirilemez):
  - Oran, olasılığın fiyatıdır. 3.00 oranlı bir kuponun gerçekte %85 tutması mümkün değildir (adil olasılık ~%33).
    Bu modül kuponun GERÇEK tutma olasılığını hesaplar ve her zaman gösterir; "garanti" demez.
  - Kupon yalnız her ayağın oranı olasılığından yüksekse (değer) kurulur; yoksa "bugün uygun kupon yok" der.

YÖNTEM
  1. Ajan (tara): başlamamış maçları analiz eder (analyzer.mac_analizi → skor matrisi). Kombo olasılığı skor
     matrisinden doğrudan hesaplanır: P(ev ≥1, dep ≥1, toplam ≥3). Bahisçinin kombo oranı ham oranlardan okunur;
     piyasa olasılığı marjı çıkarılarak bulunur, maç önü harmanı günlük taramayla aynıdır (gunluk.PIYASA_AGIRLIK).
  2. Güç profili: her takımın son 10 maçı (puan/maç, gol farkı, attığı/yediği, KG ve 2.5 Üst sıklığı).
     Not: kadro piyasa değeri ("yatırım gücü") veri kaynağımızda (API-Football) YOK; güç endeksi sonuçlardan çıkar.
  3. Denetçi (denetle): kupondaki her sayıyı yeniden hesaplar, form ve kontrol listesiyle çelişen ayağı eler,
     yerine sıradaki adayı koyar. Yapılan her düzeltme kuponla birlikte gösterilir.
  4. Ayrı defter (veri/kombo_defter.json) + karne. Kanıt eşiği geçilmeden üyelere öneri olarak açılmaz.

Model olasılıkları, mevcut sinyal eşikleri ve diğer defterler DEĞİŞMEZ.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

KLASOR = Path(__file__).parent / "veri"
KILIT = threading.Lock()
_DURUM = {"calisiyor": False, "son": None}


def _sayi(ad: str, varsayilan: float) -> float:
    try:
        return float(os.getenv(ad, varsayilan))
    except ValueError:
        return varsayilan


AYAK_SAYISI = 3
MIN_TOPLAM_ORAN = _sayi("KOMBO_MIN_TOPLAM_ORAN", 3.0)
MIN_AYAK_P = _sayi("KOMBO_MIN_AYAK_P", 0.40)          # tek ayağın harman olasılığı
MIN_DEGER = _sayi("KOMBO_MIN_DEGER", 0.03)            # harman olasılıkla beklenen değer (p·oran − 1)
MIN_ORAN, MAX_ORAN = 1.50, 4.00                       # kombo ayağı için makul oran aralığı
MIN_MAC = 10                                          # iki takımın da en az 10 maç verisi
MAX_KASA = 0.02                                       # çeyrek Kelly, en fazla kasanın %2'si
KANIT_N = 100                                         # sonuçlanmış kupon (≈300 ayak)
FORM_ESIK = 0.25                                      # iki takımda da son maçlarda kombo sıklığı bunun altındaysa çelişki
BAHIS_ADI = "MS KG Var + 2.5 Üst"


def acik_mi() -> bool:
    """Otomatik günlük tarama: sunucuda açık; bilgisayarda KOMBO=1 ile açılır (API kotası). Elle tarama her zaman çalışır."""
    v = os.getenv("KOMBO")
    if v is not None:
        return v == "1"
    return os.getenv("COK_KULLANICI") == "1"


# ───────────────────────── olasılık ─────────────────────────
def kombo_olasiligi(m: dict) -> float:
    """Skor matrisinden P(KG Var ve toplam ≥ 3)."""
    return sum(p for (h, a), p in m.items() if h > 0 and a > 0 and h + a >= 3)


def kg_olasiligi(m: dict) -> float:
    return sum(p for (h, a), p in m.items() if h > 0 and a > 0)


def ust25_olasiligi(m: dict) -> float:
    return sum(p for (h, a), p in m.items() if h + a >= 3)


def tuttu_mu(h: int, a: int) -> bool:
    return h > 0 and a > 0 and h + a >= 3


# ───────────────────────── bahisçi oranları ─────────────────────────
def _parca(deger: str, handikap) -> tuple[str, str, float] | None:
    """'o/yes 2.5', 'Over 2.5 & Yes', 'Yes/Over 2.5' → ('Üst'|'Alt', 'Var'|'Yok', 2.5)"""
    t = re.findall(r"[a-zçğıöşü]+|\d+(?:\.\d+)?", deger.lower())
    au = next(({"over": "Üst", "o": "Üst", "under": "Alt", "u": "Alt"}[x] for x in t
               if x in ("over", "o", "under", "u")), None)
    kg = next(({"yes": "Var", "no": "Yok"}[x] for x in t if x in ("yes", "no")), None)
    sayi = next((float(x) for x in t if re.fullmatch(r"\d+(?:\.\d+)?", x)), None)
    if sayi is None and handikap is not None:
        try:
            sayi = float(handikap)
        except (TypeError, ValueError):
            sayi = None
    if not (au and kg and sayi is not None):
        return None
    return au, kg, sayi


def kombo_bahis_mi(ad: str) -> bool:
    a = (ad or "").lower()
    if any(x in a for x in ("half", "1st", "2nd", "first", "second", "corner", "card", "home", "away", "result",
                            "winner", "double", "handicap", "exact", "correct")):
        return False
    return ("both teams" in a or "btts" in a) and any(x in a for x in ("total", "over/under", "goals"))


def kombo_oranlari(ham: list | None) -> dict:
    """Ham (maç önü) oran cevabından 2.5 çizgisindeki kombo oranları: {('Üst','Var'): (oran, kaynak), ...} en iyisi."""
    out: dict = {}
    if not ham:
        return out
    for b in (ham[0] or {}).get("bookmakers", []) or []:
        for bet in b.get("bets", []) or []:
            if not kombo_bahis_mi(bet.get("name")):
                continue
            for v in bet.get("values", []) or []:
                try:
                    oran = float(v.get("odd"))
                except (TypeError, ValueError):
                    continue
                p = _parca(str(v.get("value", "")), v.get("handicap"))
                if not p or p[2] != 2.5 or oran <= 1:
                    continue
                k = (p[0], p[1])
                if k not in out or oran > out[k][0]:
                    out[k] = (oran, b.get("name", "?"))
    return out


def piyasa_olasiligi(oranlar: dict) -> float | None:
    """Dört seçeneğin hepsi varsa marjı çıkarılmış olasılık; yoksa tek oran ~%6 marjla."""
    hedef = oranlar.get(("Üst", "Var"))
    if not hedef:
        return None
    dort = [oranlar.get(k) for k in (("Üst", "Var"), ("Üst", "Yok"), ("Alt", "Var"), ("Alt", "Yok"))]
    if all(dort):
        top = sum(1 / o[0] for o in dort)
        return (1 / hedef[0]) / top
    return min(0.97, 1 / (hedef[0] * 1.06))


# ───────────────────────── güç profili ─────────────────────────
def guc_profili(maclar: list[dict]) -> dict:
    """maclar: [{'at': int, 'ye': int}], en yeniden eskiye. Kadro değeri verisi yok; güç sonuçlardan çıkar."""
    ms = [m for m in maclar if m.get("at") is not None and m.get("ye") is not None]
    n = len(ms)
    if not n:
        return {"n": 0}
    puan = sum(3 if m["at"] > m["ye"] else 1 if m["at"] == m["ye"] else 0 for m in ms)
    at, ye = sum(m["at"] for m in ms), sum(m["ye"] for m in ms)
    kombo = sum(1 for m in ms if tuttu_mu(m["at"], m["ye"]))
    return {"n": n, "puan_mac": round(puan / n, 2), "gol_at": round(at / n, 2), "gol_ye": round(ye / n, 2),
            "gol_farki": round((at - ye) / n, 2), "kg": round(sum(1 for m in ms if m["at"] and m["ye"]) / n, 2),
            "ust25": round(sum(1 for m in ms if m["at"] + m["ye"] >= 3) / n, 2), "kombo": round(kombo / n, 2),
            "guc": round(puan / n + 0.5 * (at - ye) / n, 2),
            "seri": "".join("G" if m["at"] > m["ye"] else "B" if m["at"] == m["ye"] else "M" for m in ms[:6])}


def _son_maclar(api, tid: int, n: int = 10) -> list[dict]:
    try:
        son = api.get("fixtures", ttl=6 * 3600, team=tid, last=n, timezone="Europe/Istanbul") or []
    except Exception:
        return []
    out = []
    for f in sorted(son, key=lambda x: x["fixture"].get("timestamp") or 0, reverse=True):
        if f["fixture"]["status"]["short"] not in ("FT", "AET", "PEN"):
            continue
        ft = (f.get("score") or {}).get("fulltime") or f["goals"]
        if ft.get("home") is None:
            continue
        ev = f["teams"]["home"]["id"] == tid
        out.append({"at": ft["home"] if ev else ft["away"], "ye": ft["away"] if ev else ft["home"]})
    return out


# ───────────────────────── aday (tek maç) ─────────────────────────
def aday(a: dict, fx: dict, m: dict, oranlar: dict, guc_ev: dict | None = None, guc_dep: dict | None = None,
         piyasa_agirlik: float = 0.8) -> dict | None:
    """Bir maçtan kombo ayağı adayı üretir (eşik dışıysa None)."""
    if not m or not oranlar.get(("Üst", "Var")):
        return None
    oran, kaynak = oranlar[("Üst", "Var")]
    p_model = kombo_olasiligi(m)
    p_piy = piyasa_olasiligi(oranlar)
    p = piyasa_agirlik * p_piy + (1 - piyasa_agirlik) * p_model if p_piy is not None else p_model
    try:
        import gunluk as GN
        az_bilinen = fx["league"]["id"] not in GN.ONEMLI
    except Exception:
        az_bilinen = None
    ornek = a.get("takim_ornek") or {}
    return {"fid": fx["fixture"]["id"], "mac": a.get("mac") or f'{fx["teams"]["home"]["name"]} - {fx["teams"]["away"]["name"]}',
            "ev": fx["teams"]["home"]["name"], "dep": fx["teams"]["away"]["name"],
            "lig": a.get("lig") or fx["league"].get("name"), "lig_id": fx["league"]["id"], "az_bilinen": az_bilinen,
            "saat": fx["fixture"].get("date"), "baslangic": fx["fixture"].get("timestamp"),
            "bahis": BAHIS_ADI, "oran": round(oran, 2), "kaynak": kaynak,
            "p_model": round(p_model, 3), "p_piyasa": None if p_piy is None else round(p_piy, 3), "olasilik": round(p, 3),
            "p_kg": round(kg_olasiligi(m), 3), "p_ust25": round(ust25_olasiligi(m), 3),
            "beklenen_gol": a.get("mac_oncesi_beklenen_gol"), "deger": round(p * oran - 1, 3),
            "ornek": {"ev": ornek.get("ev") or 0, "dep": ornek.get("dep") or 0},
            "veri_zayif": bool(a.get("veri_zayif")) or "zayıf" in (a.get("veri_kalitesi") or ""),
            "guc": {"ev": guc_ev or {"n": 0}, "dep": guc_dep or {"n": 0}}}


def esikten_gecer(c: dict) -> str | None:
    """None = geçer; aksi halde neden."""
    if c["veri_zayif"]:
        return "veri zayıf"
    if min(c["ornek"]["ev"], c["ornek"]["dep"]) < MIN_MAC:
        return f"takım verisi az (en az {MIN_MAC} maç)"
    if not (MIN_ORAN <= c["oran"] <= MAX_ORAN):
        return f"oran {c['oran']} aralık dışı ({MIN_ORAN}–{MAX_ORAN})"
    if c["olasilik"] < MIN_AYAK_P:
        return f"olasılık %{c['olasilik']*100:.0f} < %{MIN_AYAK_P*100:.0f}"
    if c["deger"] < MIN_DEGER:
        return f"değer yok (beklenen getiri %{c['deger']*100:+.0f})"
    return None


# ───────────────────────── kupon ─────────────────────────
def kupon_kur(adaylar: list[dict], haric: set | None = None) -> dict | None:
    """Eşikten geçen adaylardan farklı maçlardan 3 ayak: olasılığa göre en güçlüler, toplam oran ≥ MIN_TOPLAM_ORAN."""
    haric = haric or set()
    uygun = [c for c in adaylar if c["fid"] not in haric and esikten_gecer(c) is None]
    uygun.sort(key=lambda c: (-c["olasilik"], -c["deger"]))
    secilen, goruldu = [], set()
    for c in uygun:
        if c["fid"] in goruldu:
            continue
        secilen.append(c)
        goruldu.add(c["fid"])
        if len(secilen) == AYAK_SAYISI:
            break
    if len(secilen) < AYAK_SAYISI:
        return None
    return ozetle(secilen)


def ozetle(ayaklar: list[dict]) -> dict:
    toplam = math.prod(c["oran"] for c in ayaklar)
    p = math.prod(c["olasilik"] for c in ayaklar)
    ev = p * toplam - 1
    kelly = max(0.0, ev / (toplam - 1)) / 4 if toplam > 1 else 0.0
    return {"ayaklar": ayaklar, "toplam_oran": round(toplam, 2), "olasilik": round(p, 4),
            "beklenen_getiri": round(ev, 3), "kasa_yuzde": round(min(kelly, MAX_KASA) * 100, 2),
            "adil_oran": round(1 / p, 2) if p > 0 else None,
            "yaklasik": f"yaklaşık {round(1 / p)} kuponda 1" if p > 0 else None}


# ───────────────────────── denetçi ─────────────────────────
def ayak_denetle(c: dict, kontrol: dict | None = None, simdi: float | None = None) -> list[str]:
    """Bir ayağın tutarsızlıklarını döner (boş = temiz)."""
    simdi = simdi or time.time()
    s = []
    e = 1e-6
    if c["p_model"] > min(c["p_kg"], c["p_ust25"]) + e:
        s.append(f"model kombo %{c['p_model']*100:.0f}, KG (%{c['p_kg']*100:.0f}) ve 2.5 Üst (%{c['p_ust25']*100:.0f}) "
                 "olasılıklarından büyük olamaz")
    if c["p_model"] < c["p_kg"] + c["p_ust25"] - 1 - e:
        s.append("model kombo olasılığı alt sınırın altında (KG + Üst − 1)")
    if abs(c["olasilik"] * c["oran"] - 1 - c["deger"]) > 0.006:
        s.append(f"beklenen getiri {c['deger']} ama {c['olasilik']}×{c['oran']}−1 = {c['olasilik']*c['oran']-1:.3f}")
    neden = esikten_gecer(c)
    if neden:
        s.append(f"eşik: {neden}")
    if (c.get("baslangic") or 0) and c["baslangic"] < simdi + 30 * 60:
        s.append("maça 30 dakikadan az kaldı ya da başladı")
    bg = c.get("beklenen_gol") or {}
    if bg and (bg.get("ev") or 0) + (bg.get("dep") or 0) < 2.3:
        s.append(f"beklenen toplam gol {((bg.get('ev') or 0) + (bg.get('dep') or 0)):.2f}: gollü kombo için düşük")
    if bg and min(bg.get("ev") or 0, bg.get("dep") or 0) < 0.8:
        s.append("bir takımın beklenen golü 0.8'in altında: karşılıklı gol zayıf")
    ge, gd = c["guc"]["ev"], c["guc"]["dep"]
    if ge.get("n", 0) >= 6 and gd.get("n", 0) >= 6 and ge["kombo"] < FORM_ESIK and gd["kombo"] < FORM_ESIK:
        s.append(f"form çelişiyor: son maçlarda kombo sıklığı {c['ev']} %{ge['kombo']*100:.0f}, "
                 f"{c['dep']} %{gd['kombo']*100:.0f}")
    if kontrol:
        try:
            import on_kontrol as OK
            gecer, neden = OK.kapi({"baslik": "KG Var + 2.5 Üst", "pazar": "Alt/Üst",
                                    "kural": {"pazar": "Alt/Üst", "secim": "Üst"}}, kontrol)
            if not gecer:
                s.append(f"kontrol listesi: {neden}")
        except Exception:
            pass
    return s


def kupon_denetle(k: dict) -> list[str]:
    """Kupon düzeyindeki tutarsızlıklar."""
    s = []
    ay = k.get("ayaklar") or []
    if len(ay) != AYAK_SAYISI:
        s.append(f"{len(ay)} ayak var, {AYAK_SAYISI} olmalı")
    if len({c["fid"] for c in ay}) != len(ay):
        s.append("aynı maç iki kez kullanılmış")
    carpim = math.prod(c["oran"] for c in ay) if ay else 0
    if abs(carpim - k["toplam_oran"]) > 0.02:
        s.append(f"toplam oran {k['toplam_oran']} ama ayakların çarpımı {carpim:.2f}")
    pc = math.prod(c["olasilik"] for c in ay) if ay else 0
    if abs(pc - k["olasilik"]) > 0.002:
        s.append(f"kupon olasılığı {k['olasilik']} ama çarpım {pc:.4f}")
    if k["toplam_oran"] < MIN_TOPLAM_ORAN - 1e-9:
        s.append(f"toplam oran {k['toplam_oran']} < {MIN_TOPLAM_ORAN}")
    if k["olasilik"] > 1 / k["toplam_oran"] * 1.6:
        s.append("kupon olasılığı oranın ima ettiğinden çok yüksek: piyasa nadiren bu kadar yanılır, veri hatası olabilir")
    if k["beklenen_getiri"] < 0:
        s.append("beklenen getiri negatif: oynanmaz")
    if k["kasa_yuzde"] > MAX_KASA * 100 + 1e-9:
        s.append(f"kasa önerisi %{k['kasa_yuzde']} > %{MAX_KASA*100:.0f}")
    return s


def denetle_ve_duzelt(adaylar: list[dict], kontroller: dict | None = None, deneme: int = 12,
                      simdi: float | None = None) -> dict:
    """Denetçi: kuponu kur, her ayağı denetle; sorunluyu ele, yerine sıradakini koy. Tutarsız kupon sunulmaz."""
    kontroller = kontroller or {}
    haric: set = set()
    duzeltmeler: list[str] = []
    for _ in range(deneme):
        k = kupon_kur(adaylar, haric)
        if k is None:
            break
        sorunlu = False
        for c in k["ayaklar"]:
            sorun = ayak_denetle(c, kontroller.get(c["fid"]), simdi)
            if sorun:
                duzeltmeler.append(f"{c['mac']} çıkarıldı: " + "; ".join(sorun))
                haric.add(c["fid"])
                sorunlu = True
        if sorunlu:
            continue
        ks = kupon_denetle(k)
        if ks:
            duzeltmeler.append("kupon reddedildi: " + "; ".join(ks))
            # en zayıf ayağı çıkar, yeniden dene
            haric.add(min(k["ayaklar"], key=lambda c: c["deger"])["fid"])
            continue
        eksik = [c["mac"] for c in k["ayaklar"] if set((kontroller.get(c["fid"]) or {}).get("eksik_maddeler") or [])
                 & {2, 4}]
        k["karar"] = ("izle: kontrol listesinde eksik madde var (" + ", ".join(eksik) + "); ilk 11'ler açıklanınca yeniden bakılmalı"
                      if eksik else "deneme önerisi: denetimden geçti")
        k["denetim"] = {"temiz": True, "duzeltmeler": duzeltmeler}
        return k
    return {"ayaklar": [], "karar": "Bugün denetimden geçen, değeri olan 3 maçlık kombo kupon yok. Değersiz kupon önerilmez.",
            "denetim": {"temiz": False, "duzeltmeler": duzeltmeler}}


# ───────────────────────── defter ─────────────────────────
def _defter_yolu() -> Path:
    return KLASOR / "kombo_defter.json"


def defter() -> list[dict]:
    try:
        return json.loads(_defter_yolu().read_text(encoding="utf-8"))
    except Exception:
        return []


def _yaz(kayitlar: list[dict]) -> None:
    KLASOR.mkdir(parents=True, exist_ok=True)
    gecici = _defter_yolu().with_suffix(".tmp")
    gecici.write_text(json.dumps(kayitlar, ensure_ascii=False, indent=0), encoding="utf-8")
    gecici.replace(_defter_yolu())


def kaydet(tarih: str, k: dict) -> bool:
    """Günde bir kupon deftere yazılır (aynı gün ikinci kez yazılmaz). Kayıtlar silinmez."""
    if not k.get("ayaklar"):
        return False
    with KILIT:
        tum = defter()
        if any(x["tarih"] == tarih for x in tum):
            return False
        tum.append({"tarih": tarih, "zaman": time.time(), "toplam_oran": k["toplam_oran"], "olasilik": k["olasilik"],
                    "beklenen_getiri": k["beklenen_getiri"], "kasa_yuzde": k["kasa_yuzde"], "karar": k.get("karar"),
                    "ayaklar": [{"fid": c["fid"], "mac": c["mac"], "lig": c["lig"], "saat": c["saat"], "oran": c["oran"],
                                 "olasilik": c["olasilik"], "p_model": c["p_model"], "sonuc": None, "skor": None}
                                for c in k["ayaklar"]],
                    "sonuc": None})
        _yaz(tum)
    return True


def coz(api) -> int:
    """Bitmiş maçların sonucunu yazar (yalnız sonuç alanları)."""
    bekleyen = {a["fid"] for x in defter() if x["sonuc"] is None for a in x["ayaklar"] if a["sonuc"] is None}
    if not bekleyen:
        return 0
    try:
        detay = api.maclar_detay(list(bekleyen)[:60])
    except Exception:
        return 0
    return sonuclari_isle(detay)


def sonuclari_isle(detay: dict) -> int:
    import kayit
    n = 0
    with KILIT:
        tum = defter()
        for x in tum:
            if x["sonuc"] is not None:
                continue
            for a in x["ayaklar"]:
                fx = detay.get(a["fid"]) or detay.get(str(a["fid"]))
                if a["sonuc"] is not None or not fx:
                    continue
                st = fx["fixture"]["status"]["short"]
                if st in ("PST", "CANC", "ABD", "AWD", "WO") or kayit.ertelendi_mi(fx, a.get("saat")):
                    a["sonuc"] = "iptal"
                    n += 1
                elif st in ("FT", "AET", "PEN"):
                    ft = (fx.get("score") or {}).get("fulltime") or fx["goals"]
                    h, g = int(ft["home"]), int(ft["away"])
                    a["skor"], a["sonuc"] = f"{h}-{g}", ("kazandi" if tuttu_mu(h, g) else "kaybetti")
                    n += 1
            if all(a["sonuc"] is not None for a in x["ayaklar"]):
                if any(a["sonuc"] == "kaybetti" for a in x["ayaklar"]):
                    x["sonuc"] = "kaybetti"
                else:
                    oran = math.prod(a["oran"] for a in x["ayaklar"] if a["sonuc"] == "kazandi")
                    x["sonuc"], x["gercek_oran"] = "kazandi", round(oran, 2)
        if n:
            _yaz(tum)
    return n


def karne(kayitlar: list[dict] | None = None) -> dict:
    kayitlar = defter() if kayitlar is None else kayitlar
    biten = [x for x in kayitlar if x["sonuc"] in ("kazandi", "kaybetti")]
    ayak = [a for x in kayitlar for a in x["ayaklar"] if a["sonuc"] in ("kazandi", "kaybetti")]
    n = len(biten)
    out = {"kupon_n": n, "bekleyen": sum(1 for x in kayitlar if x["sonuc"] is None), "ayak_n": len(ayak)}
    if ayak:
        out["ayak_isabet"] = round(sum(a["sonuc"] == "kazandi" for a in ayak) / len(ayak), 3)
        out["ayak_beklenen"] = round(sum(a["olasilik"] for a in ayak) / len(ayak), 3)
    if n:
        kar = [(x.get("gercek_oran") or x["toplam_oran"]) - 1 if x["sonuc"] == "kazandi" else -1.0 for x in biten]
        roi = sum(kar) / n
        sd = math.sqrt(sum((v - roi) ** 2 for v in kar) / (n - 1)) if n > 1 else 0
        out.update({"kupon_isabet": round(sum(x["sonuc"] == "kazandi" for x in biten) / n, 3),
                    "kupon_beklenen": round(sum(x["olasilik"] for x in biten) / n, 3), "roi": round(roi, 3),
                    "roi_alt": round(roi - 1.96 * sd / math.sqrt(n), 3) if n > 1 else None})
    kanit = n >= KANIT_N and (out.get("roi_alt") or -1) > 0
    out["kanitlandi"] = kanit
    out["karar"] = (f"Deneme sürüyor: {n}/{KANIT_N} sonuçlanmış kupon. Kanıtlanmadan üyelere öneri olarak gösterilmez."
                    if n < KANIT_N else ("Kanıt eşiği geçildi; üyelere açmak için yönetici onayı gerekir." if kanit
                                         else "Yeterli örnek var ama kazanç kanıtlanamadı; yöntem gözden geçirilmeli."))
    out["son"] = sorted(kayitlar, key=lambda x: -x["zaman"])[:30]
    return out


# ───────────────────────── ajan: tarama ─────────────────────────
def tara(api, tarih: str | None = None, en_fazla: int | None = None, kontrol_listesi: bool = True) -> dict:
    import analyzer
    import gunluk as GN
    tarih = tarih or date.today().isoformat()
    en_fazla = int(en_fazla or _sayi("KOMBO_MAC", 40))
    yedek = int(_sayi("API_YEDEK", 40)) * 3
    fxs = api.gunun_maclari(tarih) or []
    simdi = time.time()
    adaylar_mac = [f for f in fxs if f["fixture"]["status"]["short"] in GN.BASLAMAMIS
                   and (f["fixture"].get("timestamp") or 0) > simdi + 3600 and not analyzer.zayif_veri_mi(f)]
    # az bilinen ligler önce (kullanıcı isteği), sonra büyük ligler; aynı grupta saate göre
    adaylar_mac.sort(key=lambda f: (f["league"]["id"] in GN.ONEMLI, f["fixture"].get("timestamp") or 0))
    adaylar, elenen, taranan, hata = [], {}, 0, 0
    for f in adaylar_mac[:en_fazla]:
        kalan = str(getattr(api, "kalan_istek", "") or "")
        if kalan.isdigit() and int(kalan) < yedek:
            break
        try:
            fid = f["fixture"]["id"]
            ham = api.oranlar(fid)
            oranlar = kombo_oranlari(ham)
            taranan += 1
            if not oranlar.get(("Üst", "Var")):
                elenen["kombo oranı yok"] = elenen.get("kombo oranı yok", 0) + 1
                continue
            a = analyzer.mac_analizi(api, fid, oranlari_dahil_et=False, fx=f)
            m = (analyzer.SON_MATRIS.get(fid) or {}).get("m")
            c = aday(a, f, m, oranlar, piyasa_agirlik=GN.PIYASA_AGIRLIK)
            if not c:
                continue
            neden = esikten_gecer(c)
            if neden:
                anahtar = neden.split(" (")[0].split(" %")[0]
                elenen[anahtar] = elenen.get(anahtar, 0) + 1
                continue
            c["guc"] = {"ev": guc_profili(_son_maclar(api, f["teams"]["home"]["id"])),
                        "dep": guc_profili(_son_maclar(api, f["teams"]["away"]["id"]))}
            adaylar.append(c)
        except Exception:
            hata += 1
            traceback.print_exc()
    kontroller = {}
    if kontrol_listesi:
        import on_kontrol as OK
        fx_by = {f["fixture"]["id"]: f for f in adaylar_mac}
        for c in sorted(adaylar, key=lambda c: -c["olasilik"])[:8]:
            try:
                kontroller[c["fid"]] = OK.uret(api, fx_by[c["fid"]])
            except Exception:
                pass
    kupon = denetle_ve_duzelt(adaylar, kontroller, simdi=simdi)
    sonuc = {"tarih": tarih, "zaman": datetime.now().isoformat(timespec="seconds"), "taranan": taranan,
             "aday": len(adaylar), "elenen": elenen, "hata": hata, "kupon": kupon,
             "adaylar": sorted(adaylar, key=lambda c: -c["olasilik"])[:12],
             "not": ("Olasılıklar gerçek tahmindir; 3 maçlık kombo kupon çoğu gün tutmaz. Kadro piyasa değeri verisi "
                     "kaynağımızda yok: güç endeksi son 10 maçın puan ve gol farkından çıkar. Garanti yoktur.")}
    if kupon.get("ayaklar"):
        sonuc["deftere_yazildi"] = kaydet(tarih, kupon)
    _DURUM["son"] = sonuc
    try:
        KLASOR.mkdir(parents=True, exist_ok=True)
        (KLASOR / "kombo_son.json").write_text(json.dumps(sonuc, ensure_ascii=False, default=str), encoding="utf-8")
    except Exception:
        pass
    return sonuc


def son() -> dict | None:
    if _DURUM["son"]:
        return _DURUM["son"]
    try:
        return json.loads((KLASOR / "kombo_son.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def arkaplanda(api) -> bool:
    if _DURUM["calisiyor"]:
        return False
    _DURUM["calisiyor"] = True

    def is_():
        try:
            tara(api)
        except Exception:
            traceback.print_exc()
        finally:
            _DURUM["calisiyor"] = False
    threading.Thread(target=is_, daemon=True).start()
    return True


def calisiyor() -> bool:
    return _DURUM["calisiyor"]


def dongu(api_al, aralik_sn: int = 3 * 3600) -> None:
    """Arka plan: bekleyenleri çözer; acik_mi() ise günde bir kez (saat 10'dan sonra) tarar."""
    taranan: set[str] = set()
    time.sleep(180)
    while True:
        try:
            api = api_al()
            if api is not None:
                coz(api)
                bugun = date.today().isoformat()
                if acik_mi() and bugun not in taranan and 10 <= datetime.now().hour < 20:
                    print("🧪 Kombo kupon taraması:", {k: v for k, v in tara(api).items() if k in ("taranan", "aday")})
                    taranan.add(bugun)
        except Exception:
            traceback.print_exc()
        time.sleep(aralik_sn)
