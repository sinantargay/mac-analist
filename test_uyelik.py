"""Üyelik, erişim kapısı ve ortak önbellek testleri. Gerçek veriye dokunmaz: her test kendi geçici veritabanını kullanır."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import uyelik


class _UyeTabani(unittest.TestCase):
    def setUp(self):
        import tunel
        self._eski = (uyelik.KLASOR, uyelik.DB, uyelik.SIFRE_TUR, os.environ.get("COK_KULLANICI"),
                      os.environ.get("SOHBET_GUNLUK_SINIR"), tunel.KLASOR, os.environ.get("BONUS_ANALIZ"), uyelik.API_KALAN)
        os.environ["BONUS_ANALIZ"] = "0"           # eski testler bonussuz üye varsayar; bonus testleri ayrıca açar
        import pazarlama, yayin                     # sunucu testleri yönetim paneli açınca gerçek veri klasörüne yazmasın
        self._eski_veri = (pazarlama.KLASOR, yayin.DOSYA)
        _vt = Path(tempfile.mkdtemp(prefix="uyelik_veri_"))
        pazarlama.KLASOR = _vt
        yayin.DOSYA = str(_vt / "yayinlanan.json")
        tmp = Path(tempfile.mkdtemp(prefix="uyelik_test_"))
        uyelik.KLASOR, uyelik.DB = tmp, tmp / "uyeler.db"
        tunel.KLASOR = tmp
        uyelik.SIFRE_TUR = 1000                    # testler hızlı çalışsın (gerçekte 600.000)
        uyelik._denemeler.clear()
        os.environ["COK_KULLANICI"] = "1"

    def tearDown(self):
        import tunel
        uyelik.KLASOR, uyelik.DB, uyelik.SIFRE_TUR, cok, sinir, tunel.KLASOR, bonus, uyelik.API_KALAN = self._eski
        for ad, v in (("COK_KULLANICI", cok), ("SOHBET_GUNLUK_SINIR", sinir), ("BONUS_ANALIZ", bonus)):
            if v is None:
                os.environ.pop(ad, None)
            else:
                os.environ[ad] = v
        uyelik._denemeler.clear()
        import pazarlama, yayin
        pazarlama.KLASOR, yayin.DOSYA = self._eski_veri


class TestSifreVeHesap(_UyeTabani):
    def test_sifre_ozeti_dogrulanir_ve_duz_metin_saklanmaz(self):
        o = uyelik.sifre_ozeti("gizli-sifre-123")
        self.assertNotIn("gizli-sifre-123", o)
        self.assertTrue(uyelik.sifre_dogru("gizli-sifre-123", o))
        self.assertFalse(uyelik.sifre_dogru("yanlis-sifre", o))
        self.assertFalse(uyelik.sifre_dogru("x", "bozuk"))
        self.assertNotEqual(o, uyelik.sifre_ozeti("gizli-sifre-123"))     # her seferinde farklı tuz

    def test_kayit_kurallari(self):
        k = uyelik.kayit_ol("Ali@Ornek.com ", "uzunsifre1")
        self.assertEqual(k["eposta"], "ali@ornek.com")
        self.assertEqual(k["rol"], "uye")
        with self.assertRaises(uyelik.UyelikHatasi):
            uyelik.kayit_ol("ali@ornek.com", "baskasifre1")              # aynı e-posta
        with self.assertRaises(uyelik.UyelikHatasi):
            uyelik.kayit_ol("gecersiz", "uzunsifre1")
        with self.assertRaises(uyelik.UyelikHatasi):
            uyelik.kayit_ol("veli@ornek.com", "kisa")

    def test_giris_oturum_cikis(self):
        uyelik.kayit_ol("ayse@ornek.com", "uzunsifre1")
        b = uyelik.giris("ayse@ornek.com", "uzunsifre1")
        self.assertEqual(uyelik.oturum_kullanici(b)["eposta"], "ayse@ornek.com")
        ham = Path(uyelik.DB).read_bytes()
        self.assertNotIn(b.encode(), ham, "oturum belirteci veritabanına düz yazılmamalı")
        uyelik.cikis(b)
        self.assertIsNone(uyelik.oturum_kullanici(b))
        self.assertIsNone(uyelik.oturum_kullanici("uydurma"))
        self.assertIsNone(uyelik.oturum_kullanici(None))

    def test_yanlis_sifre_ve_deneme_siniri(self):
        uyelik.kayit_ol("can@ornek.com", "uzunsifre1")
        for _ in range(uyelik.DENEME_SINIRI):
            with self.assertRaisesRegex(uyelik.UyelikHatasi, "hatalı"):
                uyelik.giris("can@ornek.com", "yanlis-sifre", "1.2.3.4")
        with self.assertRaisesRegex(uyelik.UyelikHatasi, "Çok fazla"):
            uyelik.giris("can@ornek.com", "uzunsifre1", "1.2.3.4")         # doğru şifre de beklemeli
        with self.assertRaisesRegex(uyelik.UyelikHatasi, "hatalı"):
            uyelik.giris("yok@ornek.com", "uzunsifre1")                    # olmayan hesap: aynı mesaj


class TestAbonelik(_UyeTabani):
    def test_zincir_ve_bitis(self):
        k = uyelik.kayit_ol("deniz@ornek.com", "uzunsifre1")
        t0 = 1_800_000_000.0
        self.assertIsNone(uyelik.aktif_abonelik(k["id"], t0))
        uyelik.abonelik_ekle(k["id"], "aylik", simdi=t0)
        uyelik.abonelik_ekle(k["id"], "haftalik", simdi=t0 + 86400)       # erken yenileme gün kaybettirmez
        a = uyelik.aktif_abonelik(k["id"], t0 + 2 * 86400)
        self.assertAlmostEqual(a["bitis"], t0 + 37 * 86400)
        self.assertIsNotNone(uyelik.aktif_abonelik(k["id"], t0 + 36 * 86400))
        self.assertIsNone(uyelik.aktif_abonelik(k["id"], t0 + 37 * 86400 + 1))
        with self.assertRaises(uyelik.UyelikHatasi):
            uyelik.abonelik_ekle(k["id"], "omurboyu")

    def test_ayni_odeme_iki_kez_islenmez(self):
        k = uyelik.kayit_ol("ece@ornek.com", "uzunsifre1")
        a1 = uyelik.abonelik_ekle(k["id"], "gunluk", kaynak="odeme", odeme_ref="PAY-1")
        a2 = uyelik.abonelik_ekle(k["id"], "gunluk", kaynak="odeme", odeme_ref="PAY-1")
        self.assertEqual(a1["id"], a2["id"])

    def test_planlar_fiyatsiz_gelir(self):
        kodlar = [p["kod"] for p in uyelik.plan_listesi()]
        self.assertEqual(kodlar, ["gunluk", "haftalik", "aylik", "yillik"])


class TestDenemeVeDavet(_UyeTabani):
    def setUp(self):
        super().setUp()
        os.environ["BONUS_ANALIZ"] = "3"

    def test_bonus_mac_basina_harcanir_ve_biter(self):
        k = uyelik.kayit_ol("bonus@ornek.com", "uzunsifre1", ip="198.51.100.1")
        self.assertEqual(uyelik.erisim_durumu(k), "deneme")
        K = uyelik.deneme_karari
        for fid in (11, 12, 13):
            self.assertIsNone(K("/api/analiz", {"id": str(fid)}, k))
        self.assertIsNone(K("/api/analiz", {"id": "11"}, k), "aynı maçı tekrar açmak hak harcamamalı")
        self.assertIsNone(K("/api/onyorum", {"id": "12"}, k))
        self.assertEqual(K("/api/analiz", {"id": "14"}, k)[0], 402)
        self.assertIsNone(K("/api/canli", {}, k), "listeler deneme süresince açık")
        self.assertEqual(uyelik.deneme(k["id"])["kalan_analiz"], 0)
        # süre bitince erişim de biter
        self.assertIsNone(uyelik.erisim_durumu(k, simdi=time.time() + 4 * 86400))

    def test_ayni_yerden_ikinci_bonus_yok(self):
        uyelik.kayit_ol("bir@ornek.com", "uzunsifre1", ip="198.51.100.2")
        k2 = uyelik.kayit_ol("iki@ornek.com", "uzunsifre1", ip="198.51.100.2")
        self.assertIsNone(uyelik.deneme(k2["id"]))
        self.assertEqual(uyelik.erisim_karari("GET", "/api/canli", {}, k2)[0], 402)
        ham = Path(uyelik.DB).read_bytes()
        self.assertNotIn(b"198.51.100.2", ham, "IP adresi açık metin saklanmamalı")

    def test_api_kotasi_azalinca_deneme_durur_abone_devam(self):
        k = uyelik.kayit_ol("kota@ornek.com", "uzunsifre1", ip="198.51.100.3")
        a = uyelik.kayit_ol("abone@ornek.com", "uzunsifre1", ip="198.51.100.4")
        uyelik.abonelik_ekle(a["id"], "haftalik")
        uyelik.API_KALAN = lambda: "5"
        self.assertEqual(uyelik.deneme_karari("/api/canli", {}, k)[0], 402)
        self.assertIsNone(uyelik.deneme_karari("/api/canli", {}, a))
        uyelik.API_KALAN = lambda: "5000"
        self.assertIsNone(uyelik.deneme_karari("/api/canli", {}, k))

    def test_davet_ek_hak_ve_ilk_abonelikte_odul(self):
        davetci = uyelik.kayit_ol("davetci@ornek.com", "uzunsifre1", ip="198.51.100.5")
        kod = uyelik.davet_kodu(davetci["id"])
        self.assertEqual(len(kod), 6)
        yeni = uyelik.kayit_ol("yeni@ornek.com", "uzunsifre1", ip="198.51.100.6", davet=kod.lower())
        self.assertEqual(uyelik.deneme(yeni["id"])["toplam_analiz"], 3 + uyelik.bonus_ayar()["davet_ek_analiz"])
        self.assertIsNone(uyelik.aktif_abonelik(davetci["id"]))
        uyelik.abonelik_ekle(yeni["id"], "aylik")
        odul = uyelik.aktif_abonelik(davetci["id"])
        self.assertEqual(odul["plan"], "davet_odulu")
        self.assertEqual(odul["plan_ad"], "Davet ödülü")
        bitis = odul["bitis"]
        uyelik.abonelik_ekle(yeni["id"], "aylik")                       # ikinci abonelik: ikinci ödül yok
        self.assertEqual(uyelik.aktif_abonelik(davetci["id"])["bitis"], bitis)

    def test_fiyatlar_ve_bicim(self):
        p = {x["kod"]: x for x in uyelik.plan_listesi()}
        self.assertEqual(p["aylik"]["fiyat"], "299,99 ₺")
        self.assertEqual(p["yillik"]["fiyat"], "2.299,99 ₺")
        self.assertTrue(p["aylik"]["one_cikan"])
        # uzun plan günlük maliyette daha ucuz olmalı (müşteriyi uzun plana yönlendirir)
        g = lambda k: p[k]["fiyat_sayi"] / p[k]["gun"]
        self.assertTrue(g("gunluk") > g("haftalik") > g("aylik") > g("yillik"))
        os.environ["FIYAT_AYLIK"] = "249,90"
        try:
            self.assertEqual(uyelik.plan_fiyati("aylik"), 249.9)
        finally:
            os.environ.pop("FIYAT_AYLIK")


class TestPazarlama(_UyeTabani):
    def setUp(self):
        super().setUp()
        import pazarlama, yayin
        self.p, self.y = pazarlama, yayin
        self._eski_p = (pazarlama.KLASOR, yayin.DOSYA, pazarlama.ADRES)
        tmp = Path(tempfile.mkdtemp(prefix="pazarlama_test_"))
        pazarlama.KLASOR = tmp
        yayin.DOSYA = str(tmp / "yayinlanan.json")
        pazarlama.ADRES = lambda: "https://ornek.trycloudflare.com"
        kayit = [
            {"fid": 1, "mac": "Ev A - Dep B", "saat": "2026-12-13T21:00:00+03:00", "kaynak": "en_saglam",
             "baslik": "1.5 Üst", "p": 0.81, "oran": 1.25, "durum": "bekliyor"},
            {"fid": 2, "mac": "Ev C - Dep D", "saat": "2026-12-13T19:00:00+03:00", "kaynak": "en_saglam",
             "baslik": "Çifte Şans 1X", "p": 0.78, "oran": 1.2, "durum": "bekliyor"},
        ] + [{"fid": 100 + i, "mac": f"Takım {i} - Rakip {i}", "saat": "2026-12-12T20:00:00+03:00", "kaynak": "ist_gol",
              "baslik": "2.5 Alt", "p": 0.7, "oran": None, "durum": "kazandi" if i % 3 else "kaybetti"} for i in range(12)]
        Path(yayin.DOSYA).write_text(json.dumps({"kayitlar": kayit}), encoding="utf-8")

    def tearDown(self):
        self.p.KLASOR, self.y.DOSYA, self.p.ADRES = self._eski_p
        super().tearDown()

    def test_paylasimlar_durust_ve_kurallara_uygun(self):
        ps = self.p.paylasimlar("2026-12-13", davet="ABC234")
        turler = {(x["kanal"], x["tur"]) for x in ps}
        self.assertIn(("X", "Günün vitrini"), turler)
        self.assertIn(("Telegram", "Dünün karnesi"), turler)
        for x in ps:
            kucuk = x["metin"].lower()
            for yasak in self.p.YASAK_KELIMELER:
                self.assertNotIn(yasak, kucuk)
            self.assertIn("18+", x["metin"])
            if x["kanal"] == "X":
                self.assertLessEqual(len(x["metin"]), 280)
        karne = next(x for x in ps if x["tur"] == "Dünün karnesi" and x["kanal"] == "Telegram")["metin"]
        self.assertIn("12 tahminden 8 tuttu", karne)            # kaybedenler dahil gerçek sayı
        self.assertIn("❌", karne)
        self.assertLess(karne.index("❌"), karne.index("✅"), "tutmayanlar gizlenmemeli")
        vitrin = next(x for x in ps if x["tur"] == "Günün vitrini" and x["kanal"] == "X")["metin"]
        self.assertIn("Ev A - Dep B", vitrin)                    # en olası seçim ücretsiz gösterilir
        self.assertIn("davet=ABC234", vitrin)

    def test_reklam_kartlari_gercek_rakam_ve_ornek_etiketi(self):
        os.environ["BONUS_ANALIZ"] = "10"
        kartlar = {k["tur"]: k for k in self.p.reklam_kartlari("2026-12-13")}
        g = kartlar["gun_karnesi"]
        self.assertEqual((g["toplam"], g["kazandi"], g["kaybetti"]), (12, 8, 4))      # defterdeki gerçek sayılar
        self.assertEqual(g["isabet"], round(8 / 12, 3))
        self.assertEqual(kartlar["gunun_analizi"]["mac"], "Ev A - Dep B")              # en olası bekleyen seçim
        self.assertEqual(kartlar["gunun_analizi"]["daha"], 1)
        self.assertTrue(kartlar["deger"]["ornek"] and kartlar["kasa"]["ornek"])       # anlatım rakamları işaretli
        for tur in ("gun_karnesi", "kalibrasyon", "son_sonuclar", "gunun_analizi"):
            self.assertFalse(kartlar[tur].get("ornek"), tur)
        self.assertTrue(any(not x["tuttu"] for x in kartlar["son_sonuclar"]["liste"]), "tutmayanlar ayıklanmamalı")
        for k in kartlar.values():
            self.assertIn("18+", k["not"])
            metin = " ".join(str(v) for v in k.values() if isinstance(v, str)).lower()
            for yasak in self.p.YASAK_KELIMELER:
                self.assertNotIn(yasak, metin)

    def test_yasak_ifade_yakalanir(self):
        with self.assertRaises(ValueError):
            self.p._temizle("Bugün garanti maç!")

    def test_vitrin_secmeden_gosterir(self):
        v = self.p.vitrin(en_az=10)
        self.assertEqual(v["toplam_sonuclanan"], 12)
        self.assertEqual(v["kaynaklar"][0]["isabet"], round(8 / 12, 3))
        self.assertTrue(any(x["sonuc"] == "kaybetti" for x in v["son"]))

    def test_teklif_ve_rapor(self):
        os.environ["BONUS_ANALIZ"] = "3"
        k = uyelik.kayit_ol("teklif@ornek.com", "uzunsifre1", ip="198.51.100.9")
        t = uyelik.ben(k, korumali=True)["teklif"]
        self.assertEqual(t["tur"], "deneme")
        for fid in (1, 2):
            uyelik.deneme_harca(k["id"], fid)
        self.assertEqual(uyelik.ben(k, korumali=True)["teklif"]["tur"], "deneme_bitiyor")
        uyelik.abonelik_ekle(k["id"], "aylik")
        self.assertIsNone(uyelik.ben(k, korumali=True)["teklif"])
        r = self.p.rapor()
        self.assertEqual(r["uye"], 1)
        self.assertEqual(r["aktif_abone_toplam"], 1)
        self.assertEqual(r["aylik_gelir_tahmini"], "299,99 ₺")
        self.assertEqual(r["denemeden_aboneye"], "1/1 (%100)")
        d = self.p.uret("2026-12-13")
        self.assertTrue((self.p.KLASOR / "pazarlama" / "2026-12-13.json").exists())
        self.assertEqual(self.p.yukle("2026-12-13")["tarih"], d["tarih"])


class TestProfilVeHesap(_UyeTabani):
    def test_profil_kaydedilir_ve_dogrulanir(self):
        k = uyelik.kayit_ol("profil@ornek.com", "uzunsifre1", yas_onay=True, pazarlama_izni=False)
        p = uyelik.profil(k["id"])
        self.assertFalse(p["pazarlama_izni"])
        self.assertIsNotNone(p["yas_onay_zaman"])
        p = uyelik.profil_guncelle(k["id"], {"ad_soyad": " Ali Veli ", "telefon": "0532 123 45 67", "favori_takim": "Bursaspor",
                                             "dogum_yili": "1990", "pazarlama_izni": True, "rol": "yonetici"})
        self.assertEqual((p["ad_soyad"], p["telefon"], p["dogum_yili"]), ("Ali Veli", "0532 123 45 67", 1990))
        self.assertTrue(p["pazarlama_izni"])
        self.assertIsNotNone(p["pazarlama_izni_zaman"])
        self.assertEqual(uyelik.kullanici(k["id"])["rol"], "uye", "bilinmeyen alan (rol) yazılmamalı")
        for kotu in ({"telefon": "abc"}, {"dogum_yili": str(time.localtime().tm_year - 10)}, {"dogum_yili": "1800"},
                     {"ad_soyad": "x" * 81}, {"gorunen_ad": "a"}):
            with self.assertRaises(uyelik.UyelikHatasi):
                uyelik.profil_guncelle(k["id"], kotu)
        self.assertEqual(uyelik.profil_guncelle(k["id"], {"telefon": ""})["telefon"], None)

    def test_yas_onayi_zorunlu(self):
        with self.assertRaisesRegex(uyelik.UyelikHatasi, "18"):
            uyelik.kayit_ol("genc@ornek.com", "uzunsifre1", yas_onay=False)
        self.assertIsNone(uyelik.kullanici_eposta("genc@ornek.com"))

    def test_sifre_degistir_diger_oturumlari_kapatir(self):
        uyelik.kayit_ol("sifre@ornek.com", "uzunsifre1")
        b1 = uyelik.giris("sifre@ornek.com", "uzunsifre1")
        b2 = uyelik.giris("sifre@ornek.com", "uzunsifre1")
        kid = uyelik.oturum_kullanici(b1)["id"]
        with self.assertRaises(uyelik.UyelikHatasi):
            uyelik.sifre_degistir(kid, "yanlis-sifre", "yenisifre99")
        yeni = uyelik.sifre_degistir(kid, "uzunsifre1", "yenisifre99")
        self.assertIsNone(uyelik.oturum_kullanici(b1))
        self.assertIsNone(uyelik.oturum_kullanici(b2))
        self.assertIsNotNone(uyelik.oturum_kullanici(yeni))
        uyelik.giris("sifre@ornek.com", "yenisifre99")
        self.assertEqual(uyelik.diger_oturumlari_kapat(kid, yeni), 1)
        self.assertEqual(uyelik.oturum_sayisi(kid), 1)

    def test_hesap_kapat_kisisel_bilgiyi_siler(self):
        k = uyelik.kayit_ol("kapat@ornek.com", "uzunsifre1")
        uyelik.profil_guncelle(k["id"], {"ad_soyad": "Silinecek Kişi", "telefon": "05321234567"})
        uyelik.abonelik_ekle(k["id"], "haftalik")
        with self.assertRaises(uyelik.UyelikHatasi):
            uyelik.hesap_kapat(k["id"], "yanlis-sifre")
        uyelik.hesap_kapat(k["id"], "uzunsifre1")
        ham = b"".join(Path(str(uyelik.DB) + ek).read_bytes() for ek in ("", "-wal") if Path(str(uyelik.DB) + ek).exists())
        for iz in (b"kapat@ornek.com", "Silinecek".encode(), b"05321234567"):
            self.assertNotIn(iz, ham.replace(b"\x00", b""), f"{iz!r} veritabanında kalmamalı")
        with self.assertRaises(uyelik.UyelikHatasi):
            uyelik.giris("kapat@ornek.com", "uzunsifre1")
        self.assertEqual(len(uyelik.abonelik_gecmisi(k["id"])), 1, "muhasebe kaydı kişisiz kalır")
        yon = uyelik.kayit_ol("yon2@ornek.com", "uzunsifre1", ilk_yonetici=True)
        with self.assertRaises(uyelik.UyelikHatasi):
            uyelik.hesap_kapat(yon["id"], "uzunsifre1")


class TestErisimKapisi(_UyeTabani):
    def test_kapali_modda_hic_engel_yok(self):
        os.environ["COK_KULLANICI"] = "0"
        self.assertIsNone(uyelik.erisim_karari("GET", "/api/canli", {}, None))
        self.assertIsNone(uyelik.erisim_karari("POST", "/api/ayarlar", {}, None))

    def test_karar_tablosu(self):
        uye = uyelik.kayit_ol("uye@ornek.com", "uzunsifre1")
        yon = uyelik.yonetici_yap(uyelik.kayit_ol("yon@ornek.com", "uzunsifre1")["eposta"])
        K = uyelik.erisim_karari
        self.assertIsNone(K("GET", "/giris", {}, None))
        self.assertIsNone(K("POST", "/api/uye/giris", {}, None))
        self.assertEqual(K("GET", "/api/canli", {}, None)[0], 401)
        self.assertEqual(K("GET", "/", {}, None)[0], 401)
        self.assertIsNone(K("GET", "/", {}, uye))                          # sayfa açılır, bant aboneliği söyler
        self.assertEqual(K("GET", "/api/canli", {}, uye)[0], 402)
        self.assertEqual(K("POST", "/api/ayarlar", {}, uye)[0], 403)
        self.assertEqual(K("GET", "/api/gunluk", {"zorla": "1"}, uye)[0], 403)
        self.assertIsNone(K("POST", "/api/ayarlar", {}, yon))
        self.assertIsNone(K("GET", "/api/gunluk", {"zorla": "1"}, yon))
        uyelik.abonelik_ekle(uye["id"], "gunluk")
        self.assertIsNone(K("GET", "/api/canli", {}, uye))
        self.assertEqual(K("POST", "/api/kupon/kaydet", {}, uye)[0], 403)  # ortak karneye yazma: sonraki adım
        self.assertEqual(K("GET", "/api/kupon/liste", {}, uye)[0], 403)   # sahibinin kişisel kuponları
        self.assertIsNone(K("GET", "/api/kupon/liste", {}, yon))

    def test_sohbet_gunluk_siniri(self):
        os.environ["SOHBET_GUNLUK_SINIR"] = "2"
        uye = uyelik.kayit_ol("sohbet@ornek.com", "uzunsifre1")
        uyelik.abonelik_ekle(uye["id"], "gunluk")
        for _ in range(2):
            self.assertIsNone(uyelik.erisim_karari("POST", "/api/sohbet", {}, uye))
            uyelik.kullanim_yaz(uye["id"], "sohbet")
        self.assertEqual(uyelik.erisim_karari("POST", "/api/sohbet", {}, uye)[0], 429)
        self.assertIsNone(uyelik.erisim_karari("POST", "/api/iddaa_oku", {}, uye))   # ayrı sayaç
        for _ in range(2):
            uyelik.kullanim_yaz(uye["id"], "goruntu")
        self.assertEqual(uyelik.erisim_karari("POST", "/api/iddaa_oku", {}, uye)[0], 429)
        self.assertEqual(uyelik.ben(uye)["kullanim"]["sohbet"], 2)


class TestSunucuUyelik(_UyeTabani):
    """Gerçek HTTP sunucusu: çerez, yönlendirme, kod 401/402, anahtar ipuçlarının saklanması."""

    def setUp(self):
        super().setUp()
        import arayuz
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), arayuz.H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.kok = f"http://127.0.0.1:{self.srv.server_address[1]}"

        class Yonlendirmesiz(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        self.ac = urllib.request.build_opener(Yonlendirmesiz)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    UZAK = {"CF-Connecting-IP": "203.0.113.7", "Cf-Ray": "test-ray"}     # Cloudflare tünelinden gelen istek

    def _iste(self, yol, govde=None, cerez=None, uzak=False):
        r = urllib.request.Request(self.kok + yol, data=json.dumps(govde).encode() if govde is not None else None,
                                   headers={"Content-Type": "application/json", **({"Cookie": cerez} if cerez else {}),
                                            **(self.UZAK if uzak else {})})
        try:
            y = self.ac.open(r, timeout=10)
        except urllib.error.HTTPError as e:
            y = e
        return y.status if hasattr(y, "status") else y.code, dict(y.headers), y.read()

    def test_akis(self):
        uyelik.kayit_ol("sahip@ornek.com", "uzunsifre1", ilk_yonetici=True)   # yönetici zaten var
        kod, bas, _ = self._iste("/")
        self.assertEqual((kod, bas.get("Location")), (302, "/tanitim"))
        kod, _, govde = self._iste("/giris")
        self.assertEqual(kod, 200)
        self.assertIn("Maç Analist", govde.decode())
        self.assertEqual(self._iste("/api/canli")[0], 401)

        kod, bas, govde = self._iste("/api/uye/kayit", {"eposta": "http@ornek.com", "sifre": "uzunsifre1", "yas_onay": True})
        self.assertEqual(kod, 200, govde)
        cerez_satiri = bas["Set-Cookie"]
        self.assertIn("HttpOnly", cerez_satiri)
        self.assertIn("SameSite=Lax", cerez_satiri)
        cerez = cerez_satiri.split(";")[0]

        ben = json.loads(self._iste("/api/uye/ben", cerez=cerez)[2])
        self.assertTrue(ben["giris"])
        self.assertIsNone(ben["abonelik"])
        kod, _, govde = self._iste("/api/canli", cerez=cerez)
        self.assertEqual(kod, 402)
        self.assertTrue(json.loads(govde)["abonelik_gerekli"])

        durum = json.loads(self._iste("/api/durum", cerez=cerez)[2])
        self.assertNotIn("api_football", durum, "anahtar ipucu üyeye gösterilmemeli")

        kod, _, sayfa = self._iste("/", cerez=cerez)
        self.assertEqual(kod, 200)
        self.assertIn(b"/uye.js", sayfa)

        self.assertEqual(self._iste("/api/ayarlar", {"api_football": "x"}, cerez=cerez)[0], 403)
        self._iste("/api/uye/cikis", {}, cerez=cerez)
        self.assertEqual(self._iste("/api/canli", cerez=cerez)[0], 401)

    def test_kapali_modda_eski_davranis(self):
        os.environ["COK_KULLANICI"] = "0"
        kod, _, sayfa = self._iste("/")
        self.assertEqual(kod, 200)
        self.assertNotIn(b"/uye.js", sayfa)
        durum = json.loads(self._iste("/api/durum")[2])
        self.assertIn("api_football", durum)
        self.assertEqual(self._iste("/api/uye/giris", {"eposta": "a@b.co", "sifre": "x"})[0], 400)

    def test_reddedilen_post_govdesi_okunur(self):
        """Kapı POST'u reddetse de gövde okunmalı; yoksa Windows bağlantıyı sıfırlar (WinError 10053)
        ve istemci 401 yerine bağlantı hatası alır. 2026-12-24 öz-denetiminde kararsız test olarak yakalandı."""
        os.environ["COK_KULLANICI"] = "0"
        govde = {"api_football": "x" * 300_000}
        for _ in range(15):
            self.assertEqual(self._iste("/api/ayarlar", govde, uzak=True)[0], 401)

    def test_tunelden_gelen_her_zaman_korunur(self):
        os.environ["COK_KULLANICI"] = "0"                    # bilgisayardaki varsayılan kurulum
        kod, bas, _ = self._iste("/", uzak=True)
        self.assertEqual((kod, bas.get("Location")), (302, "/tanitim"))
        self.assertEqual(self._iste("/api/canli", uzak=True)[0], 401)
        self.assertEqual(self._iste("/api/tunel", uzak=True)[0], 401)
        self.assertEqual(self._iste("/api/tunel/ac", {}, uzak=True)[0], 401)
        self.assertEqual(self._iste("/api/ayarlar", {"api_football": "x"}, uzak=True)[0], 401)
        self.assertEqual(self._iste("/")[0], 200)              # bilgisayardan: eskisi gibi girişsiz

        # internetten ilk kayıt bile yönetici olamaz
        kod, bas, _ = self._iste("/api/uye/kayit", {"eposta": "yabanci@ornek.com", "sifre": "uzunsifre1", "yas_onay": True}, uzak=True)
        self.assertEqual(kod, 200)
        self.assertIn("Secure", bas["Set-Cookie"], "tünel https: çerez Secure olmalı")
        yabanci = bas["Set-Cookie"].split(";")[0]
        self.assertFalse(json.loads(self._iste("/api/uye/ben", cerez=yabanci, uzak=True)[2])["yonetici"])
        self.assertEqual(self._iste("/api/canli", cerez=yabanci, uzak=True)[0], 402)
        self.assertEqual(self._iste("/api/tunel/ac", {}, cerez=yabanci, uzak=True)[0], 403)
        self.assertEqual(self._iste("/api/ayarlar", {"api_football": "x"}, cerez=yabanci, uzak=True)[0], 403)
        self.assertNotIn("api_football", json.loads(self._iste("/api/durum", cerez=yabanci, uzak=True)[2]))

        # bilgisayardan ilk kayıt yönetici olur; telefondan (tünel) bu hesapla tam erişim
        kod, bas, _ = self._iste("/api/uye/kayit", {"eposta": "sahip@ornek.com", "sifre": "uzunsifre1", "yas_onay": True})
        self.assertNotIn("Secure", bas["Set-Cookie"])
        kod, bas, _ = self._iste("/api/uye/giris", {"eposta": "sahip@ornek.com", "sifre": "uzunsifre1"}, uzak=True)
        sahip = bas["Set-Cookie"].split(";")[0]
        ben = json.loads(self._iste("/api/uye/ben", cerez=sahip, uzak=True)[2])
        self.assertTrue(ben["yonetici"])
        durum = json.loads(self._iste("/api/durum", cerez=sahip, uzak=True)[2])
        self.assertFalse(durum["bu_bilgisayar"], "tünelden gelen istek 'bu bilgisayar' sayılmamalı")
        self.assertTrue(durum["yonetici"], "sunucuda yönetici API anahtarı ayarını görebilmeli")
        self.assertEqual(self._iste("/api/tunel", cerez=sahip, uzak=True)[0], 200)
        kod, _, sayfa = self._iste("/", cerez=sahip, uzak=True)
        self.assertEqual(kod, 200)
        self.assertIn(b"/uye.js", sayfa)

        # reklam kartları ve betiği giriş yapmamış ziyaretçiye açık
        self.assertEqual(json.loads(self._iste("/api/tunel/nabiz", uzak=True)[2])["kimlik"], __import__("tunel").NABIZ)   # sağlık kontrolü girişsiz
        self.assertEqual(self._iste("/reklam.js", uzak=True)[0], 200)
        self.assertIn("kartlar", json.loads(self._iste("/api/reklam", uzak=True)[2]))
        self.assertIn(b"/reklam.js", self._iste("/giris", uzak=True)[2])

        # tanıtım herkese açık; yönetim paneli yalnız yöneticiye
        kod, _, sayfa = self._iste("/tanitim", uzak=True)
        self.assertEqual(kod, 200)
        self.assertIn(b'property="og:title"', sayfa, "paylaşım önizlemesi (Open Graph) olmalı")
        self.assertIn(b'og:image" content="http', sayfa, "önizleme resmi tam adres olmalı")
        self.assertNotIn(b"/uye.js", sayfa)
        self.assertEqual(json.loads(self._iste("/api/tanitim", uzak=True)[2])["planlar"][2]["fiyat"], "299,99 ₺")
        self.assertEqual(self._iste("/yonetim", cerez=yabanci, uzak=True)[0], 302)
        self.assertEqual(self._iste("/api/yonetim/ozet", cerez=yabanci, uzak=True)[0], 403)
        self.assertEqual(self._iste("/api/yonetim/abonelik", {"eposta": "yabanci@ornek.com", "plan": "yillik"},
                                    cerez=yabanci, uzak=True)[0], 403)
        self.assertEqual(self._iste("/api/yonetim/ozet", cerez=sahip, uzak=True)[0], 200)
        self.assertEqual(self._iste("/yonetim/video", cerez=yabanci, uzak=True)[0], 302)    # video stüdyosu yalnız yöneticiye
        kod, _, sayfa = self._iste("/yonetim/video", cerez=sahip, uzak=True)
        self.assertEqual(kod, 200)
        self.assertIn("MediaRecorder".encode(), sayfa)
        kod, _, g = self._iste("/api/yonetim/abonelik", {"eposta": "yabanci@ornek.com", "plan": "haftalik"}, cerez=sahip, uzak=True)
        self.assertTrue(json.loads(g)["ok"])
        self.assertEqual(uyelik.erisim_durumu(uyelik.kullanici_eposta("yabanci@ornek.com")), "abone")

        # Hesabım: aboneliği olmayan üye de girer; profil veritabanına yazılır; yaş onayı olmadan kayıt yok
        self.assertEqual(self._iste("/api/uye/kayit", {"eposta": "onaysiz@ornek.com", "sifre": "uzunsifre1"}, uzak=True)[0], 400)
        kod, bas, _ = self._iste("/api/uye/kayit", {"eposta": "abonesiz@ornek.com", "sifre": "uzunsifre1", "yas_onay": True}, uzak=True)
        abonesiz = bas["Set-Cookie"].split(";")[0]
        self.assertEqual(self._iste("/api/canli", cerez=abonesiz, uzak=True)[0], 402)
        self.assertEqual(self._iste("/hesabim", cerez=abonesiz, uzak=True)[0], 200)
        ozet = json.loads(self._iste("/api/uye/profil", cerez=abonesiz, uzak=True)[2])
        self.assertEqual(ozet["hesap"]["eposta"], "abonesiz@ornek.com")
        kod, _, g = self._iste("/api/uye/profil", {"profil": {"ad_soyad": "Deneme Üye", "favori_takim": "Göztepe"}},
                               cerez=abonesiz, uzak=True)
        self.assertTrue(json.loads(g)["ok"])
        self.assertEqual(uyelik.profil(uyelik.kullanici_eposta("abonesiz@ornek.com")["id"])["favori_takim"], "Göztepe")
        self.assertEqual(self._iste("/api/uye/profil", uzak=True)[0], 401)
        self.assertEqual(self._iste("/hesabim", uzak=True)[0], 302)

        # ikinci yerel kayıt yönetici olmaz (yönetici zaten var)
        self._iste("/api/uye/kayit", {"eposta": "ikinci@ornek.com", "sifre": "uzunsifre1", "yas_onay": True})
        self.assertEqual(uyelik.kullanici_eposta("ikinci@ornek.com")["rol"], "uye")


    def test_sunucuda_kurulum_kodu_ile_ilk_yonetici(self):
        os.environ["KURULUM_KODU"] = "a1b2c3d4e5f6a7b8c9d0"
        self.addCleanup(os.environ.pop, "KURULUM_KODU", None)
        # yanlış kod: internetten kayıt yönetici olmaz
        self._iste("/api/uye/kayit", {"eposta": "x@ornek.com", "sifre": "uzunsifre1", "yas_onay": True,
                                      "kurulum_kodu": "yanlis"}, uzak=True)
        self.assertEqual(uyelik.kullanici_eposta("x@ornek.com")["rol"], "uye")
        # doğru kod: ilk yönetici olur
        self._iste("/api/uye/kayit", {"eposta": "sahip@ornek.com", "sifre": "uzunsifre1", "yas_onay": True,
                                      "kurulum_kodu": "a1b2c3d4e5f6a7b8c9d0"}, uzak=True)
        self.assertEqual(uyelik.kullanici_eposta("sahip@ornek.com")["rol"], "yonetici")
        # yönetici varken kod bir daha işe yaramaz
        self._iste("/api/uye/kayit", {"eposta": "ucuncu@ornek.com", "sifre": "uzunsifre1", "yas_onay": True,
                                      "kurulum_kodu": "a1b2c3d4e5f6a7b8c9d0"}, uzak=True)
        self.assertEqual(uyelik.kullanici_eposta("ucuncu@ornek.com")["rol"], "uye")


class TestTunel(unittest.TestCase):
    def setUp(self):
        import tunel
        self.t = tunel
        self._eski = tunel.KLASOR
        tunel.KLASOR = Path(tempfile.mkdtemp(prefix="tunel_test_"))

    def tearDown(self):
        self.t.KLASOR = self._eski

    def test_adres_bulunur(self):
        log = ("2026 INF Requesting new quick Tunnel on trycloudflare.com...\n"
               "INF |  https://ornek-kelime-dort-bes.trycloudflare.com  |\n")
        self.assertEqual(self.t.adres_bul(log), "https://ornek-kelime-dort-bes.trycloudflare.com")
        self.assertIsNone(self.t.adres_bul("baglanti yok"))
        self.assertIsNone(self.t.adres_bul("https://kotu.example.com"))

    def test_kapat_surec_yokken_guvenli(self):
        d = self.t.kapat()
        self.assertEqual(d["durum"], "kapali")
        self.assertFalse(json.loads((self.t.KLASOR / "tunel.json").read_text(encoding="utf-8"))["acik"])
        self.t.otomatik(8765)                                   # kapalı bırakıldıysa açmaya çalışmamalı
        self.assertEqual(self.t.durum()["durum"], "kapali")


    def _sahte(self, saglam):
        """Gerçek tünel/ağ açılmaz: nabız, ac ve kapat sahte."""
        t = self.t
        cagri = {"ac": 0, "kapat": 0}
        eski = (t.nabiz_kontrol, t.ac, t.kapat)
        t.nabiz_kontrol = lambda adres, zaman_asimi=15: saglam
        def ac(port):
            cagri["ac"] += 1
            t._ayarla(durum="acik", adres="https://yeni-adres.trycloudflare.com")
        def kapat():
            cagri["kapat"] += 1
            t._ayarla(durum="kapali", adres=None)
        t.ac, t.kapat = ac, kapat
        self.addCleanup(lambda: (setattr(t, "nabiz_kontrol", eski[0]), setattr(t, "ac", eski[1]), setattr(t, "kapat", eski[2]),
                                 t._ayarla(durum="kapali", adres=None, yeniden_acilma=0, son_kontrol=None, kontrol_ok=None)))
        return cagri

    def test_saglikli_tunel_ellenmez(self):
        cagri = self._sahte(True)
        self.t._ayarla(durum="acik", adres="https://eski.trycloudflare.com")
        self.assertEqual(self.t.kontrol_et(8765, 0), 0)
        self.assertEqual(cagri, {"ac": 0, "kapat": 0})
        self.assertTrue(self.t.durum()["kontrol_ok"])

    def test_kopan_tunel_iki_hatadan_sonra_yeniden_acilir(self):
        cagri = self._sahte(False)
        self.t._ayarla(durum="acik", adres="https://olu.trycloudflare.com")
        self.assertEqual(self.t.kontrol_et(8765, 0), 1)             # tek hata: henüz dokunma (anlık takılma olabilir)
        self.assertEqual(cagri["ac"], 0)
        self.assertEqual(self.t.kontrol_et(8765, 1), 0)             # ikinci hata: kapat + yeniden aç
        self.assertEqual(cagri, {"ac": 1, "kapat": 1})
        d = self.t.durum()
        self.assertEqual((d["adres"], d["yeniden_acilma"], d["eski_adres"]),
                         ("https://yeni-adres.trycloudflare.com", 1, "https://olu.trycloudflare.com"))

    def test_kapali_tunel_kontrol_edilmez(self):
        cagri = self._sahte(False)
        self.t._ayarla(durum="kapali", adres=None)
        self.assertEqual(self.t.kontrol_et(8765, 5), 0)
        self.assertEqual(cagri, {"ac": 0, "kapat": 0})

    def test_nabiz_ulasilamazsa_false(self):
        self.assertFalse(self.t.nabiz_kontrol("http://127.0.0.1:9", zaman_asimi=1))


class TestOrtakOnbellek(unittest.TestCase):
    def _istemci(self, gecikme=0.2):
        from api_football import APIFootball

        class Cevap:
            headers = {"x-ratelimit-requests-remaining": "99"}
            def raise_for_status(self): pass
            def json(self): return {"errors": [], "response": [{"ok": 1}], "paging": {"total": 1}}

        class SahteOturum:
            def __init__(self):
                self.sayi = 0
                self.kilit = threading.Lock()
            def get(self, *a, **k):
                with self.kilit:
                    self.sayi += 1
                time.sleep(gecikme)
                return Cevap()

        a = APIFootball(key="test-anahtari")
        a.s = SahteOturum()
        return a

    def test_ayni_anda_gelen_ayni_istek_tek_cagri(self):
        a = self._istemci()
        sonuclar = []
        ip = [threading.Thread(target=lambda: sonuclar.append(a.get("fixtures", ttl=60, id=7))) for _ in range(12)]
        for t in ip:
            t.start()
        for t in ip:
            t.join()
        self.assertEqual(a.s.sayi, 1, "12 eşzamanlı istek API'ye tek çağrı olarak gitmeli")
        self.assertEqual(len(sonuclar), 12)
        self.assertEqual(a.istek_sayisi, 1)
        self.assertEqual(a.onbellekten, 11)

    def test_farkli_istekler_ayri_cagri_ve_ttl(self):
        a = self._istemci(gecikme=0)
        a.get("fixtures", ttl=60, id=1)
        a.get("fixtures", ttl=60, id=2)
        a.get("fixtures", ttl=60, id=1)
        self.assertEqual(a.s.sayi, 2)
        a.get("fixtures", ttl=0, id=1)                 # ttl=0: her zaman taze
        self.assertEqual(a.s.sayi, 3)

    def test_onbellek_sinirli(self):
        a = self._istemci(gecikme=0)
        a.ONBELLEK_SINIRI = 10
        for i in range(40):
            a.get("fixtures", ttl=60, id=i)
        self.assertLessEqual(len(a._cache), 10)
        self.assertLessEqual(len(a._anahtar_kilitleri), 10)


if __name__ == "__main__":
    unittest.main()
