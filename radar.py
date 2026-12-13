"""Sinyal radarı: tüm canlı maçları arka planda sürekli tarar (az API isteğiyle).

Tarayıcı her 10 sn'de sonucu sorar; API'ye ise en fazla TARAMA_SN'de bir gidilir.
Kimse ekrana bakmıyorsa (2 dk boyunca istek yoksa) tarama durur, kota harcanmaz.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import analyzer

ONEMLI_LIGLER = {203, 204, 39, 40, 140, 135, 78, 61, 2, 3, 848, 88, 94, 144, 179, 197, 218, 207, 119, 113, 103}
MAX_MAC = 40
TARAMA_SN = 30
BOSTA_DUR_SN = 120


class Radar:
    def __init__(self, api):
        self.api = api
        self._tarama_kilidi = threading.Lock()
        self._son: dict[int, tuple[float, dict]] = {}     # lig -> (zaman, sonuç)
        self._istek: dict[int, float] = {}                # lig -> son tarayıcı isteği
        self._calisiyor = True
        threading.Thread(target=self._dongu, daemon=True).start()

    def durdur(self):
        self._calisiyor = False

    def tara(self, lig: int | None = None) -> dict:
        anahtar = lig or 0
        self._istek[anahtar] = time.time()
        if anahtar not in self._son:                        # ilk istek: hemen tara
            self._guncelle(anahtar)
        z, sonuc = self._son.get(anahtar, (time.time(), {"maclar": [], "taranan": 0}))
        return {**sonuc, "yas_sn": int(time.time() - z), "tarama_sn": TARAMA_SN}

    def _dongu(self):
        while self._calisiyor:
            simdi = time.time()
            for anahtar, son_istek in list(self._istek.items()):
                if simdi - son_istek > BOSTA_DUR_SN:
                    continue
                if simdi - self._son.get(anahtar, (0, None))[0] >= TARAMA_SN:
                    try:
                        self._guncelle(anahtar)
                    except Exception:
                        pass
            time.sleep(2)

    def _guncelle(self, anahtar: int):
        with self._tarama_kilidi:
            if time.time() - self._son.get(anahtar, (0, None))[0] < 5:
                return
            sonuc = self._tara(anahtar or None)
            self._son[anahtar] = (time.time(), sonuc)

    def _tara(self, lig: int | None) -> dict:
        canli = self.api.canli_maclar(lig)
        canli.sort(key=lambda f: (f["league"]["id"] not in ONEMLI_LIGLER, f["league"]["name"]))
        canli = canli[:MAX_MAC]
        ids = [f["fixture"]["id"] for f in canli]
        detay = self.api.maclar_detay(ids)
        oranlar = self.api.tum_canli_oranlar()

        def ist(f):            # takım istatistikleri (6 saat önbellekte kalır)
            for t in ("home", "away"):
                try:
                    self.api.takim_istatistik(f["league"]["id"], f["league"]["season"], f["teams"][t]["id"])
                except Exception:
                    pass
        with ThreadPoolExecutor(max_workers=6) as ex:
            list(ex.map(ist, canli))

        maclar = []
        for f in canli:
            fid = f["fixture"]["id"]
            try:
                a = analyzer.mac_analizi(self.api, fid, fx=detay.get(fid, f), hazir_oranlar=oranlar.get(fid, []))
            except Exception:
                continue
            sg = [x for x in a.get("sinyaller", []) if x["seviye"] in ("yesil", "sari")]
            c = a.get("canli") or {}
            maclar.append({
                "fixture_id": fid, "mac": a["mac"], "lig": a["lig"], "skor": c.get("skor"), "dakika": c.get("dakika"),
                "ek": (a.get("saat") or {}).get("ek"), "durum": a.get("durum"), "logo": a.get("logo"),
                "veri_zayif": a.get("veri_zayif"),
                "korner_sayi": None if (a.get("korner") or {}).get("veri_yok") or (a.get("korner") or {}).get("ev") is None
                               else [a["korner"]["ev"], a["korner"]["dep"]],
                "olaylar": a.get("olay_listesi") or [],
                "yesil": [x for x in sg if x["seviye"] == "yesil"],
                "yakin": [x for x in sg if x.get("yakin")],
                "sari_sayisi": sum(1 for x in sg if x["seviye"] == "sari"),
                "liste": liste_ozeti(a),
                "secimler_yari": yari_secimleri(a, detay.get(fid, f)),
            })
        try:
            import kupon
            kupon.otomatik_kaydet(maclar)
        except Exception:
            pass
        return {"zaman": time.strftime("%H:%M:%S"), "taranan": len(maclar), "maclar": maclar,
                "kalan": self.api.kalan_istek}


def liste_ozeti(a: dict) -> dict:
    """Maç listesi sütunları: 1·0·2 olasılık + oran, ana gol çizgisi Alt/Üst, İY gol."""
    x = (a.get("olasiliklar") or {}).get("1X2") or {}
    ms = {"1": {"p": x.get("1")}, "0": {"p": x.get("X")}, "2": {"p": x.get("2")}}
    ana = None
    for g in a.get("oran_tablosu") or []:
        if g.get("pazar") == "1X2":
            for o in g["secenekler"]:
                if o["etiket"] in ms:
                    ms[o["etiket"]] = {"p": round(o["olasilik"], 3), "oran": o.get("piyasa")}
        elif g.get("pazar") == "Alt/Üst":
            sec = {o["etiket"]: o for o in g["secenekler"]}
            if "Alt" in sec and "Üst" in sec:
                fark = abs(sec["Üst"]["olasilik"] - 0.5) - (0.2 if sec["Üst"].get("piyasa") else 0)
                if ana is None or fark < ana[0]:
                    ana = (fark, {"cizgi": g.get("cizgi"),
                                  "alt": {"p": round(sec["Alt"]["olasilik"], 3), "oran": sec["Alt"].get("piyasa")},
                                  "ust": {"p": round(sec["Üst"]["olasilik"], 3), "oran": sec["Üst"].get("piyasa")}})
    iy = a.get("ilk_yari") or {}
    return {"ms": ms, "au": ana[1] if ana else None,
            "iy_gol": iy.get("p_ek_gol") if iy.get("gol_oldu") else iy.get("p_gol"),
            "lig_logo": (a.get("logo") or {}).get("lig")}


def yari_secimleri(a: dict, fx: dict) -> list[dict]:
    """Canlı yarı kuponu için: ilk yarı / ikinci yarı pazarlarındaki oranlı seçimler."""
    try:
        import gunluk
        oz = gunluk.mac_ozeti(a, fx)
    except Exception:
        return []
    yari = gunluk.IY_PAZARLAR | gunluk.IKINCI_YARI_PAZARLAR | gunluk.YARI_EK_PAZARLAR
    return [x for x in oz.get("secimler", []) if x.get("pazar") in yari]
