"""🌍 Her yerden erişim: Cloudflare hızlı tüneli (ücretsiz, hesap gerekmez).

Bilgisayarda çalışan uygulamaya https://<rastgele>.trycloudflare.com adresi verir; telefon başka bir Wi-Fi'dan
ya da mobil veriden bu adresle bağlanır. Tünelden gelen her istek giriş ve abonelik kapısından geçer
(arayuz.py, Cloudflare'in eklediği başlıklardan isteğin dışarıdan geldiğini anlar). Bilgisayarın kendisinden
açılan sayfa eskisi gibi girişsiz çalışır.

- cloudflared programı yoksa Cloudflare'in resmi GitHub sürümünden veri/araclar/ içine indirilir.
- Tünel, program yeniden başlasa da (güncelleme) açık kalır; aynı adres yeniden kullanılır.
- Adres, tünel her yeniden açıldığında değişir (ücretsiz hızlı tünelin özelliği).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

KLASOR = Path(__file__).parent / "veri"
WINDOWS = os.name == "nt"
INDIRME = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
ADRES_KALIBI = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")

_kilit = threading.Lock()
_durum = {"durum": "kapali", "adres": None, "hata": None, "son_kontrol": None, "kontrol_ok": None, "yeniden_acilma": 0}
NABIZ = secrets.token_hex(8)          # tünelin gerçekten bu sunucuya ulaştığını doğrulamak için (her açılışta yeni)
KONTROL_ARALIGI = 120                 # saniye
HATA_ESIGI = 2                        # üst üste bu kadar başarısız kontrolde tünel yeniden açılır


def _dosya() -> Path:
    return KLASOR / "tunel.json"


def _gunluk() -> Path:
    return KLASOR / "tunel.log"


def _arac_yeri() -> Path:
    return KLASOR / "araclar" / ("cloudflared.exe" if WINDOWS else "cloudflared")


def arac_yolu() -> str | None:
    """Kurulu cloudflared: PATH, winget kısayolu, resmi kurulum yeri ya da bizim indirdiğimiz kopya."""
    adaylar = [shutil.which("cloudflared"), str(_arac_yeri())]
    if WINDOWS:
        yerel = os.environ.get("LOCALAPPDATA", "")
        adaylar += [os.path.join(yerel, "Microsoft", "WinGet", "Links", "cloudflared.exe"),
                    r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
                    r"C:\Program Files\cloudflared\cloudflared.exe"]
    for a in adaylar:
        if a and os.path.isfile(a):
            return a
    return None


def _kaydet(**alanlar):
    KLASOR.mkdir(parents=True, exist_ok=True)
    try:
        d = json.loads(_dosya().read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d.update(alanlar)
    _dosya().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def _oku() -> dict:
    try:
        return json.loads(_dosya().read_text(encoding="utf-8"))
    except Exception:
        return {}


def adres_bul(metin: str) -> str | None:
    """cloudflared çıktısındaki tünel adresi (son görülen)."""
    m = ADRES_KALIBI.findall(metin or "")
    return m[-1] if m else None


def _surec_yasiyor(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        if WINDOWS:
            r = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"],
                               capture_output=True, text=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return "cloudflared" in r.stdout.lower()
        os.kill(int(pid), 0)                       # (Windows'ta bu çağrı süreci öldürür; o yüzden yalnız burada)
        return True
    except Exception:
        return False


def _indir():
    hedef = _arac_yeri()
    hedef.parent.mkdir(parents=True, exist_ok=True)
    gecici = hedef.with_suffix(".indiriliyor")
    with urllib.request.urlopen(INDIRME, timeout=180) as r, open(gecici, "wb") as f:
        shutil.copyfileobj(r, f)
    with open(gecici, "rb") as f:
        bas = f.read(2)
    if gecici.stat().st_size < 5_000_000 or bas != b"MZ":
        gecici.unlink(missing_ok=True)
        raise RuntimeError("cloudflared indirilemedi (dosya eksik ya da bozuk).")
    os.replace(gecici, hedef)
    return str(hedef)


def durum() -> dict:
    with _kilit:
        return dict(_durum)


def _ayarla(**alanlar):
    with _kilit:
        _durum.update(alanlar)


def ac(port: int) -> dict:
    """Tüneli arka planda açar; hemen döner (durum() ile izlenir)."""
    with _kilit:
        if _durum["durum"] in ("aciliyor", "kuruluyor", "acik"):
            return dict(_durum)
        _durum.update(durum="aciliyor", hata=None)
    threading.Thread(target=_ac_is, args=(port,), daemon=True).start()
    return durum()


def _ac_is(port: int):
    try:
        onceki = _oku()
        if onceki.get("acik") and onceki.get("adres") and _surec_yasiyor(onceki.get("pid")):
            _ayarla(durum="acik", adres=onceki["adres"], hata=None)      # program yeniden başladı: tünel zaten açık
            return
        arac = arac_yolu()
        if not arac:
            _ayarla(durum="kuruluyor")
            arac = _indir()
            _ayarla(durum="aciliyor")
        KLASOR.mkdir(parents=True, exist_ok=True)
        gunluk = open(_gunluk(), "w", encoding="utf-8", errors="replace")
        ek = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if WINDOWS else {}
        p = subprocess.Popen([arac, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{port}"],
                             stdout=gunluk, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **ek)
        _kaydet(acik=True, pid=p.pid, adres=None)
        for _ in range(90):                             # adres genelde 5-15 sn içinde gelir
            time.sleep(1)
            if p.poll() is not None:
                raise RuntimeError("cloudflared kapandı: " + _gunluk().read_text(encoding="utf-8", errors="replace")[-300:])
            a = adres_bul(_gunluk().read_text(encoding="utf-8", errors="replace"))
            if a:
                _kaydet(acik=True, pid=p.pid, adres=a)
                _ayarla(durum="acik", adres=a, hata=None)
                return
        p.terminate()
        raise RuntimeError("Tünel adresi 90 saniyede gelmedi. İnternet bağlantısını kontrol edip tekrar deneyin.")
    except Exception as e:
        _kaydet(acik=False, pid=None, adres=None)
        _ayarla(durum="hata", adres=None, hata=str(e)[:300])


def kapat() -> dict:
    d = _oku()
    pid = d.get("pid")
    if pid and _surec_yasiyor(pid):
        try:
            if WINDOWS:
                subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                os.kill(int(pid), 15)
        except Exception:
            pass
    _kaydet(acik=False, pid=None, adres=None)
    _ayarla(durum="kapali", adres=None, hata=None)
    return durum()


def otomatik(port: int):
    """Program açılırken: tünel açık bırakılmışsa yeniden bağlan (ya da yeniden aç)."""
    if _oku().get("acik"):
        ac(port)


def nabiz_kontrol(adres: str, zaman_asimi: float = 15) -> bool:
    """İnternetteki adres gerçekten bu sunucuya mı ulaşıyor? (Cloudflare adresi silmişse ya da bağlantı koptuysa False.)"""
    try:
        r = urllib.request.Request(adres.rstrip("/") + "/api/tunel/nabiz", headers={"User-Agent": "MacAnalist-nabiz/1"})
        with urllib.request.urlopen(r, timeout=zaman_asimi) as y:
            return json.loads(y.read().decode("utf-8")).get("kimlik") == NABIZ
    except Exception:
        return False


def kontrol_et(port: int, hata_sayisi: int) -> int:
    """Tek bir sağlık kontrolü; güncel ardışık hata sayısını döndürür. Eşiğe ulaşınca tüneli yeniden açar."""
    d = durum()
    if d["durum"] == "hata" and d["yeniden_acilma"]:      # kendiliğinden yeniden açma başarısız olduysa (ör. internet yoktu) tekrar dene
        ac(port)
        return 0
    if d["durum"] != "acik" or not d["adres"]:
        return 0
    ok = nabiz_kontrol(d["adres"])
    _ayarla(son_kontrol=time.strftime("%H:%M"), kontrol_ok=ok)
    if ok:
        return 0
    hata_sayisi += 1
    if hata_sayisi >= HATA_ESIGI:
        print(f"🌍 Tünel adresine ulaşılamıyor ({d['adres']}); tünel yeniden açılıyor…")
        n = durum()["yeniden_acilma"] + 1
        kapat()
        _ayarla(yeniden_acilma=n, eski_adres=d["adres"])
        ac(port)
        return 0
    return hata_sayisi


def saglik_dongusu(port: int):
    """Arka planda: tünel açıkken 2 dakikada bir nabız; kopmuşsa kendiliğinden yeniden açar.
    Program yeniden başladığında eski tüneli devralıyorsa ilk kontrol 30 sn sonra yapılır."""
    hata = 0
    time.sleep(30)
    while True:
        try:
            hata = kontrol_et(port, hata)
        except Exception as e:
            print("Tünel kontrolü:", e)
        time.sleep(KONTROL_ARALIGI if hata == 0 else 20)
