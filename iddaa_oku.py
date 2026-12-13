"""İddaa ekran görüntüsünden oranları okur (Claude görsel okuma).

İddaa'nın herkese açık bir veri servisi yok ve siteden veri kazımak kullanım şartlarına aykırı;
bu yüzden kullanıcı kendi ekranının görüntüsünü yükler, Claude oranları yapılandırılmış veriye çevirir.
"""
from __future__ import annotations

import base64
import json
import re

import config

ISTEM = """Bu, Türkiye'deki İddaa bahis uygulamasının/sitesinin ekran görüntüsü. Görüntüdeki maçı ve oranları oku.
SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma:
{"ev": "ev sahibi takım", "dep": "deplasman takımı", "oranlar": [
  {"pazar": "...", "secim": "...", "cizgi": null, "oran": 1.95}
]}
Pazar kodları (yalnızca bunlar):
- Maç Sonucu → pazar "1X2", secim "1" | "X" | "2"  (İddaa'daki "0" beraberliktir → "X")
- Çifte Şans → pazar "ÇŞ", secim "1X" | "12" | "X2"  ("1 ve 0"→"1X", "1 ve 2"→"12", "0 ve 2"→"X2")
- Handikaplı Maç Sonucu (0:1) → pazar "Handikap", cizgi -1, secim "1" | "X" | "2"
- Handikaplı Maç Sonucu (1:0) → pazar "Handikap", cizgi 1, secim "1" | "X" | "2"
  ((0:2) → cizgi -2, (2:0) → cizgi 2)
- X,5 Alt/Üst (maç toplam gol) → pazar "Alt/Üst", cizgi 2.5 gibi, secim "Alt" | "Üst"
- Karşılıklı Gol → pazar "KG", secim "Var" | "Yok"
- Ev sahibi X,5 Alt/Üst → pazar "Gol Ev", cizgi, secim "Alt"|"Üst"; deplasman → "Gol Dep"
- İlk Yarı Sonucu → pazar "İY 1X2", secim "1" | "X" | "2"
- İlk Yarı X,5 Alt/Üst → pazar "İY Alt/Üst", cizgi, secim "Alt"|"Üst"
- Korner X,5 Alt/Üst (toplam) → pazar "Korner Toplam", cizgi, secim "Alt"|"Üst"
- Ev sahibi korner X,5 Alt/Üst → pazar "Korner Ev"; deplasman korner → "Korner Dep" (cizgi, secim "Alt"|"Üst")
- Kart X,5 Alt/Üst (toplam) → pazar "Kart Toplam", cizgi, secim "Alt"|"Üst"
İkinci yarı pazarlarını ve listede olmayan pazarları ATLA. Oranları ondalık sayı yaz (4,09 → 4.09).
Kilitli/kapalı oranları yazma. Emin olmadığın satırı yazma."""

GECERLI = {"1X2", "ÇŞ", "Handikap", "Alt/Üst", "KG", "Gol Ev", "Gol Dep", "Korner Toplam", "Korner Ev", "Korner Dep",
           "Kart Toplam", "İY 1X2", "İY Alt/Üst"}


def oku(resim_b64: str, medya_turu: str = "image/jpeg") -> dict:
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("Ekran görüntüsü okumak için ⚙ Ayarlar'dan Claude API anahtarı gerekli.")
    import anthropic
    if "," in resim_b64[:100]:                      # data:image/...;base64, önekini at
        bas, resim_b64 = resim_b64.split(",", 1)
        m = re.match(r"data:(image/[a-z]+);", bas)
        if m:
            medya_turu = m.group(1)
    base64.b64decode(resim_b64[:200] + "=" * (-len(resim_b64[:200]) % 4))   # biçim kontrolü
    istemci = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    yanit = istemci.messages.create(
        model=config.CLAUDE_MODEL, max_tokens=2000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": medya_turu, "data": resim_b64}},
            {"type": "text", "text": ISTEM}]}])
    metin = "".join(b.text for b in yanit.content if b.type == "text")
    m = re.search(r"\{.*\}", metin, re.S)
    if not m:
        raise RuntimeError("Görüntüde oran bulunamadı.")
    veri = json.loads(m.group(0))
    temiz = []
    for o in veri.get("oranlar") or []:
        try:
            oran = float(str(o.get("oran")).replace(",", "."))
        except (TypeError, ValueError):
            continue
        if o.get("pazar") not in GECERLI or oran <= 1:
            continue
        cz = o.get("cizgi")
        cz = float(str(cz).replace(",", ".")) if cz not in (None, "", "null") else None
        temiz.append({"pazar": o["pazar"], "secim": str(o.get("secim")), "cizgi": cz, "oran": round(oran, 2)})
    return {"ev": veri.get("ev"), "dep": veri.get("dep"), "oranlar": temiz}
