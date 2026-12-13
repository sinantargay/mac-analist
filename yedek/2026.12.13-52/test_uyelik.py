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
                      os.environ.get("SOHBET_GUNLUK_SINIR"), tunel.KLASOR)
        tmp = Path(tempfile.mkdtemp(prefix="uyelik_test_"))
        uyelik.KLASOR, uyelik.DB = tmp, tmp / "uyeler.db"
        tunel.KLASOR = tmp
        uyelik.SIFRE_TUR = 1000                    # testler hızlı çalışsın (gerçekte 600.000)
        uyelik._denemeler.clear()
        os.environ["COK_KULLANICI"] = "1"

    def tearDown(self):
        import tunel
        uyelik.KLASOR, uyelik.DB, uyelik.SIFRE_TUR, cok, sinir, tunel.KLASOR = self._eski
        for ad, v in (("COK_KULLANICI", cok), ("SOHBET_GUNLUK_SINIR", sinir)):
            if v is None:
                os.environ.pop(ad, None)
            else:
                os.environ[ad] = v
        uyelik._denemeler.clear()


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
        self.assertEqual((kod, bas.get("Location")), (302, "/giris"))
        kod, _, govde = self._iste("/giris")
        self.assertEqual(kod, 200)
        self.assertIn("Maç Analist", govde.decode())
        self.assertEqual(self._iste("/api/canli")[0], 401)

        kod, bas, govde = self._iste("/api/uye/kayit", {"eposta": "http@ornek.com", "sifre": "uzunsifre1"})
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

    def test_tunelden_gelen_her_zaman_korunur(self):
        os.environ["COK_KULLANICI"] = "0"                    # bilgisayardaki varsayılan kurulum
        kod, bas, _ = self._iste("/", uzak=True)
        self.assertEqual((kod, bas.get("Location")), (302, "/giris"))
        self.assertEqual(self._iste("/api/canli", uzak=True)[0], 401)
        self.assertEqual(self._iste("/api/tunel", uzak=True)[0], 401)
        self.assertEqual(self._iste("/api/tunel/ac", {}, uzak=True)[0], 401)
        self.assertEqual(self._iste("/api/ayarlar", {"api_football": "x"}, uzak=True)[0], 401)
        self.assertEqual(self._iste("/")[0], 200)              # bilgisayardan: eskisi gibi girişsiz

        # internetten ilk kayıt bile yönetici olamaz
        kod, bas, _ = self._iste("/api/uye/kayit", {"eposta": "yabanci@ornek.com", "sifre": "uzunsifre1"}, uzak=True)
        self.assertEqual(kod, 200)
        self.assertIn("Secure", bas["Set-Cookie"], "tünel https: çerez Secure olmalı")
        yabanci = bas["Set-Cookie"].split(";")[0]
        self.assertFalse(json.loads(self._iste("/api/uye/ben", cerez=yabanci, uzak=True)[2])["yonetici"])
        self.assertEqual(self._iste("/api/canli", cerez=yabanci, uzak=True)[0], 402)
        self.assertEqual(self._iste("/api/tunel/ac", {}, cerez=yabanci, uzak=True)[0], 403)
        self.assertEqual(self._iste("/api/ayarlar", {"api_football": "x"}, cerez=yabanci, uzak=True)[0], 403)
        self.assertNotIn("api_football", json.loads(self._iste("/api/durum", cerez=yabanci, uzak=True)[2]))

        # bilgisayardan ilk kayıt yönetici olur; telefondan (tünel) bu hesapla tam erişim
        kod, bas, _ = self._iste("/api/uye/kayit", {"eposta": "sahip@ornek.com", "sifre": "uzunsifre1"})
        self.assertNotIn("Secure", bas["Set-Cookie"])
        kod, bas, _ = self._iste("/api/uye/giris", {"eposta": "sahip@ornek.com", "sifre": "uzunsifre1"}, uzak=True)
        sahip = bas["Set-Cookie"].split(";")[0]
        ben = json.loads(self._iste("/api/uye/ben", cerez=sahip, uzak=True)[2])
        self.assertTrue(ben["yonetici"])
        durum = json.loads(self._iste("/api/durum", cerez=sahip, uzak=True)[2])
        self.assertFalse(durum["bu_bilgisayar"], "tünelden gelen istek 'bu bilgisayar' sayılmamalı")
        self.assertEqual(self._iste("/api/tunel", cerez=sahip, uzak=True)[0], 200)
        kod, _, sayfa = self._iste("/", cerez=sahip, uzak=True)
        self.assertEqual(kod, 200)
        self.assertIn(b"/uye.js", sayfa)

        # ikinci yerel kayıt yönetici olmaz (yönetici zaten var)
        self._iste("/api/uye/kayit", {"eposta": "ikinci@ornek.com", "sifre": "uzunsifre1"})
        self.assertEqual(uyelik.kullanici_eposta("ikinci@ornek.com")["rol"], "uye")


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
