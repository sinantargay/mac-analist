"""Spor Toto analizi ve parçalı kupon motoru. Gerçek veriye dokunmaz."""
import copy
import itertools
import math
import random
import time
import unittest
from unittest import mock

import oz_denetim
import toto
import toto_analiz as TA
import toto_kupon as TK
import toto_program as TP


def ps(n, tohum=3):
    r = random.Random(tohum)
    out = []
    for _ in range(n):
        a, b, c = r.random() + .1, r.random() * .5 + .1, r.random() + .1
        out.append({"1": a / (a + b + c), "0": b / (a + b + c), "2": c / (a + b + c)})
    return out


def mac(sira=1, p=(.66, .2, .14), **k):
    d = dict(zip("102", p))
    t = {"seri": "GGGBG", "puan": 13, "eksik": 1, "eksik_ad": ["X"], "saha": {"mac": 8, "at": 2.0, "ye": .8}, "dinlenme": 6}
    return {"sira": sira, "ev": f"Ev{sira}", "dep": f"Dep{sira}", "p": d, "piyasa_p": d, "model_p": d, "kaynak": "piyasa",
            "burolar": {"zaman": time.time(), "n": 8, "aralik": {x: [v - .01, v + .01] for x, v in d.items()}},
            "veri": {"zaman": time.time(), "ev": t, "dep": {**t, "seri": "BMBGM", "puan": 5}}, **k}


class Motor(unittest.TestCase):
    def test_kademe_sayimi_kaba_kuvvetle_ayni(self):
        k, s = ["1", "10", "2", "102", "0", "12"], "110201"
        bek = [0] * 4
        for kol in itertools.product(*k):
            y = sum(a != b for a, b in zip(kol, s))
            if y < 4:
                bek[y] += 1
        self.assertEqual(TK.kademe_sayilari(k, s), bek)

    def test_olcum_kesin_hesapla_uyumlu(self):
        p = ps(15)
        o = toto.optimize([{"id": i, "p": x} for i, x in enumerate(p)], 48)
        r = TK.olc([TP._tek_dizi(o["secimler"])], p)
        for k in (12, 13, 14):
            self.assertAlmostEqual(r[k], o["p_en_az"][k], delta=0.012)

    def test_uret_butce_zorunlu_ve_tekrarlanabilir(self):
        p = ps(15, 5)
        a = TK.uret(p, 96, 4, {0: "2", 3: "10"}, n=1500)
        self.assertLessEqual(sum(TK.kolon(k) for k in a), 96)
        self.assertTrue(all(k[0] == "2" and k[3] == "10" for k in a))
        self.assertEqual(len({tuple(k) for k in a}), len(a))
        self.assertEqual(a, TK.uret(p, 96, 4, {0: "2", 3: "10"}, n=1500))
        with self.assertRaises(ValueError):
            TK.uret(p, 4, 1, {0: "102", 1: "10"})

    def test_favori_haftasinda_ikramiye_dusuk(self):
        halk = [TK.halk_payi({"1": .6, "0": .25, "2": .15})] * 15
        fav, sur = TK.ikramiyeler(halk, "1" * 15), TK.ikramiyeler(halk, "1" * 8 + "2" * 7)
        self.assertLess(fav[3], 100)
        self.assertGreater(sur[3], fav[3] * 20)
        self.assertEqual(fav, sorted(fav, reverse=True))


class Analiz(unittest.TestCase):
    def test_konsensus(self):
        b = lambda a, x, c: {"bets": [{"name": "Match Winner", "values": [{"value": "Home", "odd": a}, {"value": "Draw", "odd": x}, {"value": "Away", "odd": c}]}]}
        self.assertIsNone(TA.konsensus([]))
        self.assertIsNone(TA.konsensus([{"bookmakers": [b(2, 3.4, 3.6)] * 2}]))
        k = TA.konsensus([{"bookmakers": [b("2.0", "3.4", "3.6")] * 4 + [b("90", "3.4", "3.6")]}])   # bozuk satır atılır
        self.assertEqual(k["n"], 4)
        self.assertAlmostEqual(sum(k["p"].values()), 1)

    def test_banko_butun_kontroller_temizken(self):
        a = TA.mac_analizi(mac())
        self.assertEqual((a["sinif"], a["fav"]), ("banko", "1"))
        self.assertTrue(TA.mac_analizi(mac(p=(.75, .15, .1)))["guclu"])

    def test_kontrol_takilinca_sartli(self):
        m = mac(); m["model_p"] = {"1": .3, "0": .3, "2": .4}
        a = TA.mac_analizi(m)
        self.assertEqual(a["sinif"], "sartli")
        self.assertTrue(any("model" in n.lower() for n in a["neden"]))
        m = mac(); m.pop("burolar")
        self.assertEqual(TA.mac_analizi(m)["sinif"], "sartli")      # veri yoksa banko denmez

    def test_eksik_ya_da_eski_bilgiyle_banko_yok(self):
        def bozuk(f):
            m = copy.deepcopy(mac()); f(m); return TA.mac_analizi(m)["sinif"]
        for f in (lambda m: m.pop("model_p"), lambda m: m.pop("veri"), lambda m: m["veri"]["ev"].pop("seri"),
                  lambda m: m["veri"]["ev"].pop("saha"), lambda m: m["veri"]["ev"].pop("eksik"),
                  lambda m: m["burolar"].update(zaman=time.time() - 7 * 3600), lambda m: m["veri"].update(zaman=1)):
            self.assertEqual(bozuk(f), "sartli")
        self.assertEqual(bozuk(lambda m: m.update(kaynak="varsayılan (veri yok)")), "veri_yok")

    def test_eksik_listesi_yoksa_sifir_denmez(self):
        class A:
            def get(self, yol, **k): return []
        fx = {"fixture": {"id": 1, "timestamp": time.time()}, "league": {"id": 1, "season": 2026},
              "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 2, "name": "B"}}}
        self.assertNotIn("eksik", TA.veri_topla(A(), fx)["ev"])

    def test_surpriz_dengeli_ve_veri_yok(self):
        a = TA.mac_analizi(mac(p=(.5, .28, .22)))
        self.assertEqual((a["sinif"], a["surpriz_sonuc"]), ("surpriz", "0"))
        self.assertEqual(TA.mac_analizi(mac(p=(.4, .28, .32)))["sinif"], "dengeli")
        m = mac(); m.pop("piyasa_p")
        self.assertEqual(TA.mac_analizi(m)["sinif"], "veri_yok")

    def test_garanti_denmez(self):
        for p in ((.9, .06, .04), (.5, .3, .2), (.4, .3, .3)):
            self.assertNotIn("garanti", " ".join(TA.mac_analizi(mac(p=p))["neden"]).lower())


class Hafta(unittest.TestCase):
    def _d(self, kapanis):
        r = random.Random(1)
        return {"kapanis": kapanis, "ayar": {"kolon_fiyat": 10.0, "butce": 480.0},
                "maclar": [{**mac(i, (.35 + r.random() * .4, .15, .1 + r.random() * .2)),
                            "tarihce": [{"zaman": "01.12 10:00", "p": {"1": .5, "0": .3, "2": .2}}]} for i in range(1, 16)]}

    def test_sonuc_oneriyi_geriye_donuk_degistirmez(self):
        d = self._d("2020-12-02 20:00")
        once = {s["id"]: s["sonuclar"] for s in TP.hesapla(d)["secimler"]}
        for m in d["maclar"]:
            m.update({"sonuc": "2", "p": {"1": 0., "0": 0., "2": 1.}})
        h = TP.hesapla(d)
        self.assertTrue(h["donuk"])
        self.assertEqual(once, {s["id"]: s["sonuclar"] for s in h["secimler"]})
        self.assertLess(h["beklenen_dogru"], 15)
        self.assertNotIn("%0)", " ".join(s["neden"] for s in h["secimler"]))
        self.assertIn("parcali", h["denetim"]["paketler"])

    def test_canli_veri_gerekceyi_degistirmez(self):
        d = self._d("2020-12-02 20:00")
        an = lambda h: {int(k): (a["sinif"], a["neden"]) for k, a in h["analiz"]["maclar"].items()}
        ilk = TP.hesapla(d)
        for m in d["maclar"]:
            m.update({"model_p": {"1": .01, "0": .01, "2": .98}, "p": {"1": .01, "0": .01, "2": .98}, "veri": {}})
            m.pop("burolar")
        son = TP.hesapla(d)
        self.assertEqual(an(ilk), an(son))
        self.assertEqual([s["neden"] for s in ilk["secimler"]], [s["neden"] for s in son["secimler"]])
        self.assertEqual(ilk["butce_tablosu"], son["butce_tablosu"])

    def test_donmus_kupon_butceyle_degismez_ve_diske_yazilir(self):
        d, disk = self._d("2020-12-02 20:00"), {}
        d["maclar"][0]["zorunlu"] = ["2"]
        disk["d"] = d
        with mock.patch.object(TP, "yukle", lambda: copy.deepcopy(disk["d"])), \
                mock.patch.object(TP, "kaydet", lambda x: disk.update(d=x)):
            a = TP.hesapla(TP.yukle_dondur(), 100)
            b = TP.hesapla(TP.yukle_dondur(), 5000)
        self.assertTrue(disk["d"]["kapanis_donduruldu"])
        self.assertEqual(a["kolon"], b["kolon"])
        self.assertEqual(a["secimler"][0]["sonuclar"], ["2"])       # sabitlenen seçim kapanışta kaybolmaz

    def test_kapanis_saati_yoksa_sonuc_sizmaz(self):
        d = self._d(None)
        d["maclar"][0].update({"sonuc": "2", "p": {"1": 0., "0": 0., "2": 1.}})
        h = TP.hesapla(d)
        self.assertTrue(h["donuk"])
        self.assertNotIn("sabitlediniz", h["secimler"][0]["neden"])
        self.assertIn("1", h["secimler"][0]["sonuclar"])

    def test_api_arizasi_son_iyi_olasiligi_korur(self):
        class A:
            def mac(self, f): raise OSError("bağlantı yok")
        m = mac(fid=5, tarihce=[{"zaman": "01.12 10:00", "p": {"1": .66, "0": .2, "2": .14}}])
        TP.mac_olasiligi(A(), m)
        self.assertEqual(m["p"]["1"], .66)
        self.assertEqual(len(m["tarihce"]), 1)
        self.assertNotEqual(TA.mac_analizi(m)["sinif"], "banko")
        y = {"sira": 1, "ev": "a", "dep": "b", "fid": 5}
        TP.mac_olasiligi(A(), y)
        self.assertEqual(TA.mac_analizi(y)["sinif"], "veri_yok")

    def test_yilbasi_kapanisi(self):
        p = lambda x: {"1": x, "0": .2, "2": .8 - x}
        m = {"tarihce": [{"zaman": "28.12 10:00", "p": p(.3)}, {"zaman": "31.12 10:00", "p": p(.4)}, {"zaman": "03.01 10:00", "p": p(.7)}]}
        self.assertEqual(TP._kapanis_p({"kapanis": "2027-01-02 15:00"}, m), p(.4))

    def test_on_uc_macta_paket_yok(self):
        d = self._d("2099-12-02 20:00"); d["maclar"] = d["maclar"][:13]
        self.assertEqual(TP.hesapla(d)["paketler"], {})

    def test_cok_sabitlemede_oneri_kotulesmez(self):
        d = self._d("2099-12-02 20:00")
        for m in d["maclar"][:13]:
            m["zorunlu"] = ["1"]
        p = TP.hesapla(d)["paketler"]
        en = max(p["tek"]["p_en_az"]["12"], p.get("parcali", p["tek"])["p_en_az"]["12"])
        self.assertEqual([x["p_en_az"]["12"] for x in p.values() if x["onerilen"]], [en])

    def test_oyna_gecersiz_secim_ve_tazelik(self):
        disk = {"d": self._d("2099-12-02 20:00")}
        with mock.patch.object(TP, "yukle", lambda: copy.deepcopy(disk["d"])), \
                mock.patch.object(TP, "kaydet", lambda x: disk.update(d=x)):
            with self.assertRaises(ValueError):
                TP.oyna([], 10, 1, [["11"] + ["1"] * 14])
            d = TP.oyna([], 20, 2, [["1"] * 15, ["10"] + ["1"] * 14])
        self.assertIsNone(TP.kupon_tazelik(d))
        d["maclar"][1]["p"] = {"1": .1, "0": .3, "2": .6}
        self.assertEqual([x["sira"] for x in TP.kupon_tazelik(d)["maclar"]], [2])

    def test_acik_hafta_paketler(self):
        d = self._d("2099-12-02 20:00")
        h = TP.hesapla(d)
        self.assertFalse(h["donuk"])
        for x in h["paketler"].values():
            self.assertLessEqual(x["kolon"], 48)
            self.assertLessEqual(x["p_bedel"], 1)
        self.assertTrue(all(s["neden"] for s in h["secimler"]))
        for m in d["maclar"]:
            m["p"] = TP.toto._normalize(m["p"])
        self.assertEqual([b for b in oz_denetim.toto_tutarliligi(copy.deepcopy(d)) if b["seviye"] == "hata"], [])

    def test_oynanan_paket_en_iyi_kuponla_sayilir(self):
        d = self._d("2020-12-02 20:00")
        d["oynanan"] = {"kuponlar": [["1"] * 15, ["2"] * 15], "kolon": 2, "secimler": []}
        for m in d["maclar"][:10]:
            m.update({"sonuc": "2" if m["sira"] <= 7 else "1", "p": {"1": float(m["sira"] > 7), "0": 0., "2": float(m["sira"] <= 7)}})
        h = TP.hesapla(d)
        self.assertEqual(h["canli_takip"]["tutan"], 7)            # iki kuponun birleşimi (10) değil
        self.assertEqual(h["denetim"]["oyn_tutan"], 7)
        self.assertEqual(TP._arsiv(d)["sonuc"]["tutan_mac"], 7)

    def test_kupon_oynanmamis_hafta_karnede(self):
        self.assertEqual(len(TP.karne({"gecmis": [{"denetim": {"biten": 15}}, {"denetim": None}]})), 1)


if __name__ == "__main__":
    unittest.main()
