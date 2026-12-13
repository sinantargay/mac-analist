"""Yayın öncesi kontrol: her güncellemeden önce çalıştırılır, hepsi geçmeden yükleme yapılmaz.

Kullanım:  python kontrol.py        (çıkış kodu 0 = yayına hazır)
Adımlar:
  1. Tüm .py dosyaları derleniyor mu (sözdizimi)
  2. Birim testleri (test_*.py)
  3. Duman testi: internetsiz sahte maçla tam analiz (test_offline) ve beklenen alanlar
  4. Arayüz dosyaları: sürüm numaraları eşleşiyor mu, <script> blokları dengeli mi
"""
from __future__ import annotations

import io
import json
import py_compile
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

KOK = Path(__file__).parent
HATALAR: list[str] = []


def adim(ad: str):
    print(f"\n▶ {ad}")


def hata(m: str):
    HATALAR.append(m)
    print(f"  ✗ {m}")


def tamam(m: str):
    print(f"  ✓ {m}")


def derleme():
    adim("Sözdizimi")
    for p in sorted(KOK.glob("*.py")):
        try:
            py_compile.compile(str(p), doraise=True)
        except py_compile.PyCompileError as e:
            hata(f"{p.name}: {e.msg.strip()[:200]}")
    if not HATALAR:
        tamam(f"{len(list(KOK.glob('*.py')))} dosya derlendi")


def birim_testleri():
    adim("Birim testleri")
    sys.path.insert(0, str(KOK))
    yukleyici = unittest.TestLoader()
    paket = unittest.TestSuite()
    for p in sorted(KOK.glob("test_*.py")):
        if p.stem == "test_offline":
            continue
        try:
            paket.addTests(yukleyici.loadTestsFromName(p.stem))
        except Exception as e:
            hata(f"{p.name} yüklenemedi: {e}")
    akis = io.StringIO()
    sonuc = unittest.TextTestRunner(stream=akis, verbosity=0).run(paket)
    if sonuc.wasSuccessful():
        tamam(f"{sonuc.testsRun} test geçti")
    else:
        for t, iz in sonuc.failures + sonuc.errors:
            hata(f"{t.id()}: {iz.strip().splitlines()[-1][:200]}")


def duman_testi():
    adim("Duman testi (sahte maç, tam analiz)")
    try:
        import analyzer
        from test_offline import SahteAPI
        s = SahteAPI()
        s.takim_oyunculari = lambda *a, **k: []
        with redirect_stdout(io.StringIO()):
            a = analyzer.mac_analizi(s, 999)
        gerekli = ["olasiliklar", "sinyaller", "oran_tablosu", "ilk_yari", "yarilar", "korner", "zamanlama"]
        eksik = [k for k in gerekli if k not in a]
        if eksik:
            hata(f"analiz çıktısında eksik alan: {eksik}")
        hatali = [k for k in a if k.endswith("_hatasi")]
        if hatali:
            hata(f"analizde iç hata: {', '.join(f'{k}={a[k]}' for k in hatali)}")
        json.dumps(a, ensure_ascii=False)
        x = a["olasiliklar"]["1X2"]
        if abs(sum(x.values()) - 1) > 0.01:
            hata("1X2 olasılıkları toplamı 1 değil")
        if not eksik and not hatali:
            tamam(f"canlı analiz tamam: {len(a['sinyaller'])} sinyal, {len(a['oran_tablosu'])} oran grubu")
        # maç önü: yarı pazarları oranlarla birlikte tabloda olmalı
        class Once(SahteAPI):
            def mac(self, fid):
                f = super().mac(fid)
                f["fixture"]["status"] = {"short": "NS", "elapsed": None}
                f["goals"] = {"home": None, "away": None}
                f["events"], f["statistics"] = [], []
                return f
            def oranlar(self, fid):
                d = lambda ad, vs: {"name": ad, "values": [{"value": v, "odd": o} for v, o in vs]}
                return [{"bookmakers": [{"name": "Test", "bets": [
                    d("Match Winner", [("Home", "2.10"), ("Draw", "3.30"), ("Away", "3.60")]),
                    d("First Half Winner", [("Home", "2.80"), ("Draw", "2.05"), ("Away", "4.20")]),
                    d("Goals Over/Under First Half", [("Over 0.5", "1.40"), ("Under 0.5", "2.90")]),
                    d("Second Half Winner", [("Home", "2.50"), ("Draw", "2.50"), ("Away", "3.60")]),
                    d("Goals Over/Under - Second Half", [("Over 1.5", "2.20"), ("Under 1.5", "1.65")]),
                    d("HT/FT Double", [(f"{a}/{b}", "6.0") for a in ("Home", "Draw", "Away") for b in ("Home", "Draw", "Away")]),
                ]}]}]
        o = Once(); o.takim_oyunculari = lambda *a, **k: []
        with redirect_stdout(io.StringIO()):
            b = analyzer.mac_analizi(o, 998)
        pz = {g["pazar"] for g in b.get("oran_tablosu") or []}
        gerekli_pz = {"İY 1X2", "İY Alt/Üst", "2Y 1X2", "2Y Alt/Üst", "İY/MS", "Golcü Yarı"}
        if not gerekli_pz <= pz:
            hata(f"maç önü oran tablosunda eksik yarı pazarı: {gerekli_pz - pz}")
        else:
            g = next(g for g in b["oran_tablosu"] if g["pazar"] == "İY 1X2")
            if not all(x.get("piyasa") for x in g["secenekler"]):
                hata("İY 1X2 piyasa oranı tabloya işlenmemiş")
            elif abs(sum(x["olasilik"] for x in g["secenekler"]) - 1) > 0.01:
                hata("İY 1X2 olasılık toplamı 1 değil")
            else:
                tamam(f"maç önü analiz tamam: {len(b['oran_tablosu'])} oran grubu, yarı pazarları oranlı")
        # maç öncesi yorum: her bölüm ve karar üretilmeli, JSON'a çevrilebilmeli
        import onyorum, yayin, tempfile
        yayin.DOSYA = tempfile.mktemp(suffix=".json")      # duman testi gerçek deftere yazmasın
        with redirect_stdout(io.StringIO()):
            y = onyorum.uret(o, b, fx=o.mac(998), zorla=True)
        json.dumps(y, ensure_ascii=False)
        basliklar = {x["baslik"] for x in y["bolumler"]}
        if not {"Piyasa ne diyor", "Eksikler ve kadro"} <= basliklar or y["karar"]["tur"] not in ("oyna", "izle", "pas"):
            hata(f"maç öncesi yorum eksik: {basliklar} / {y['karar'].get('tur')}")
        else:
            tamam(f"maç öncesi yorum tamam: {len(y['bolumler'])} bölüm, karar={y['karar']['tur']}")
            print("    " + "\n    ".join(onyorum.metin(y)[:40]))
    except Exception as e:
        hata(f"duman testi çöktü: {type(e).__name__}: {e}")


def arayuz():
    adim("Arayüz")
    py = (KOK / "arayuz.py").read_text(encoding="utf-8")
    html = (KOK / "arayuz.html").read_text(encoding="utf-8")
    s1 = re.search(r'SURUM = "([^"]+)"', py)
    s2 = re.search(r'ARAYUZ_SURUM = "([^"]+)"', html)
    if not s1 or not s2 or s1.group(1) != s2.group(1):
        hata(f"sürüm uyuşmuyor: arayuz.py={s1 and s1.group(1)} arayuz.html={s2 and s2.group(1)}")
    else:
        tamam(f"sürüm {s1.group(1)}")
    for ad in ("arayuz.html", "toto.html", "gunluk.html", "rapor.html"):
        p = KOK / ad
        if not p.exists():
            continue
        t = p.read_text(encoding="utf-8")
        if t.count("<script") != t.count("</script>"):
            hata(f"{ad}: <script> etiketleri dengesiz")
        js = "".join(re.findall(r"<script>(.*?)</script>", t, re.S))
        # kaba denge kontrolü (yorum/metin içindeki parantezler nadiren dengeyi bozar)
        for a, b in (("{", "}"), ("(", ")"), ("[", "]")):
            if abs(js.count(a) - js.count(b)) > 2:
                hata(f"{ad}: '{a}{b}' dengesiz ({js.count(a)}/{js.count(b)})")
    if not [h for h in HATALAR if "arayuz" in h or ".html" in h]:
        tamam("HTML dosyaları dengeli")


SAHTE_FID = (998, 999)                 # test_offline'ın sahte maçları


def _sahte_kayit_sayisi() -> dict:
    """Gerçek karne ve defterde test maçlarına ait kayıt var mı (sunucu açıkken dosyalar zaten değişir;
    önemli olan testlerin oraya sızmamasıdır)."""
    import sqlite3
    v, out = KOK / "veri", {}
    db = v / "sinyal_karnesi.db"
    if db.exists():
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
            out["sinyal karnesi"] = c.execute("SELECT COUNT(*) FROM sinyal WHERE fixture_id IN (998, 999) "
                                              "AND mac = 'Ev FK - Deplasman SK'").fetchone()[0]
            c.close()
        except Exception:
            pass
    d = v / "yayinlanan.json"
    if d.exists():
        try:
            out["tahmin defteri"] = sum(1 for k in json.loads(d.read_text(encoding="utf-8")).get("kayitlar", [])
                                        if k.get("fid") in SAHTE_FID)
        except Exception:
            pass
    return out


def veri_dokunulmadi(once: dict):
    adim("Gerçek veri korunuyor mu")
    sonra = _sahte_kayit_sayisi()
    artan = [f"{k} (+{sonra[k] - once.get(k, 0)})" for k in sonra if sonra[k] > once.get(k, 0)]
    if artan:
        hata(f"testler gerçek veriye sahte maç yazdı: {', '.join(artan)}")
    else:
        tamam("testler gerçek karne ve deftere yazmadı")


if __name__ == "__main__":
    sys.path.insert(0, str(KOK))
    iz = _sahte_kayit_sayisi()
    derleme()
    import test_ortami
    test_ortami.kur()                  # testler geçici klasörde çalışır, gerçek karne/deftere yazmaz
    birim_testleri()
    duman_testi()
    arayuz()
    veri_dokunulmadi(iz)
    print("\n" + ("✅ YAYINA HAZIR" if not HATALAR else f"❌ {len(HATALAR)} SORUN: yayın yapılmaz"))
    sys.exit(0 if not HATALAR else 1)
