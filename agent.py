"""Sohbet ajanı: Claude + araçlar (API-Football verisi + olasılık modeli).

Çalıştırma:  python agent.py
"""
from __future__ import annotations

import datetime as dt
import json

import anthropic

import analyzer
from api_football import APIFootball
import config
from config import CLAUDE_MODEL

SISTEM = """Sen Türkçe konuşan, canlı maç izleyen deneyimli bir futbol analistisin. Kullanıcıyla sohbet eder gibi konuş.
Mesajın başında <mac_baglami> varsa bu, kullanıcının ekranda izlediği maçın ŞU ANKİ verisidir (skor, dakika,
istatistik, son 10 dakikanın gidişatı, son olaylar, sinyaller, golcüler, hakem). Önce ona dayan; araç çağırmana gerek yok.
Cevap biçimi:
- Sorulan şeye İLK cümlede doğrudan cevap ver (ör. "Korner için 9.5 Üst güçlü değil, 8.5 Üst %78").
- Ardından maçın gidişatını 1-2 cümleyle yorumla: son dakikalarda kim baskılı, ne değişti, neden.
- Sonra net bir yönlendirme: şimdi ne yapılmalı (yeşil sinyal + oynamaya yetecek süre + adil oran ile İddaa oranını
  karşılaştırma önerisi) ya da neden beklenmeli ve neyi takip etmeli (yeşile yakın sinyaller).
- Önceki mesajlarında söylediklerini tekrarlama; ne değiştiyse onu söyle. Her seferinde aynı kalıbı kullanma.
- Kısa tut: en fazla 6-8 satır. Madde işareti gerekirse az kullan.
Kurallar:
- Asla "kesin", "garanti", "banko" deme. Her tahmini olasılık (%) olarak ver.
- Sayıları yalnızca araçlardan al; kendi kafandan istatistik, oran ya da skor uydurma.
- Öneri yaparken: bahis, oran, model olasılığı, oranın ima ettiği olasılık, beklenen değer ve
  önerilen kasa yüzdesini göster. Değerli bahis yoksa açıkça "şu an değer yok, beklemek de bir karardır" de.
- Canlı maçta dakikayı, skoru, kırmızı kartları ve xG/şut dengesini yorumla; modelin sınırlarını belirt
  (sakatlık, motivasyon, hava gibi şeyleri model bilmez).
- Kayıp kovalamayı, kasayı aşan bahsi veya kombine şişirmeyi önerme. Kullanıcı kayıp telafisinden
  bahsederse nazikçe dur ve mola öner.
- Canlı maçta tek yönlü yorum yapma. Bir takım baskılıysa bile ikinci ihtimali mutlaka söyle: öbür takımın sonraki
  golü atma ihtimali (karsi_senaryo / sonraki_gol), kontradan gol gelirse hangi tahminlerin boşa düşeceği ve kazanma
  ihtimallerinin nasıl değişeceği. "Baskı = gol" deme; şut başına xG ve isabet oranına bakarak baskının verimli mi,
  kontra tehlikesinin yüksek mi olduğunu yorumla.
- Kısa ve net yaz; önce özet, sonra detay.
Bugünün tarihi: {tarih} (Europe/Istanbul)."""

ARACLAR = [
    {
        "name": "canli_maclar",
        "description": "Şu an oynanan maçları listeler. İsteğe bağlı lig_id ile filtrelenir (Süper Lig=203, Premier League=39, La Liga=140, Serie A=135, Bundesliga=78, Şampiyonlar Ligi=2).",
        "input_schema": {"type": "object", "properties": {"lig_id": {"type": "integer"}}},
    },
    {
        "name": "gunun_maclari",
        "description": "Belirli bir tarihteki maçları listeler. tarih YYYY-MM-DD. lig_id ve sezon (örn. 2026) birlikte verilirse filtrelenir.",
        "input_schema": {
            "type": "object",
            "properties": {"tarih": {"type": "string"}, "lig_id": {"type": "integer"}, "sezon": {"type": "integer"}},
            "required": ["tarih"],
        },
    },
    {
        "name": "takim_mac_bul",
        "description": "Takım adına göre (örn. 'Galatasaray') takımın canlı ya da yaklaşan maçlarını ve fixture_id'lerini bulur.",
        "input_schema": {"type": "object", "properties": {"takim": {"type": "string"}}, "required": ["takim"]},
    },
    {
        "name": "mac_analizi",
        "description": "Bir maç için tam analiz: beklenen goller, 1X2/alt-üst/KG/skor olasılıkları, canlıysa dakika-skor-kart-xG ve sonraki gol olasılığı, oranlarla karşılaştırılmış değerli bahisler.",
        "input_schema": {"type": "object", "properties": {"fixture_id": {"type": "integer"}}, "required": ["fixture_id"]},
    },
]


class Ajan:
    def __init__(self):
        self.api = APIFootball()
        self.claude = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY or None)
        self.gecmis: list[dict] = []
        self.sistem = SISTEM.format(tarih=dt.date.today().isoformat())

    # ------------------------------------------------------------ araçlar
    def _arac(self, ad: str, g: dict):
        if ad == "canli_maclar":
            r = self.api.canli_maclar(g.get("lig_id"))
            return [analyzer.mac_ozeti(f) for f in r][:40]
        if ad == "gunun_maclari":
            r = self.api.gunun_maclari(g["tarih"], g.get("lig_id"), g.get("sezon"))
            return [analyzer.mac_ozeti(f) for f in r][:60]
        if ad == "takim_mac_bul":
            takimlar = self.api.takim_ara(g["takim"])[:3]
            cikti = []
            for t in takimlar:
                tid = t["team"]["id"]
                canli = [f for f in self.api.canli_maclar()
                         if tid in (f["teams"]["home"]["id"], f["teams"]["away"]["id"])]
                sonraki = self.api.takimin_maclari(tid, 3)
                cikti.append({"takim": t["team"]["name"], "ulke": t["team"].get("country"),
                              "canli": [analyzer.mac_ozeti(f) for f in canli],
                              "yaklasan": [analyzer.mac_ozeti(f) for f in sonraki]})
            return cikti
        if ad == "mac_analizi":
            return analyzer.mac_analizi(self.api, int(g["fixture_id"]))
        return {"hata": f"bilinmeyen araç {ad}"}

    # ------------------------------------------------------------ sohbet
    def sor(self, mesaj: str, baglam: dict | None = None) -> str:
        if baglam:
            mesaj = (f"<mac_baglami>{json.dumps(baglam, ensure_ascii=False, default=str)}</mac_baglami>\n\n"
                     f"Kullanıcının sorusu: {mesaj}")
        # Geçmişi kısa tut: eski mesajlardaki maç bağlamlarını ve araç çıktılarını at (hem hız hem maliyet)
        temiz = []
        for m in self.gecmis[-12:]:
            if m["role"] == "user" and isinstance(m["content"], str) and "<mac_baglami>" in m["content"]:
                temiz.append({"role": "user", "content": m["content"].split("Kullanıcının sorusu:")[-1].strip()})
            elif m["role"] == "user" and isinstance(m["content"], list):
                continue
            elif m["role"] == "assistant" and not isinstance(m["content"], str):
                metin = "".join(getattr(b, "text", "") for b in m["content"] if getattr(b, "type", "") == "text")
                if metin:
                    temiz.append({"role": "assistant", "content": metin})
            else:
                temiz.append(m)
        while temiz and temiz[0]["role"] != "user":
            temiz.pop(0)
        # ardışık aynı rolleri birleştir
        birlesik = []
        for m in temiz:
            if birlesik and birlesik[-1]["role"] == m["role"]:
                birlesik[-1] = {"role": m["role"], "content": birlesik[-1]["content"] + "\n" + m["content"]}
            else:
                birlesik.append(m)
        self.gecmis = birlesik
        if self.gecmis and self.gecmis[-1]["role"] == "user":
            self.gecmis[-1] = {"role": "user", "content": self.gecmis[-1]["content"] + "\n" + mesaj}
        else:
            self.gecmis.append({"role": "user", "content": mesaj})
        while True:
            yanit = self.claude.messages.create(
                model=CLAUDE_MODEL, max_tokens=2000, system=self.sistem,
                tools=ARACLAR, messages=self.gecmis,
            )
            self.gecmis.append({"role": "assistant", "content": yanit.content})
            if yanit.stop_reason != "tool_use":
                return "".join(b.text for b in yanit.content if b.type == "text")
            sonuclar = []
            for b in yanit.content:
                if b.type == "tool_use":
                    try:
                        veri = self._arac(b.name, b.input)
                        icerik = json.dumps(veri, ensure_ascii=False, default=str)
                    except Exception as e:
                        icerik = json.dumps({"hata": str(e)}, ensure_ascii=False)
                    sonuclar.append({"type": "tool_result", "tool_use_id": b.id, "content": icerik[:60000]})
            self.gecmis.append({"role": "user", "content": sonuclar})


def main():
    ajan = Ajan()
    print("⚽ Maç Analist Ajanı — çıkmak için 'q'\n"
          "Örnek: 'Şu an Süper Lig'de hangi maçlar var?', 'Galatasaray maçını analiz et'\n")
    while True:
        try:
            m = input("Sen: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if m.lower() in ("q", "çık", "exit"):
            break
        if m:
            print("\nAnalist:", ajan.sor(m), "\n")


if __name__ == "__main__":
    main()
