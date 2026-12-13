"""API-Football (api-sports.io, v3) için ince istemci + ortak önbellek.

Ücretsiz planda günlük ~100 istek hakkı vardır; önbellek bu yüzden önemli.
Çok kullanıcılı kullanımda tek bir istemci bütün kullanıcılara hizmet eder:
- aynı veri önbellekteyse API'ye gidilmez;
- aynı veriyi aynı anda isteyen kullanıcılar için API'ye TEK çağrı yapılır, ötekiler onun sonucunu bekler;
- önbellek boyutu sınırlıdır (eski kayıtlar atılır), sunucu belleği şişmez.
"""
from __future__ import annotations

import threading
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
        self.istek_sayisi = 0                     # bu süreçte API'ye giden gerçek çağrı sayısı
        self.onbellekten = 0                      # önbellekten karşılanan istek sayısı
        self._kilit = threading.Lock()
        self._anahtar_kilitleri: dict[tuple, threading.Lock] = {}

    ONBELLEK_SINIRI = 4000                        # bu kadar kayıt aşılınca en eskiler atılır
    EN_UZUN_TTL = 8 * 86400                       # bundan eski kayıt hiçbir çağrıya yaramaz

    def _taze(self, k: tuple, ttl: int):
        v = self._cache.get(k)
        if v is not None and time.time() - v[0] < ttl:
            return v
        return None

    def _anahtar_kilidi(self, k: tuple) -> threading.Lock:
        with self._kilit:
            lk = self._anahtar_kilitleri.get(k)
            if lk is None:
                lk = self._anahtar_kilitleri[k] = threading.Lock()
            return lk

    def _sakla(self, k: tuple, veri):
        with self._kilit:
            self._cache[k] = (time.time(), veri)
            if len(self._cache) > self.ONBELLEK_SINIRI:
                simdi = time.time()
                for x in [x for x, (t, _) in self._cache.items() if simdi - t > self.EN_UZUN_TTL]:
                    self._cache.pop(x, None)
                if len(self._cache) > self.ONBELLEK_SINIRI:      # hâlâ fazlaysa en eski %20'yi at
                    eskiler = sorted(self._cache, key=lambda x: self._cache[x][0])
                    for x in eskiler[: len(eskiler) // 5]:
                        self._cache.pop(x, None)
                for x in [x for x in self._anahtar_kilitleri if x not in self._cache and not self._anahtar_kilitleri[x].locked()]:
                    self._anahtar_kilitleri.pop(x, None)

    def get(self, yol: str, ttl: int = 60, **params):
        k = (yol, tuple(sorted(params.items())))
        v = self._taze(k, ttl)
        if v is not None:
            self.onbellekten += 1
            return v[1]
        with self._anahtar_kilidi(k):             # aynı anda gelen aynı istekler sıraya girer
            v = self._taze(k, ttl)
            if v is not None:                      # bekleyen istek, öncekinin getirdiğini kullanır
                self.onbellekten += 1
                return v[1]
            return self._getir(yol, k, params)

    def _getir(self, yol: str, k: tuple, params: dict):
        self.istek_sayisi += 1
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
        self._sakla(k, sonuc)
        return sonuc

    def get_sayfali(self, yol: str, ttl: int = 3600, en_fazla_sayfa: int = 4, **params) -> list:
        """Sayfalı uç noktalar için (ör. /players): tüm sayfaları birleştirir."""
        k = ("sayfali", yol, tuple(sorted(params.items())))
        v = self._taze(k, ttl)
        if v is not None:
            self.onbellekten += 1
            return v[1]
        with self._anahtar_kilidi(k):
            v = self._taze(k, ttl)
            if v is not None:
                self.onbellekten += 1
                return v[1]
            return self._sayfali_getir(yol, k, en_fazla_sayfa, params)

    def _sayfali_getir(self, yol: str, k: tuple, en_fazla_sayfa: int, params: dict) -> list:
        tum, sayfa = [], 1
        while sayfa <= en_fazla_sayfa:
            self.istek_sayisi += 1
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
        self._sakla(k, tum)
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
