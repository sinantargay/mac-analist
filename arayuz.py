"""Tarayıcı arayüzü. Çalıştırma: python arayuz.py  (ya da BASLAT.bat'a çift tıklayın)
Ek paket gerekmez; http://localhost:8765 adresinde açılır."""
from __future__ import annotations

import hmac
import json
import os
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import analyzer
import config
import pazarlama
import tunel
import uyelik
from api_football import APIFootball

PORT = int(os.getenv("PORT", "8765"))          # barındırma servisleri portu PORT ile verir
SURUM = "2026.12.25-1"
KLASOR = Path(__file__).parent
HTML = KLASOR / "arayuz.html"
STATIK = {  # yol -> (dosya, içerik türü)
    "/icon.png": ("icon.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/manifest.json": ("manifest.json", "application/manifest+json"),
    "/rapor": ("rapor.html", "text/html; charset=utf-8"),
    "/toto": ("toto.html", "text/html; charset=utf-8"),
    "/gunluk": ("gunluk.html", "text/html; charset=utf-8"),
    "/sampiyonlar": ("sampiyonlar.html", "text/html; charset=utf-8"),
    "/giris": ("giris.html", "text/html; charset=utf-8"),
    "/uye.js": ("uye.js", "text/javascript; charset=utf-8"),
    "/tanitim": ("tanitim.html", "text/html; charset=utf-8"),
    "/yonetim": ("yonetim.html", "text/html; charset=utf-8"),
    "/hesabim": ("hesabim.html", "text/html; charset=utf-8"),
    "/reklam.js": ("reklam.js", "text/javascript; charset=utf-8"),
    "/yonetim/video": ("video.html", "text/html; charset=utf-8"),
}
GOVDE_SINIRI = 15 * 1024 * 1024                # çok kullanıcılı modda en büyük istek gövdesi (resim yükleme dahil)

_toto_yenileniyor = threading.Event()


def toto_arkaplan_yenile(zorla: bool = False):
    """Toto olasılıklarını arka planda tazeler (canlı maç varken 2 dk, yoksa 15 dk)."""
    import toto_program as TP
    import time as _t
    if _toto_yenileniyor.is_set():
        return
    d = TP.yukle()
    canli = any(m.get("durum") in TP.CANLI for m in d.get("maclar", []))
    sure = 120 if canli else 900
    resmi_vakti = _t.time() - d.get("resmi_kontrol", 0) > (600 if canli else 1800)
    if not zorla and not resmi_vakti and _t.time() - d.get("guncelleme", 0) < sure:
        return

    def is_():
        _toto_yenileniyor.set()
        try:
            if resmi_vakti or zorla:
                try:                                   # yeni hafta / resmi sonuçlar
                    TP.resmi_uygula(api() if config.API_FOOTBALL_KEY else None, TP.resmi_program())
                except Exception as e:
                    print("Spor Toto resmi veri alınamadı:", e)
                    with TP.KILIT:
                        x = TP.yukle(); x["resmi_kontrol"] = _t.time(); x["resmi_hata"] = str(e)[:160]; TP.kaydet(x)
            if config.API_FOOTBALL_KEY:
                TP.guncelle(api(), zorla=True)
        except Exception:
            traceback.print_exc()
        finally:
            _toto_yenileniyor.clear()
    threading.Thread(target=is_, daemon=True).start()


def yerel_ip() -> str:
    """Bilgisayarın ev ağındaki adresi (telefondan bağlanmak için). Dışarı veri göndermez."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()

_api = None
_ajan = None
_kilit = threading.Lock()


def api():
    global _api
    if _api is None:
        _api = APIFootball()
    return _api


def _api_sayac() -> dict:
    return {"cagri": _api.istek_sayisi, "onbellekten": _api.onbellekten, "kalan": _api.kalan_istek} if _api else {}


uyelik.API_KALAN = lambda: _api.kalan_istek if _api else None          # bonus üyeleri kota azalınca durur
pazarlama.API_SAYAC = _api_sayac
pazarlama.ADRES = lambda: tunel.durum().get("adres") or os.getenv("SITE_ADRESI")


def ajan():
    global _ajan
    if _ajan is None:
        from agent import Ajan
        _ajan = Ajan()
    return _ajan


_yerel = None
_radar = None


def radar():
    global _radar
    if _radar is None or _radar.api is not api():
        from radar import Radar
        if _radar is not None:
            _radar.durdur()
        _radar = Radar(api())
    return _radar


def yerel():
    global _yerel
    if _yerel is None or _yerel.api is not api():
        from yerel_sohbet import YerelAnalist
        _yerel = YerelAnalist(api())
    return _yerel


def maskele(k: str) -> str:
    return (k[:4] + "…" + k[-4:]) if len(k) > 10 else ("" if not k else "…")


def api_test() -> dict:
    """Anahtarı dener; hesap bilgisini döndürür."""
    try:
        d = api().durum()
        hesap = d.get("account", {}) if isinstance(d, dict) else {}
        abone = d.get("subscription", {}) if isinstance(d, dict) else {}
        istek = d.get("requests", {}) if isinstance(d, dict) else {}
        return {"ok": True, "mesaj": f"Bağlantı başarılı ✓  Hesap: {hesap.get('firstname', '')} {hesap.get('lastname', '')} · "
                                      f"Plan: {abone.get('plan', '?')} · Bugün kullanılan: {istek.get('current', '?')}/{istek.get('limit_day', '?')}"}
    except Exception as e:
        return {"ok": False, "mesaj": str(e)}


def og_etiketleri(site: str) -> str:
    """Bağlantı paylaşılınca çıkan önizleme kartı (Open Graph / Twitter). Kazanç vaadi içermez."""
    from html import escape
    baslik = "Maç Analist · Olasılık temelli futbol analizi"
    aciklama = ("Her maç için gol, korner, kart ve sonuç olasılıkları; piyasa oranıyla karşılaştırma "
                "ve herkese açık karne. Yeni üyeye ücretsiz analiz. 18+")
    resim = (site + "/icon-192.png") if site else "/icon-192.png"
    adres = (site + "/tanitim") if site else "/tanitim"
    e = lambda x: escape(x, quote=True)
    return (f'<meta property="og:type" content="website">\n'
            f'<meta property="og:site_name" content="Maç Analist">\n'
            f'<meta property="og:title" content="{e(baslik)}">\n'
            f'<meta property="og:description" content="{e(aciklama)}">\n'
            f'<meta property="og:url" content="{e(adres)}">\n'
            f'<meta property="og:image" content="{e(resim)}">\n'
            f'<meta name="twitter:card" content="summary">\n'
            f'<meta name="twitter:title" content="{e(baslik)}">\n'
            f'<meta name="twitter:description" content="{e(aciklama)}">\n'
            f'<meta name="twitter:image" content="{e(resim)}">\n')


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, veri, kod=200):
        b = json.dumps(veri, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _yerel_mi(self) -> bool:
        return self.client_address[0] in ("127.0.0.1", "::1")

    def _govde_oku(self):
        """Gövdeyi isteğin başında bir kez okur. Okunmadan reddedilen istekte Windows bağlantıyı
        sıfırlar ve istemci yanıtı alamaz (WinError 10053); bu yüzden kapıdan önce okunur."""
        n = int(self.headers.get("Content-Length", 0) or 0)
        if self._korumali() and n > GOVDE_SINIRI:
            self._ham_govde = False                    # çok büyük: okunmaz, bağlantı kapanır
            self.close_connection = True
            return
        self._ham_govde = self.rfile.read(n) if n > 0 else b""

    def _govde(self) -> dict:
        if "_ham_govde" not in self.__dict__:
            self._govde_oku()
        if self._ham_govde is False:
            raise ValueError("İstek çok büyük.")
        return json.loads(self._ham_govde or b"{}")

    # ---------------------------------------------------------- üyelik (çok kullanıcılı mod)
    UZAK_BASLIKLAR = ("CF-Connecting-IP", "Cf-Ray", "X-Forwarded-For", "Forwarded")

    def _uzaktan(self) -> bool:
        """İstek internetten mi geldi (Cloudflare tüneli ya da başka bir vekil üzerinden)?
        Tünel bağlantısı bilgisayarın içinden (127.0.0.1) geldiği için adres yetmez; Cloudflare'in eklediği
        ve dışarıdan silinemeyen başlıklara bakılır. Bilgisayardan doğrudan açılan sayfada bu başlıklar olmaz."""
        return any(self.headers.get(b) for b in self.UZAK_BASLIKLAR)

    def _korumali(self) -> bool:
        return uyelik.cok_kullanici() or self._uzaktan()

    def _istemci_ip(self) -> str:
        cf = (self.headers.get("CF-Connecting-IP") or "").strip()
        if cf and self._yerel_mi():                         # tünelden: gerçek ziyaretçi adresi
            return cf
        if os.getenv("PROXY_ARKASINDA", "0") == "1":      # yalnız güvenilir ters vekil (nginx, Render…) arkasında
            ileri = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if ileri:
                return ileri
        return self.client_address[0]

    def _belirtec(self) -> str | None:
        from http.cookies import SimpleCookie
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "")
        except Exception:
            return None
        m = c.get(uyelik.CEREZ_ADI)
        return m.value if m else None

    def _kullanici(self):
        if not hasattr(self, "_k_onbellek"):
            b = self._belirtec()
            self._k_onbellek = uyelik.oturum_kullanici(b) if b else None
        return self._k_onbellek

    def _yonetici(self) -> bool:
        k = self._kullanici()
        return bool(k) and k.get("rol") == "yonetici"

    def _cerez_yaz(self, belirtec: str | None) -> str:
        ek = "; Secure" if (uyelik.GUVENLI_CEREZ or self._uzaktan()) else ""      # tünel https'dir
        if belirtec is None:
            return f"{uyelik.CEREZ_ADI}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax{ek}"
        return f"{uyelik.CEREZ_ADI}={belirtec}; Path=/; Max-Age={uyelik.OTURUM_SURESI}; HttpOnly; SameSite=Lax{ek}"

    def _json_cerezli(self, veri, belirtec: str | None, kod=200):
        b = json.dumps(veri, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Set-Cookie", self._cerez_yaz(belirtec))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _kapi(self, yontem: str, yol: str, q: dict) -> bool:
        """True = istek durduruldu (cevap gönderildi)."""
        karar = uyelik.erisim_karari(yontem, yol, q, self._kullanici(), self._korumali())
        if karar is None and self._korumali():
            karar = uyelik.deneme_karari(yol, q, self._kullanici())        # ücretsiz deneme: maç başına hak
        if karar is None:
            return False
        kod, mesaj = karar
        if kod == 401 and not yol.startswith("/api/"):
            self.send_response(302)
            self.send_header("Location", "/tanitim" if yol == "/" else "/giris")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        if kod == 403 and (yol == "/yonetim" or yol.startswith("/yonetim/")):
            self.send_response(302)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        self._json({"hata": mesaj, "ok": False, "mesaj": mesaj, "cevap": mesaj,
                    "giris_gerekli": kod == 401, "abonelik_gerekli": kod == 402}, kod)
        return True

    def _uye_post(self, yol: str) -> bool:
        if not yol.startswith("/api/uye/"):
            return False
        g = self._govde()
        try:
            if yol == "/api/uye/kayit":
                # bilgisayarın kendisinden yapılan ilk kayıt yönetici olur; internetten gelen kayıt asla
                # sunucuda (bilgisayar yokken) ilk yönetici, kurulumda belirlenen gizli KURULUM_KODU ile kaydolan kişidir
                kod = os.environ.get("KURULUM_KODU", "")
                kod_ok = len(kod) >= 16 and hmac.compare_digest(str(g.get("kurulum_kodu") or ""), kod)
                uyelik.kayit_ol(g.get("eposta", ""), g.get("sifre", ""),
                                ilk_yonetici=(self._yerel_mi() and not self._uzaktan()) or kod_ok,
                                ip=self._istemci_ip(), davet=(g.get("davet") or None),
                                yas_onay=bool(g.get("yas_onay")), pazarlama_izni=bool(g.get("pazarlama_izni")))
                b = uyelik.giris(g.get("eposta", ""), g.get("sifre", ""), self._istemci_ip())
                self._json_cerezli({"ok": True}, b)
            elif yol == "/api/uye/giris":
                b = uyelik.giris(g.get("eposta", ""), g.get("sifre", ""), self._istemci_ip())
                self._json_cerezli({"ok": True}, b)
            elif yol == "/api/uye/cikis":
                uyelik.cikis(self._belirtec())
                self._json_cerezli({"ok": True}, None)
            elif yol in ("/api/uye/profil", "/api/uye/sifre", "/api/uye/oturumlar", "/api/uye/hesap_kapat"):
                k = self._kullanici()
                if not k:
                    self._json({"ok": False, "mesaj": "Devam etmek için giriş yapın.", "giris_gerekli": True}, 401)
                elif yol == "/api/uye/profil":
                    self._json({"ok": True, "mesaj": "Profiliniz kaydedildi.",
                                "profil": uyelik.profil_guncelle(k["id"], g.get("profil") or {})})
                elif yol == "/api/uye/sifre":
                    b = uyelik.sifre_degistir(k["id"], g.get("eski", ""), g.get("yeni", ""))
                    self._json_cerezli({"ok": True, "mesaj": "Şifreniz değişti; diğer cihazlardaki oturumlar kapatıldı."}, b)
                elif yol == "/api/uye/oturumlar":
                    n = uyelik.diger_oturumlari_kapat(k["id"], self._belirtec())
                    self._json({"ok": True, "mesaj": f"{n} oturum kapatıldı." if n else "Başka açık oturum yok."})
                else:
                    uyelik.hesap_kapat(k["id"], g.get("sifre", ""))
                    self._json_cerezli({"ok": True, "mesaj": "Hesabınız kapatıldı ve kişisel bilgileriniz silindi."}, None)
            else:
                self._json({"ok": False, "mesaj": "bulunamadı"}, 404)
        except uyelik.UyelikHatasi as e:
            self._json({"ok": False, "mesaj": str(e)}, 400)
        return True

    def _yonetim_ozet(self) -> dict:
        from datetime import datetime as _dt
        gun = pazarlama.yukle() or pazarlama.uret(davet=pazarlama.yonetici_davet_kodu())
        with uyelik._kilit:
            rs = uyelik.db().execute(
                "SELECT k.id, k.eposta, k.rol, k.olusturma, k.aktif, d.eposta davet_eden, p.ad_soyad, p.telefon, "
                "p.pazarlama_izni FROM kullanici k LEFT JOIN kullanici d ON d.id = k.davet_eden "
                "LEFT JOIN profil p ON p.kullanici_id = k.id ORDER BY k.id DESC LIMIT 300").fetchall()
        uyeler = []
        for r in rs:
            ab = uyelik.aktif_abonelik(r["id"])
            dn = uyelik.deneme(r["id"])
            durum = ("yönetici" if r["rol"] == "yonetici" else
                     f"{ab['plan_ad']} → {ab['bitis_metin']}" if ab else "abonelik yok")
            if not r["aktif"]:
                durum = "kapatıldı"
            uyeler.append({"eposta": r["eposta"], "kayit": _dt.fromtimestamp(r["olusturma"]).strftime("%d.%m.%Y"),
                           "durum": durum, "davet_eden": r["davet_eden"], "ad_soyad": r["ad_soyad"] or "",
                           "telefon": r["telefon"] or "", "izin": "evet" if r["pazarlama_izni"] else "hayır",
                           "deneme": (f"{dn['kalan_analiz']}/{dn['toplam_analiz']} analiz · "
                                      + ("aktif" if dn["aktif"] else "bitti")) if dn else "–"})
        kod = pazarlama.yonetici_davet_kodu()
        return {"rapor": pazarlama.rapor(), "gun": gun, "uyeler": uyeler, "planlar": uyelik.plan_listesi(),
                "davet_kodu": kod, "link": pazarlama._link(kod)}

    def _site_adresi(self) -> str:
        """Paylaşım önizlemesi için sitenin dışarıdan görünen adresi (SITE_ADRESI ya da gelen isteğin adresi)."""
        s = os.getenv("SITE_ADRESI", "").strip().rstrip("/")
        if s:
            return s
        h = (self.headers.get("Host") or "").strip().lower()
        if not h or not all(c.isalnum() or c in ".-:" for c in h):
            return ""
        return ("https://" if self._uzaktan() else "http://") + h

    def _gonder_dosya(self, dosya: str, tur: str):
        b = (KLASOR / dosya).read_bytes()
        korumali = self._korumali()
        if korumali and tur.startswith("text/html") and dosya not in ("giris.html", "tanitim.html"):
            b = b.replace(b"</head>", b'<script src="/uye.js" defer></script>\n</head>', 1)
        if dosya in ("giris.html", "tanitim.html"):                # WhatsApp/X/Telegram bağlantı önizlemesi
            b = b.replace(b"</head>", og_etiketleri(self._site_adresi()).encode("utf-8") + b"</head>", 1)
        self.send_response(200)
        self.send_header("Content-Type", tur)
        if korumali:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            if tur.startswith("text/html"):
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.__dict__.pop("_k_onbellek", None)          # kullanıcı her istekte yeniden okunur
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if self._kapi("GET", u.path, q):
                return
            if u.path == "/" or u.path in STATIK:
                dosya, tur = STATIK.get(u.path, ("arayuz.html", "text/html; charset=utf-8"))
                self._gonder_dosya(dosya, tur)
            elif u.path == "/api/uye/ben":
                self._json(uyelik.ben(self._kullanici(), self._korumali()))
            elif u.path == "/api/tunel/nabiz":
                self._json({"kimlik": tunel.NABIZ})
            elif u.path == "/api/tunel":
                self._json({**tunel.durum(), "kurulu": bool(tunel.arac_yolu()),
                            "yonetici_var": self._yonetici() or bool(uyelik.db().execute(
                                "SELECT 1 FROM kullanici WHERE rol = 'yonetici' LIMIT 1").fetchone())})
            elif u.path == "/api/uye/profil":
                k = self._kullanici()
                if not k:
                    self._json({"hata": "Devam etmek için giriş yapın.", "giris_gerekli": True}, 401)
                else:
                    self._json(uyelik.hesap_ozeti(k))
            elif u.path == "/api/uye/planlar":
                self._json({"planlar": uyelik.plan_listesi(), "odeme_hazir": False,
                            "iletisim": os.getenv("ILETISIM", "").strip() or None})
            elif u.path == "/api/tanitim":
                self._json({"vitrin": pazarlama.vitrin(), "planlar": uyelik.plan_listesi(), "bonus": uyelik.bonus_ayar(),
                            "iletisim": os.getenv("ILETISIM", "").strip() or None})
            elif u.path == "/api/reklam":
                self._json({"kartlar": pazarlama.reklam_kartlari()})
            elif u.path == "/api/yonetim/ozet":
                self._json(self._yonetim_ozet())
            elif u.path == "/api/yonetim/rakip":
                import rakip
                self._json(rakip.rapor())
            elif u.path == "/api/yonetim/yari":            # ⏱️ yarı payı sınaması (İY/2Y)
                import yari_sinama
                self._json(yari_sinama.rapor())
            elif u.path == "/api/yonetim/kesif":           # 🧪 sürpriz avcısı (deneme defteri ve karnesi)
                import kesif
                self._json({**kesif.karne(), "acik": kesif.acik_mi()})
            elif u.path == "/api/yonetim/kombo":           # 🧪 KG Var + 2.5 Üst kombo kuponu (deneme, denetçili)
                import kombo
                basladi = None
                if q.get("tara") == "1":
                    if not config.API_FOOTBALL_KEY:
                        self._json({"hata": "API-Football anahtarı yok."}, 400)
                        return
                    basladi = kombo.arkaplanda(api())
                self._json({"son": kombo.son(), "karne": kombo.karne(), "calisiyor": kombo.calisiyor(),
                            "acik": kombo.acik_mi(), "basladi": basladi})
            elif u.path == "/api/durum":
                if self._korumali() and not self._yonetici():   # anahtar ipuçları ve iç adres yalnız yöneticiye
                    self._json({"surum": SURUM, "cok_kullanici": True})
                    return
                d = {"surum": SURUM, "api_football": maskele(config.API_FOOTBALL_KEY),
                     "anthropic": maskele(config.ANTHROPIC_API_KEY),
                     "telefon_adresi": f"http://{yerel_ip()}:{PORT}",
                     "bu_bilgisayar": self._yerel_mi() and not self._uzaktan(),
                     "yonetici": bool(self._korumali() and self._yonetici())}   # sunucuda yönetici anahtarları internetten girer
                if uyelik.cok_kullanici() and _api is not None:
                    d["api_cagri"] = _api.istek_sayisi
                    d["onbellekten"] = _api.onbellekten
                self._json(d)
            elif u.path == "/api/canli":
                lig = int(q["lig"]) if q.get("lig") else None
                self._json({"maclar": [analyzer.mac_ozeti(f) for f in api().canli_maclar(lig)],
                            "kalan": api().kalan_istek})
            elif u.path == "/api/gun":
                lig = int(q["lig"]) if q.get("lig") else None
                sezon = int(q["sezon"]) if q.get("sezon") else None
                r = api().gunun_maclari(q["tarih"], lig, sezon)
                self._json({"maclar": [analyzer.mac_ozeti(f) for f in r], "kalan": api().kalan_istek})
            elif u.path == "/api/rapor":
                import kayit
                try:
                    kayit.coz(api())
                except Exception:
                    pass
                gun = int(q["gun"]) if q.get("gun") else None
                self._json(kayit.rapor(gun, q.get("seviye") or None, q.get("surum") or None))
            elif u.path == "/api/istatistik":
                import istatistik
                fx = api().mac(int(q["id"]))
                self._json(istatistik.analiz(api(), fx, zorla=q.get("zorla") == "1"))
            elif u.path == "/api/yayin":
                import yayin
                try:
                    yayin.coz(api())
                except Exception:
                    pass
                self._json(yayin.ozet())
            elif u.path == "/api/rapor.csv":
                import kayit
                b = kayit.csv_metni(int(q["gun"]) if q.get("gun") else None).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", "attachment; filename=sinyal_karnesi.csv")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
            elif u.path == "/api/kupon/oner":
                import kupon
                r = radar().tara(int(q["lig"]) if q.get("lig") else None)
                o = kupon.oner(q.get("profil", "dengeli"), r.get("maclar") or [])
                self._json(o or {"yok": True, "mesaj": "Şu an bu profile uyan yeşil sinyal kombinasyonu yok. Birkaç dakika sonra tekrar deneyin."})
            elif u.path == "/api/mac_durum":
                ids = [int(x) for x in (q.get("ids") or "").split(",") if x.strip().isdigit()][:40]
                detay = api().maclar_detay(ids) if ids else {}
                out = []
                for fid, fx in detay.items():
                    o = analyzer.mac_ozeti(fx)
                    o["korner_sayi"] = None
                    out.append(o)
                self._json({"maclar": out})
            elif u.path == "/api/kupon/liste":
                import kayit
                self._json({"kuponlar": kayit.kullanici_kuponlari(int(q.get("n", 200)))})
            elif u.path == "/api/radar":
                lig = int(q["lig"]) if q.get("lig") else None
                self._json(radar().tara(lig))
            elif u.path == "/api/toto":
                import toto_program as TP
                if q.get("yenileme") != "0":
                    toto_arkaplan_yenile()
                d = TP.yukle_dondur()
                h = TP.hesapla(d, float(q["butce"]) if q.get("butce") else None,
                               float(q["fiyat"]) if q.get("fiyat") else None)
                if q.get("butce") or q.get("fiyat"):
                    TP.kaydet({**TP.yukle(), "ayar": d["ayar"]})
                self._json({"durum": {k: d.get(k) for k in ("hafta", "kapanis", "maclar", "oynanan", "guncelleme", "ayar",
                                                             "resmi_id", "resmi_hata", "resmi_kontrol")},
                            "hesap": h, "karne": TP.karne(d), "yenileniyor": _toto_yenileniyor.is_set()})
            elif u.path == "/api/gunluk":
                import gunluk as GN
                tarih = q.get("tarih") or GN.hedef_tarih()
                basladi = GN.arkaplan_tara(api(), tarih, zorla=q.get("zorla") == "1") if config.API_FOOTBALL_KEY else False
                d = GN.yukle(tarih)
                if d and (q.get("bedel") or q.get("kasa")):
                    d["oneriler"] = GN.sistem_onerileri(d, float(q.get("bedel") or 10), float(q.get("kasa") or 1000))
                if d:
                    d["surpriz_kanit"] = GN.surpriz_kaniti()
                self._json({"tarih": tarih, "veri": d, "taraniyor": tarih in GN.TARANIYOR or basladi})
            elif u.path == "/api/en_saglam":
                import gunluk as GN
                tarih = q.get("tarih") or GN.hedef_tarih()
                if not GN.yukle(tarih):
                    GN.arkaplan_tara(api(), tarih)
                    self._json({"tarih": tarih, "taraniyor": True, "secimler": []})
                else:
                    self._json(GN.en_saglam(api(), tarih, int(q.get("n", 10)), zorla=q.get("zorla") == "1"))
            elif u.path == "/api/yari_kupon":
                import gunluk as GN
                r = radar().tara(int(q["lig"]) if q.get("lig") else None)
                maclar = [{"fixture_id": m["fixture_id"], "mac": m["mac"], "dakika": m.get("dakika"), "durum": m.get("durum"),
                           "secimler": m.get("secimler_yari") or []} for m in r.get("maclar") or []]
                self._json(GN.canli_yari_kuponu(maclar, q.get("yari", "iy"), float(q.get("bedel") or 10)))
            elif u.path == "/api/sinama":
                import sinama
                basladi = sinama.arkaplan(api(), min(max(int(q.get("gun") or 7), 1), 7)) if q.get("baslat") == "1" and config.API_FOOTBALL_KEY else False
                self._json({"veri": sinama.yukle(), "calisiyor": sinama.CALISIYOR.is_set() or basladi})
            elif u.path == "/api/sl":
                import sampiyonlar as SL
                from datetime import date as _d
                tarih = q.get("tarih") or _d.today().isoformat()
                basladi = SL.arkaplan(api(), tarih) if (q.get("hazirla") == "1" and config.API_FOOTBALL_KEY) else False
                self._json({"tarih": tarih, "dosya": SL.dosya(tarih), "tahmin": SL.tahminler(tarih),
                            "hazirlaniyor": tarih in SL.HAZIRLANIYOR or basladi})
            elif u.path == "/api/sistem/liste":
                import gunluk as GN
                self._json({"kuponlar": GN.sistemleri_coz(api() if config.API_FOOTBALL_KEY else None)[:30]})
            elif u.path == "/api/onyorum":
                import onyorum
                fid = int(q["id"])
                fx = api().mac(fid)
                if fx["fixture"]["status"]["short"] not in onyorum.BASLAMADI:
                    self._json({"yok": True, "mesaj": "Maç başladı; canlı yorum için Gidişat kartına bakın."})
                else:
                    a = analyzer.mac_analizi(api(), fid, fx=fx)
                    self._json(onyorum.uret(api(), a, fx, zorla=q.get("zorla") == "1"))
            elif u.path == "/api/denetim":
                import oz_denetim
                if q.get("calistir") == "1":
                    oz_denetim.arkaplanda(lambda: api() if config.API_FOOTBALL_KEY else None, "elle")
                self._json(oz_denetim.son())
            elif u.path == "/api/analiz":
                if self._kullanici():
                    uyelik.kullanim_yaz(self._kullanici()["id"], "analiz")
                self._json(analyzer.mac_analizi(api(), int(q["id"]), oyuncular=True))
            else:
                self._json({"hata": "bulunamadı"}, 404)
        except Exception as e:
            traceback.print_exc()
            self._json({"hata": str(e)}, 500)

    def do_POST(self):
        global _api, _ajan
        self.__dict__.pop("_k_onbellek", None)
        self.__dict__.pop("_ham_govde", None)
        u = urlparse(self.path)
        yol = u.path
        try:
            self._govde_oku()
            if self._kapi("POST", yol, {k: v[0] for k, v in parse_qs(u.query).items()}):
                return
            if self._uye_post(yol):
                return
            if self._kullanici() and yol in uyelik.CLAUDE_YOLLARI:      # Claude kullanımı kişi başı sayılır
                uyelik.kullanim_yaz(self._kullanici()["id"], uyelik.CLAUDE_YOLLARI[yol])
            if yol == "/api/yonetim/rakip/tara":          # 🔎 araştırma ajanı: rakiplerde olup bizde olmayanlar
                import rakip
                return self._json(rakip.tara(config.ANTHROPIC_API_KEY, config.CLAUDE_MODEL))
            if yol == "/api/yonetim/uret":
                return self._json({"ok": True, "gun": pazarlama.uret(davet=pazarlama.yonetici_davet_kodu())})
            if yol == "/api/yonetim/abonelik":
                g = self._govde()
                try:
                    k = uyelik.kullanici_eposta(g.get("eposta", ""))
                    if not k:
                        return self._json({"ok": False, "mesaj": "Bu e-posta ile kayıtlı üye yok."})
                    a = uyelik.abonelik_ekle(k["id"], g.get("plan", ""), kaynak="elle")
                except uyelik.UyelikHatasi as e:
                    return self._json({"ok": False, "mesaj": str(e)})
                from datetime import datetime as _dt
                return self._json({"ok": True, "mesaj": f"{k['eposta']}: {uyelik.PLANLAR[g['plan']]['ad']} abonelik tanımlandı, "
                                                        f"bitiş {_dt.fromtimestamp(a['bitis']).strftime('%d.%m.%Y %H:%M')}."})
            if yol in ("/api/tunel/ac", "/api/tunel/kapat"):
                if self._uzaktan() and not self._yonetici():     # kapı zaten engeller; ikinci kilit
                    return self._json({"ok": False, "mesaj": "Yalnızca bu bilgisayardan."}, 403)
                if not self._uzaktan() and not self._yerel_mi():
                    return self._json({"ok": False, "mesaj": "Yalnızca bu bilgisayardan."}, 403)
                return self._json(tunel.ac(PORT) if yol.endswith("/ac") else tunel.kapat())
            if yol == "/api/ayarlar":
                # tek kişilik modda anahtarlar yalnızca bilgisayarın kendisinden değiştirilebilir;
                # çok kullanıcılı modda (vekil arkasında herkes 'yerel' görünür) kapı yalnız yöneticiye izin verir
                if not self._korumali() and not self._yerel_mi():
                    return self._json({"ok": False, "mesaj": "Güvenlik için anahtarlar sadece bilgisayardan değiştirilebilir."})
                g = self._govde()
                af = g.get("api_football")
                an = g.get("anthropic")
                if an and an.strip() and not an.strip().startswith("sk-ant-"):
                    return self._json({"ok": False, "mesaj": "Claude anahtarı 'sk-ant-' ile başlamalı. "
                                                              "API-Football anahtarını bu kutuya yazmayın."})
                config.anahtarlari_kaydet(af if af else None, an if an else None)
                _api, _ajan = None, None
                sonuc = api_test() if config.API_FOOTBALL_KEY else {"ok": False, "mesaj": "API-Football anahtarı boş."}
                return self._json(sonuc)
            if yol == "/api/iddaa_oku":
                import iddaa_oku, unicodedata
                g = self._govde()
                try:
                    r = iddaa_oku.oku(g.get("resim") or "")
                except Exception as e:
                    return self._json({"ok": False, "mesaj": str(e)})
                uyari = None
                if g.get("mac") and (r.get("ev") or r.get("dep")):
                    sade = lambda t: unicodedata.normalize("NFKD", (t or "").lower()).encode("ascii", "ignore").decode()
                    mac = sade(g["mac"])
                    if not any(w and w[:4] in mac for w in sade(f"{r.get('ev','')} {r.get('dep','')}").split() if len(w) >= 4):
                        uyari = f"Görüntüdeki maç ({r.get('ev')} – {r.get('dep')}) seçili maçla eşleşmiyor olabilir."
                return self._json({"ok": True, "oranlar": r["oranlar"], "ev": r.get("ev"), "dep": r.get("dep"), "uyari": uyari})
            if yol == "/api/toto/program":
                import toto_program as TP
                g = self._govde()
                maclar, hafta, kapanis = g.get("maclar") or [], g.get("hafta"), g.get("kapanis")
                if not maclar and g.get("metin") and not g.get("resim"):
                    maclar = TP.metinden_oku(g["metin"])
                if (not maclar or len(maclar) < 3) and (g.get("resim") or g.get("metin")):
                    try:
                        v = TP.claude_ile_oku(g.get("resim"), g.get("metin"))
                    except Exception as e:
                        return self._json({"ok": False, "mesaj": str(e)})
                    maclar, hafta, kapanis = v["maclar"], hafta or v.get("hafta"), kapanis or v.get("kapanis")
                if not maclar:
                    return self._json({"ok": False, "mesaj": "Programda maç bulunamadı. Her satıra 'Ev - Deplasman' yazın."})
                d = TP.program_yukle(api() if config.API_FOOTBALL_KEY else None, maclar, hafta, kapanis, hemen_hesapla=False)
                if config.API_FOOTBALL_KEY:
                    toto_arkaplan_yenile(zorla=True)
                eslesmeyen = [m["sira"] for m in d["maclar"] if not m.get("fid")]
                return self._json({"ok": True, "mac_sayisi": len(d["maclar"]), "eslesmeyen": eslesmeyen})
            if yol == "/api/toto/resmi":
                import toto_program as TP
                g = self._govde()
                try:
                    veri = g.get("veri") or TP.resmi_program()
                    if g.get("veri") and not veri.get("maclar"):
                        veri = TP.resmi_ayristir(veri.get("resmi_id"), veri.get("hafta"), veri.get("kapanis"), veri.get("nesneler"))
                except Exception as e:
                    return self._json({"ok": False, "sunucu_erisemedi": True, "mesaj": f"Spor Toto sitesine ulaşılamadı: {e}"})
                r = TP.resmi_uygula(api() if config.API_FOOTBALL_KEY else None, veri, bool(g.get("zorla")))
                with TP.KILIT:
                    x = TP.yukle(); x["resmi_kontrol"] = __import__("time").time(); x.pop("resmi_hata", None); TP.kaydet(x)
                if config.API_FOOTBALL_KEY:
                    toto_arkaplan_yenile(zorla=True)
                return self._json({"ok": True, **r})
            if yol == "/api/sistem/hesapla":
                import gunluk as GN
                g = self._govde()
                ay = g.get("ayaklar") or []
                if len(ay) < 2:
                    return self._json({"ok": False, "mesaj": "Sistem için en az 2 seçim gerekli."})
                return self._json({"ok": True, "tablo": GN.sistem_tablosu(ay, float(g.get("bedel") or 10)) if len(ay) <= 14 else []})
            if yol == "/api/sistem/kaydet":
                import gunluk as GN
                g = self._govde()
                try:
                    r = GN.sistem_kaydet(g.get("ayaklar") or [], int(g["k"]), float(g.get("bedel") or 10), g.get("ad"))
                except (ValueError, KeyError) as e:
                    return self._json({"ok": False, "mesaj": f"Kupon kaydedilemedi: {e}"})
                return self._json({"ok": True, "zaten": r.get("zaten", False),
                                   "mesaj": "Bu sistem kuponu az önce zaten kaydedildi." if r.get("zaten") else
                                   f"{r['ad']} kaydedildi; maçlar bitince sonucu karneye işlenecek."})
            if yol == "/api/toto/mac":
                import toto_program as TP
                g = self._govde()
                alanlar = {k: g[k] for k in ("zorunlu", "oranlar", "fid", "sonuc") if k in g}
                TP.mac_duzenle(api() if config.API_FOOTBALL_KEY else None, int(g["sira"]), alanlar)
                return self._json({"ok": True})
            if yol == "/api/toto/oyna":
                import toto_program as TP
                g = self._govde()
                try:
                    TP.oyna(g.get("secimler") or [], g.get("tutar"), int(g.get("kolon") or 0), g.get("kuponlar"))
                except (ValueError, TypeError) as e:
                    return self._json({"ok": False, "mesaj": str(e)})
                return self._json({"ok": True, "mesaj": "Kuponunuz kaydedildi; maçlar oynandıkça kaç doğru gittiği takip edilecek."})
            if yol == "/api/toto/guncelle":
                toto_arkaplan_yenile(zorla=True)
                return self._json({"ok": True})
            if yol == "/api/kupon/hesapla":
                import kupon
                g = self._govde()
                return self._json(kupon.hesapla(api(), g.get("ayaklar") or [], g.get("kasa")))
            if yol == "/api/kupon/kaydet":
                import kupon, kayit, time as _t
                g = self._govde()
                h = kupon.hesapla(api(), g.get("ayaklar") or [], g.get("kasa"))
                if len(h["ayaklar"]) < 1:
                    return self._json({"ok": False, "mesaj": "Kupon boş."})
                k = kayit.kupon_kaydet(f"kullanici|{int(_t.time() * 1000)}", "Kullanıcı kuponu",
                                       " + ".join(dict.fromkeys(a["mac"] for a in h["ayaklar"])), h["ayaklar"],
                                       h["olasilik"], g.get("yatirim"))
                if k and k.get("zaten"):
                    return self._json({"ok": False, "zaten": True, "mesaj": "Bu kupon az önce zaten kaydedildi."})
                return self._json({"ok": bool(k), "kupon": k,
                                   "mesaj": "Kupon karneye kaydedildi." if k else "Kaydedilemedi: ayakların sinyal kaydı bulunamadı."})
            if yol == "/api/sohbet":
                g = self._govde()
                mesaj, secili = g.get("mesaj", ""), g.get("secili")
                with _kilit:
                    if config.ANTHROPIC_API_KEY:          # Claude anahtarı varsa gelişmiş sohbet
                        baglam = None
                        if secili:
                            from yerel_sohbet import baglam_ozeti
                            _a = analyzer.mac_analizi(api(), int(secili), oyuncular=True)
                            baglam = {"fixture_id": secili, **baglam_ozeti(_a)}
                            if not _a.get("canli") and _a.get("durum") in ("NS", "TBD"):
                                try:
                                    import onyorum
                                    _y = onyorum.uret(api(), _a)
                                    baglam["mac_oncesi_yorum"] = {"bolumler": _y["bolumler"], "karar": {
                                        k: v for k, v in _y["karar"].items() if k != "secim"}}
                                except Exception:
                                    pass
                        try:
                            cevap = ajan().sor(mesaj, baglam)
                        except Exception as e:      # Claude'a ulaşılamazsa yerel analist devreye girsin
                            cevap = (yerel().sor(mesaj, int(secili) if secili else None)
                                     + f"\n\n(Claude'a ulaşılamadı, yerel analist cevap verdi: {str(e)[:120]})")
                    else:                                  # yoksa yerel analist (ek kurulum gerekmez)
                        cevap = yerel().sor(mesaj, int(secili) if secili else None)
                return self._json({"cevap": cevap})
            self._json({"hata": "bulunamadı"}, 404)
        except Exception as e:
            traceback.print_exc()
            self._json({"ok": False, "mesaj": str(e), "cevap": f"Hata: {e}"}, 500)


def _py_damgalari() -> dict:
    return {p.name: p.stat().st_mtime for p in KLASOR.glob("*.py")}


def sonuc_dongusu():
    """Bitmiş maçlardaki sinyalleri 5 dakikada bir sonuçlandırır."""
    import time
    while True:
        time.sleep(300)
        try:
            import kayit
            if config.API_FOOTBALL_KEY:
                kayit.coz(api(), zorla=True)
        except Exception:
            pass


def otomatik_yeniden_baslat(srv):
    """Program dosyaları güncellenince kendini yeniden başlatır (elle kapatıp açmaya gerek kalmaz)."""
    import os, sys, time
    ilk = _py_damgalari()
    while True:
        time.sleep(2)
        try:
            simdi = _py_damgalari()
        except Exception:
            continue
        if simdi != ilk:
            time.sleep(1.5)            # dosyaların hepsi yazılsın
            print("\n🔄 Güncelleme algılandı, program yeniden başlatılıyor...")
            try:
                srv.server_close()
            except Exception:
                pass
            if os.environ.get("MAC_ANALIST_BAT") == "1":
                os._exit(3)            # BASLAT.bat bu kodu görünce programı yeni sürümle tekrar açar
            # BASLAT.bat dışında açıldıysa (ör. doğrudan python ile) kendini yeni sürümle yeniden aç; kapanıp kalmasın
            try:
                import subprocess, sys
                ortam = dict(os.environ, MAC_ANALIST_YENIDEN="1")
                subprocess.Popen([sys.executable] + sys.argv, env=ortam, cwd=str(Path(__file__).parent))
            except Exception as e:
                print("Yeniden açılamadı:", e, "— programı BASLAT.bat ile açın.")
            os._exit(0)


if __name__ == "__main__":
    import os, socket, sys, time
    yeniden = os.environ.get("MAC_ANALIST_YENIDEN") == "1"
    if not yeniden:
        with socket.socket() as _s:      # eski bir kopya hâlâ çalışıyorsa tarayıcı ona bağlanır: uyar ve çık
            _s.settimeout(0.5)
            if _s.connect_ex(("127.0.0.1", PORT)) == 0:
                print("⚠ Başka bir Maç Analist zaten çalışıyor (eski sürüm olabilir).\n"
                      "Tüm siyah pencereleri ve VS Code terminallerini kapatıp BASLAT.bat'ı tekrar açın.")
                input("Kapatmak için Enter'a basın...")
                sys.exit(1)
    srv = None
    for _ in range(20):                 # yeniden başlatmada port birkaç saniye meşgul kalabilir
        try:
            srv = ThreadingHTTPServer((os.getenv("HOST", "0.0.0.0"), PORT), H)   # ev ağındaki telefonlar da bağlanabilsin (sunucuda HOST=127.0.0.1)
            break
        except OSError:
            time.sleep(0.5)
    if srv is None:
        print("Port 8765 açılamadı. Bilgisayarı yeniden başlatıp tekrar deneyin.")
        input("Kapatmak için Enter'a basın..."); sys.exit(1)
    threading.Thread(target=otomatik_yeniden_baslat, args=(srv,), daemon=True).start()
    threading.Thread(target=sonuc_dongusu, daemon=True).start()
    import oz_denetim                   # 🩺 her gün kendini baştan sona denetler
    threading.Thread(target=oz_denetim.dongu, args=(lambda: api() if config.API_FOOTBALL_KEY else None,), daemon=True).start()
    if config.API_FOOTBALL_KEY:
        import istatistik
        threading.Thread(target=istatistik.dongu, args=(api,), daemon=True).start()
    if config.API_FOOTBALL_KEY:
        import kesif                    # 🧪 az bilinen liglerde yüksek oranlı değer avcısı (deneme modu)
        threading.Thread(target=kesif.dongu, args=(api,), daemon=True).start()
        import kombo                    # 🧪 KG Var + 2.5 Üst kombo kuponu: sonuçları işler; KOMBO=1 ise günlük tarar
        threading.Thread(target=kombo.dongu, args=(api,), daemon=True).start()
    import yari_sinama                  # ⏱️ günde bir: İY/2Y gol payı sınaması; kanıtlanırsa modele uygulanır
    threading.Thread(target=yari_sinama.dongu, daemon=True).start()
    threading.Thread(target=pazarlama.dongu, daemon=True).start()      # 📣 pazarlama ajanları (saatte bir)
    try:
        tunel.otomatik(PORT)            # 🌍 her yerden erişim açık bırakıldıysa yeniden bağlan
        threading.Thread(target=tunel.saglik_dongusu, args=(PORT,), daemon=True).start()   # kopan tüneli yeniden açar
    except Exception:
        traceback.print_exc()
    adres = f"http://localhost:{PORT}"
    print(f"Maç Analist arayüzü açık: {adres}")
    print(f"📱 Telefondan (aynı Wi-Fi): http://{yerel_ip()}:{PORT}")
    print("Kapatmak için bu pencereyi kapatın ya da Ctrl+C.")
    if uyelik.cok_kullanici():
        print("👥 Çok kullanıcılı mod açık: giriş ve abonelik zorunlu (yönetim: python uyelik.py)")
    elif not yeniden:
        threading.Timer(1.0, lambda: webbrowser.open(adres)).start()
    else:
        print(f"✅ Yeni sürüm ({SURUM}) çalışıyor. Tarayıcı sayfası kendini yenileyecek.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
