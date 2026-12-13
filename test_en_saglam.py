"""Günün en sağlam seçimleri: lig başına bir maç, eşikler, kontrol kapısı, özet olasılıklar."""
import tempfile
import unittest
from unittest import mock

import gunluk as GN


def _mac(fid, lig, secimler, saat="2099-01-01T20:00:00+03:00"):
    return {"fid": fid, "mac": f"E{fid} - D{fid}", "lig": f"L{lig}", "lig_id": lig, "saat": saat, "veri_zayif": False, "secimler": secimler}


def _s(baslik, pazar, oran, p, secim="Üst"):
    return {"baslik": baslik, "pazar": pazar, "oran": oran, "olasilik": p, "deger": p * oran - 1,
            "kural": {"pazar": pazar, "secim": secim, "cizgi": 1.5 if pazar == "Alt/Üst" else None}}


class Api:
    def mac(self, fid):
        return {"fixture": {"id": fid}}


class EnSaglam(unittest.TestCase):
    def test_secim(self):
        veri = {"maclar": [
            _mac(1, 39, [_s("1.5 Alt/Üst: Üst", "Alt/Üst", 1.12, 0.88), _s("Maç Sonucu: 1", "1X2", 1.30, 0.70, "1")]),
            _mac(2, 39, [_s("1.5 Alt/Üst: Üst", "Alt/Üst", 1.15, 0.86)]),                     # aynı lig → alınmaz
            _mac(3, 140, [_s("1.5 Alt/Üst: Üst", "Alt/Üst", 1.15, 0.84)]),                    # yağış → elenir
            _mac(4, 78, [_s("Çifte Şans: 1 ve 0", "ÇŞ", 1.05, 0.93, "1X")]),                    # oran < 1.10
            _mac(5, 61, [_s("Çifte Şans: 1 ve 0", "ÇŞ", 1.17, 0.82, "1X")]),
            _mac(6, 135, [_s("3.5 Alt/Üst: Alt", "Alt/Üst", 1.2, 0.80, "Alt")], saat="2000-01-01T20:00:00+03:00"),  # başlamış
        ]}

        def kontrol(api, fx, zorla=False):
            return {"bayraklar": ["yogun_yagis"] if fx["fixture"]["id"] == 3 else [], "tamamlanma": "5/5"}
        import yayin
        with mock.patch.object(GN, "yukle", return_value=veri), mock.patch("on_kontrol.uret", side_effect=kontrol), \
             mock.patch.object(yayin, "DOSYA", tempfile.mktemp(suffix=".json")):
            GN._SAGLAM_ONB.clear()
            r = GN.en_saglam(Api(), "2099-01-01", n=10)
        self.assertEqual([x["fixture_id"] for x in r["secimler"]], [1, 5])
        self.assertEqual(r["elenen"][0]["mac"], "E3 - D3")
        self.assertAlmostEqual(r["ozet"]["p_hepsi"], round(0.88 * 0.82, 3))
        self.assertAlmostEqual(r["ozet"]["toplam_oran"], round(1.12 * 1.17, 2))


if __name__ == "__main__":
    unittest.main()
