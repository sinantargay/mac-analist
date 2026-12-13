# ⚽ Maç Analist Ajanı

Canlı ve maç öncesi futbol analizi yapan, sohbet edilebilen bir ajan.
**Kesin skor tahmin etmez.** Her sonuç için bir olasılık hesaplar ve bunu bahis oranlarıyla karşılaştırır.
Yalnızca modelin oranın ima ettiğinden belirgin şekilde yüksek bulduğu bahisleri "değerli" olarak işaretler.

## Kurulum
```bash
pip install -r requirements.txt
```
`.env` dosyasında `API_FOOTBALL_KEY` hazır. `ANTHROPIC_API_KEY` satırını kendi Claude API anahtarınızla doldurun.

## Kullanım
| Komut | Ne yapar |
|---|---|
| `python agent.py` | Türkçe sohbet: "Süper Lig'de şu an hangi maçlar var?", "Beşiktaş maçında şu an ne mantıklı?" |
| `python watch.py <fixture_id> 4` | Maçı 4 dakikada bir yeniler, değerli bahis çıkınca 🔔 ile uyarır |
| `python test_offline.py` | İnternet ya da anahtar olmadan modeli sahte veriyle dener |

## Nasıl çalışır
1. **Maç öncesi:** Takımların bu sezonki iç saha/deplasman gol ortalamalarından beklenen gol (λ) hesaplanır. Az maç oynanmışsa değer lig ortalamasına doğru çekilir. Ardından Dixon-Coles düzeltmeli Poisson ile skor matrisi çıkarılır.
2. **Canlı:** Kalan süre, mevcut skor, kırmızı kartlar ve canlı xG kullanılır. xG yoksa şutlardan tahmin edilir. Maç ilerledikçe canlı tempoya verilen ağırlık artar.
3. **Pazarlar:** 1X2, Alt/Üst (0.5–4.5), KG Var/Yok, kesin skor ve sonraki gol.
4. **Değer:** `beklenen değer = model olasılığı × oran − 1`. Eşik varsayılan olarak +%5'tir. Miktar çeyrek-Kelly ile hesaplanır ve kasanın en fazla %2'siyle sınırlıdır.

## Dürüst sınırlar
- Model sakatlık, rotasyon, motivasyon, hava ve hakem gibi etkenleri bilmez.
- +%15'in üzerindeki "değer" genelde modelin hatasıdır, piyasanın değil. Analiz bunu ayrıca uyarır.
- Kalibrasyon için önerimi tüm bahislerinizi kaydedip en az 200 bahis sonra sonuçlara bakmak.
- API-Football ücretsiz planı günde ~100 istekle sınırlı. Canlı oranlar ve xG her lig/planda gelmeyebilir.
- Türkiye'de yalnızca lisanslı platformlar yasaldır. Kaybetmeyi göze alabileceğinizden fazlasıyla oynamayın.

## Lig ID'leri
Süper Lig 203 · 1. Lig 204 · Premier League 39 · La Liga 140 · Serie A 135 · Bundesliga 78 · Ligue 1 61 · Şampiyonlar Ligi 2 · Avrupa Ligi 3
