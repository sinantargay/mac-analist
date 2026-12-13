"""API-Football (api-sports.io, v3) için ince istemci + basit önbellek.

Ücretsiz planda günlük ~100 istek hakkı vardır; önbellek bu yüzden önemli.
"""
from __future__ import annotations

import time
import requests

import config

BASE = "https://v3.football.api-sports.io"


class APIHatasi(RuntimeError):
    pass


class APIFootball:
    def __init__(self, key: str | None = None):
        self.key = (key or config.API_FOOTBALL_KEY or "").strip()
        if not self.key:
            raise APIHatasi("API-Football anahtarı girilmemiş. ⚙ Ayarlar'dan ekleyin.")
        self.s = requests.Session()
        self.s.headers["x-apisports-key"] = self.key
        self._cache: dict[tuple, tuple[float, object]] = {}
        self.kalan_istek: str | None = None

    def get(self, yol: str, ttl: int = 60, **params):
        k = (yol, tuple(sorted(params.items())))
        if k in self._cache and time.time() - self._cache[k][0] < ttl:
            return self._cache[k][1]
        r = self.s.get(f"{BASE}/{yol}", params=params, timeout=20)
        r.raise_for_status()
        self.kalan_istek = r.headers.get("x-ratelimit-requests-remaining")
        data = r.json()
        hatalar = data.get("errors")
        if hatalar:
            metin = str(hatalar)
            if "token" in metin or "key" in metin.lower():
                metin = "API-Football anahtarı geçersiz ya da eksik. ⚙ Ayarlar'dan kontrol edin. (" + metin + ")"
            raise APIHatasi(metin)
        sonuc = data.get("response", [])
        self._cache[k] = (time.time(), sonuc)
        return sonuc

    def get_sayfali(self, yol: str, ttl: int = 3600, en_fazla_sayfa: int = 4, **params) -> list:
        """Sayfalı uç noktalar için (ör. /players): tüm sayfaları birleştirir."""
        k = ("sayfali", yol, tuple(sorted(params.items())))
        if k in self._cache and time.time() - self._cache[k][0] < ttl:
            return self._cache[k][1]
        tum, sayfa = [], 1
        while sayfa <= en_fazla_sayfa:
            r = self.s.get(f"{BASE}/{yol}", params={**params, "page": sayfa}, timeout=20)
            r.raise_for_status()
            self.kalan_istek = r.headers.get("x-ratelimit-requests-remaining")
            data = r.json()
            if data.get("errors"):
                raise APIHatasi(str(data["errors"]))
            tum += data.get("response", [])
            toplam = (data.get("paging") or {}).get("total") or 1
            if sayfa >= toplam:
                break
            sayfa += 1
        self._cache[k] = (time.time(), tum)
        return tum

    def takim_oyunculari(self, takim_id: int, sezon: int) -> list:
        return self.get_sayfali("players", ttl=12 * 3600, team=takim_id, season=sezon)

    # --------------------------------------------------------------- uç noktalar
    def durum(self):
        """Hesap bilgisi; istek hakkı harcamaz."""
        return self.get("status", ttl=0)

    def canli_maclar(self, lig_id: int | None = None):
        tum = self.get("fixtures", ttl=12, live="all")
        if lig_id is None:
            return tum
        return [f for f in tum if f["league"]["id"] == int(lig_id)]

    def mac(self, fixture_id: int):
        """Tek çağrıda olaylar, istatistikler ve kadrolar da gelir."""
        r = self.get("fixtures", ttl=12, id=fixture_id)
        if not r:
            raise APIHatasi(f"Maç bulunamadı: {fixture_id}")
        return r[0]

    def maclar_detay(self, fixture_ids: list[int]) -> dict[int, dict]:
        """20'şerli gruplar halinde olaylar+istatistiklerle birlikte maç detayı (az istek)."""
        sonuc: dict[int, dict] = {}
        for i in range(0, len(fixture_ids), 20):
            grup = fixture_ids[i:i + 20]
            try:
                for f in self.get("fixtures", ttl=12, ids="-".join(map(str, grup))):
                    sonuc[f["fixture"]["id"]] = f
            except Exception:
                for fid in grup:               # 'ids' desteklenmezse tek tek
                    try:
                        sonuc[fid] = self.mac(fid)
                    except Exception:
                        pass
        return sonuc

    def tum_canli_oranlar(self) -> dict[int, list]:
        """Tüm canlı maçların oranları tek çağrıda: fixture_id -> [kayıt]."""
        try:
            r = self.get("odds/live", ttl=12)
        except Exception:
            return {}
        return {e["fixture"]["id"]: [e] for e in r if e.get("fixture")}

    def gunun_maclari(self, tarih: str, lig_id: int | None = None, sezon: int | None = None):
        p = {"date": tarih, "timezone": "Europe/Istanbul"}
        if lig_id:
            p["league"] = lig_id
            if sezon:
                p["season"] = sezon
        return self.get("fixtures", ttl=600, **p)

    def takim_ara(self, isim: str):
        return self.get("teams", ttl=86400, search=isim)

    def takimin_maclari(self, takim_id: int, sonraki: int = 3):
        return self.get("fixtures", ttl=600, team=takim_id, next=sonraki, timezone="Europe/Istanbul")

    def takim_istatistik(self, lig_id: int, sezon: int, takim_id: int, tarih: str | None = None):
        """tarih verilirse (YYYY-MM-DD) yalnızca o güne kadar oynanan maçların istatistiği (geriye dönük sınama için)."""
        if tarih:
            return self.get("teams/statistics", ttl=7 * 86400, league=lig_id, season=sezon, team=takim_id, date=tarih)
        return self.get("teams/statistics", ttl=21600, league=lig_id, season=sezon, team=takim_id)

    def oranlar(self, fixture_id: int):
        return self.get("odds", ttl=900, fixture=fixture_id)

    def canli_oranlar(self, fixture_id: int):
        return self.get("odds/live", ttl=12, fixture=fixture_id)
