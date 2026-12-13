import itertools, math, random, unittest
import gunluk as G


def kaba(ayaklar, k, b):
    n = len(ayaklar); bek = pk = 0.0
    for sonuc in itertools.product([0, 1], repeat=n):
        p = math.prod(a["olasilik"] if s else 1 - a["olasilik"] for a, s in zip(ayaklar, sonuc))
        kaz = [a["oran"] for a, s in zip(ayaklar, sonuc) if s]
        od = sum(math.prod(c) for c in itertools.combinations(kaz, k)) * b
        bek += p * od
        pk += p if od > math.comb(n, k) * b else 0
    return bek, pk


class T(unittest.TestCase):
    def test_kaba_kuvvet(self):
        r = random.Random(1)
        for _ in range(40):
            n = r.randint(2, 7)
            ay = [{"olasilik": r.uniform(.3, .9), "oran": r.uniform(1.2, 3.5)} for _ in range(n)]
            k = r.randint(1, n)
            h = G.sistem_hesapla(ay, k, 10)
            bek, pk = kaba(ay, k, 10)
            self.assertAlmostEqual(h["beklenen_odeme"], round(bek, 2), places=1)
            self.assertAlmostEqual(h["p_kar"], round(pk, 4), places=3)
            self.assertEqual(h["kolon"], math.comb(n, k))

    def test_ad(self):
        ay = [{"olasilik": .7, "oran": 1.5}] * 5
        self.assertEqual(G.sistem_hesapla(ay, 3)["ad"], "5'in 3'ü")
        self.assertEqual(G.sistem_hesapla(ay[:4], 2)["ad"], "4'ün 2'si")

    def test_surpriz(self):
        m = {"fid": 1, "mac": "A - B", "ev": "A", "dep": "B", "lig": "L", "saat": None, "logo_ev": None, "logo_dep": None,
             "veri_zayif": False, "veri_kalitesi": "iyi", "piyasa": {"1": .65, "0": .2, "2": .15}, "takim_ornek": {"ev": 15, "dep": 14},
             "model": {"1": .45, "0": .27, "2": .28},
             "secimler": [{"pazar": "ÇŞ", "kural": {"secim": "X2"}, "olasilik": .5, "oran": 2.6, "deger": .3, "baslik": "ÇŞ: 0 ve 2"}]}
        s = G.surpriz_degerlendir(m)
        self.assertIsNotNone(s); self.assertEqual(s["seviye"], "yüksek"); self.assertEqual(s["oneri_cs"]["oran"], 2.6)
        m["model"] = {"1": .63, "0": .2, "2": .17}
        self.assertIsNone(G.surpriz_degerlendir(m))
        # az veri: model ortalamaya çekildiği için sahte sürpriz üretir, aday yapılmaz
        m["model"] = {"1": .45, "0": .27, "2": .28}; m["takim_ornek"] = {"ev": 6, "dep": 15}
        self.assertIsNone(G.surpriz_degerlendir(m))


def sec(pazar, p, oran, secim="x"):
    return {"baslik": f"{pazar}: {secim}", "pazar": pazar, "kural": {"pazar": pazar, "secim": secim, "cizgi": None},
            "olasilik": p, "oran": oran, "deger": round(p * oran - 1, 3), "model_harman": p}


def mac(fid, secimler):
    return {"fid": fid, "mac": f"M{fid}", "saat": None, "veri_zayif": False, "secimler": secimler}


def tablo_sat(n, k, getiri, p_kar, kolon):
    return {"n": n, "k": k, "getiri_orani": getiri, "p_kar": p_kar, "kolon": kolon}


class Yari(unittest.TestCase):
    # Bilgisayardaki gerçek sınama dosyası (veri/sinama.json) testleri etkilemesin: sınama engeli yokmuş gibi çalış.
    # Engelin kendisi test_sinama_engeli_uygulanir'da ayrıca sınanır.
    def setUp(self):
        self._eski_engel = G.sinama_engeli
        G.sinama_engeli = lambda: None

    def tearDown(self):
        G.sinama_engeli = self._eski_engel

    def test_sinama_engeli_uygulanir(self):
        G.sinama_engeli = lambda: {"izinli": set()}          # hiçbir yarı grubu güvenilir değil
        o = {x["kod"]: x for x in G.sistem_onerileri(self.gun())}
        for kod in ("iy", "2y", "yari_karma"):
            self.assertTrue(o[kod].get("yok"), kod)

    def gun(self):
        maclar = []
        for i in range(6):
            maclar.append(mac(i, [sec("1X2", .80, 1.40, "1"), sec("ÇŞ", .9, 1.15, "1X"),
                                  sec("İY Alt/Üst", .70, 1.50, "alt"), sec("İY KG", .75, 1.40, "yok"),
                                  sec("2Y Alt/Üst", .68, 1.55, "ust"), sec("Golcü Yarı", .64, 1.65, "2Y"),
                                  sec("İY/MS", .66, 1.70, "1/1")]))
        return {"maclar": maclar, "surprizler": []}

    def test_profiller_kendi_pazarlari(self):
        o = {x["kod"]: x for x in G.sistem_onerileri(self.gun())}
        for kod in ("iy", "2y", "yari_karma"):
            self.assertNotIn("yok", o[kod], kod)
            izin = G.PROFILLER[kod]["pazarlar"]
            for a in o[kod]["ayaklar"]:
                self.assertIn(a["pazar"], izin)
                self.assertGreaterEqual(a["olasilik"], .62)
                self.assertTrue(1.30 <= a["oran"] <= 2.60)
            fids = [a["fid"] for a in o[kod]["ayaklar"]]
            self.assertEqual(len(fids), len(set(fids)))
            self.assertIn("yatirim", o[kod]); self.assertIn("onerilen_k", o[kod])
        self.assertTrue(all(a["pazar"] in G.IY_PAZARLAR for a in o["iy"]["ayaklar"]))
        self.assertEqual(len(o["iy"]["ayaklar"]), 4); self.assertEqual(len(o["yari_karma"]["ayaklar"]), 5)
        self.assertTrue(all(a["pazar"] not in G.IY_PAZARLAR for a in o["2y"]["ayaklar"]))
        turler = {a["pazar"] in G.IY_PAZARLAR for a in o["yari_karma"]["ayaklar"]}
        self.assertEqual(turler, {True, False})   # karışık

    def test_profil_yok(self):
        d = {"maclar": [mac(1, [sec("1X2", .8, 1.4)]), mac(2, [sec("İY KG", .5, 1.9)])], "surprizler": []}
        o = {x["kod"]: x for x in G.sistem_onerileri(d)}
        for kod in ("iy", "2y", "yari_karma"):
            self.assertTrue(o[kod]["yok"]); self.assertIn("mesaj", o[kod])

    def test_tekil_mac(self):
        ay = [{"fid": 1}, {"fid": 2}, {"fid": 1}, {"fixture_id": 2}, {"fixture_id": 3}]
        self.assertEqual([G._ayak_fid(a) for a in G._tekil_mac(ay)], [1, 2, 3])

    def test_en_iyi_sistem(self):
        t = [tablo_sat(4, 2, .10, .50, 6), tablo_sat(4, 3, .20, .35, 4), tablo_sat(4, 4, .50, .30, 1)]
        self.assertEqual(G.en_iyi_sistem(t)["k"], 3)          # k=N hariç, getiri en yüksek
        t = [tablo_sat(4, 2, .10, .20, 6), tablo_sat(4, 3, .30, .25, 4), tablo_sat(4, 4, .50, .28, 1)]
        self.assertEqual(G.en_iyi_sistem(t)["k"], 4)          # uygun yok → p_kar en yüksek
        t = [tablo_sat(5, 2, .10, .40, 10), tablo_sat(5, 3, .10, .40, 10 - 0), tablo_sat(5, 4, .10, .40, 5)]
        self.assertEqual(G.en_iyi_sistem(t)["k"], 4)          # eşitlik → az kolon
        t = [tablo_sat(4, 2, .1, .20, 6), tablo_sat(4, 3, .2, .20, 4)]
        self.assertEqual(G.en_iyi_sistem(t)["k"], 3)

    def test_yatirim_negatif(self):
        h = G.sistem_hesapla([{"olasilik": .5, "oran": 1.8}] * 4, 3, 10)
        self.assertLess(h["getiri_orani"], 0)
        y = G.yatirim_onerisi(h, 1000)
        self.assertEqual(y["tutar"], 0)
        self.assertEqual(y["mesaj"], "Beklenen getiri negatif: oynamayın ya da en küçük tutarla oynayın")

    def test_yatirim_pozitif(self):
        h = G.sistem_hesapla([{"olasilik": .7, "oran": 1.7}] * 4, 3, 10)
        self.assertGreater(h["getiri_orani"], 0)
        y = G.yatirim_onerisi(h, 1000)
        f = min(.02, .25 * h["getiri_orani"] / (h["max_odeme"] / h["maliyet"] - 1))
        self.assertEqual(y["tutar"], round(1000 * f))
        self.assertLessEqual(y["tutar"], 20)
        self.assertAlmostEqual(y["kolon_basi"], round(y["tutar"] / h["kolon"], 2))
        self.assertEqual(G.yatirim_onerisi(h, 100000)["tutar"], 2000)   # %2 tavanı

    def canli(self):
        s_iy = [sec("İY Alt/Üst", .75, 1.45, "alt"), sec("1X2", .9, 1.3)]
        s_2y = [sec("2Y KG", .72, 1.45, "yok"), sec("İY KG", .9, 1.3)]
        return [
            {"fixture_id": 1, "mac": "A", "dakika": 20, "durum": "1H", "secimler": s_iy + s_2y},
            {"fixture_id": 2, "mac": "B", "dakika": 35, "durum": "1H", "secimler": s_iy + s_2y},
            {"fixture_id": 3, "mac": "C", "dakika": 36, "durum": "1H", "secimler": s_iy + s_2y},
            {"fixture_id": 4, "mac": "D", "dakika": 45, "durum": "HT", "secimler": s_iy + s_2y},
            {"fixture_id": 5, "mac": "E", "dakika": 55, "durum": "2H", "secimler": s_iy + s_2y},
            {"fixture_id": 6, "mac": "F", "dakika": 56, "durum": "2H", "secimler": s_iy + s_2y},
            {"fixture_id": 1, "mac": "A", "dakika": 20, "durum": "1H", "secimler": [sec("İY 1X2", .8, 1.5, "1")]},
        ]

    def test_canli_iy(self):
        r = G.canli_yari_kuponu(self.canli(), "iy")
        self.assertEqual(sorted(a["fixture_id"] for a in r["ayaklar"]), [1, 2])
        self.assertTrue(all(a["pazar"] in G.IY_PAZARLAR for a in r["ayaklar"]))
        for alan in ("yari", "ayaklar", "tablo", "onerilen_k", "mesaj"):
            self.assertIn(alan, r)
        a1 = next(a for a in r["ayaklar"] if a["fixture_id"] == 1)
        self.assertEqual(a1["pazar"], "İY 1X2")               # aynı maçta daha iyi puanlı tek ayak

    def test_canli_2y(self):
        r = G.canli_yari_kuponu(self.canli(), "2y")
        self.assertEqual(sorted(a["fixture_id"] for a in r["ayaklar"]), [4, 5])
        self.assertTrue(all(a["pazar"] in G.IKINCI_YARI_PAZARLAR for a in r["ayaklar"]))

    def test_canli_yok_ve_sinir(self):
        r = G.canli_yari_kuponu(self.canli()[2:3], "iy")
        self.assertTrue(r["yok"]); self.assertIn("mesaj", r)
        dusuk = [{"fixture_id": i, "mac": "X", "dakika": 10, "durum": "1H", "secimler": [sec("İY KG", .6, 1.8)]}
                 for i in range(5)]
        self.assertTrue(G.canli_yari_kuponu(dusuk, "iy")["yok"])
        cok = [{"fixture_id": i, "mac": "X", "dakika": 10, "durum": "1H", "secimler": [sec("İY KG", .7, 1.5)]}
               for i in range(7)]
        self.assertEqual(len(G.canli_yari_kuponu(cok, "iy")["ayaklar"]), 4)

    def test_iyms_dokuzlu_normalizasyon(self):
        etiketler = [f"{a}/{b}" for a in "1X2" for b in "1X2"]
        oranlar = [2.2, 15, 30, 4.5, 4.8, 8, 26, 15, 4.0]
        secenekler = [{"etiket": e, "olasilik": 1 / 9, "piyasa": o, "kural": {"pazar": "İY/MS", "secim": e, "cizgi": None}}
                      for e, o in zip(etiketler, oranlar)]
        a = {"oran_tablosu": [{"pazar": "İY/MS", "baslik": "İY/MS", "secenekler": secenekler}],
             "olasiliklar": {"1X2": {"1": .5, "X": .3, "2": .2}}}
        fx = {"teams": {"home": {"name": "A"}, "away": {"name": "B"}}, "fixture": {"id": 9},
              "league": {"id": 1, "name": "L"}}
        m = G.mac_ozeti(a, fx)
        self.assertEqual(len(m["secimler"]), 9)
        self.assertAlmostEqual(sum(s["olasilik"] for s in m["secimler"]), 1.0, places=2)
        ters = sum(1 / o for o in oranlar)
        self.assertAlmostEqual(m["secimler"][0]["olasilik"], round(.8 * (1 / 2.2) / ters + .2 / 9, 3), places=3)
        # Eksik grup (8 seçenek) → tek taraflı yöntem
        a["oran_tablosu"][0]["secenekler"] = secenekler[:8]
        m = G.mac_ozeti(a, fx)
        self.assertAlmostEqual(m["secimler"][0]["olasilik"], round(.5 / 9 + .5 * min(.97, 1 / (2.2 * 1.06)), 3), places=3)

    def test_golcu_yari_uclu(self):
        sec3 = [{"etiket": e, "olasilik": p, "piyasa": o, "kural": {}} for e, p, o in (("İY", .3, 3.2), ("2Y", .45, 2.1), ("Eşit", .25, 3.6))]
        a = {"oran_tablosu": [{"pazar": "Golcü Yarı", "baslik": "GY", "secenekler": sec3}],
             "olasiliklar": {"1X2": {"1": .5, "X": .3, "2": .2}}}
        fx = {"teams": {"home": {"name": "A"}, "away": {"name": "B"}}, "fixture": {"id": 9}, "league": {"id": 1}}
        m = G.mac_ozeti(a, fx)
        self.assertAlmostEqual(sum(s["olasilik"] for s in m["secimler"]), 1.0, places=2)


if __name__ == "__main__":
    unittest.main()
