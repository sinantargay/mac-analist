"""Ayarlar .env dosyasından ya da ortam değişkenlerinden okunur.
Anahtarları asla koda yazmayın."""
import os
from pathlib import Path

_env = Path(__file__).with_name(".env")
if _env.exists():
    for satir in _env.read_text(encoding="utf-8").splitlines():
        satir = satir.strip()
        if satir and not satir.startswith("#") and "=" in satir:
            k, v = satir.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

API_FOOTBALL_KEY = os.getenv("API_FOOTBALL_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")

# Değer bahsi eşikleri
MIN_BEKLENEN_DEGER = float(os.getenv("MIN_BEKLENEN_DEGER", "0.05"))   # +%5
MIN_OLASILIK = float(os.getenv("MIN_OLASILIK", "0.15"))               # çok uç oranları ele
MAX_KASA_ORANI = float(os.getenv("MAX_KASA_ORANI", "0.02"))           # bahis başı kasanın en fazla %2'si


def anahtarlari_kaydet(api_football: str | None = None, anthropic: str | None = None):
    """Arayüzden girilen anahtarları .env dosyasına yazar ve hemen etkinleştirir."""
    global API_FOOTBALL_KEY, ANTHROPIC_API_KEY
    yeni = {}
    if api_football is not None:
        API_FOOTBALL_KEY = api_football.strip()
        yeni["API_FOOTBALL_KEY"] = API_FOOTBALL_KEY
    if anthropic is not None:
        ANTHROPIC_API_KEY = anthropic.strip()
        yeni["ANTHROPIC_API_KEY"] = ANTHROPIC_API_KEY
    os.environ.update(yeni)

    satirlar = _env.read_text(encoding="utf-8").splitlines() if _env.exists() else []
    bulunan = set()
    for i, s in enumerate(satirlar):
        k = s.split("=", 1)[0].strip()
        if k in yeni:
            satirlar[i] = f"{k}={yeni[k]}"
            bulunan.add(k)
    satirlar += [f"{k}={v}" for k, v in yeni.items() if k not in bulunan]
    _env.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
