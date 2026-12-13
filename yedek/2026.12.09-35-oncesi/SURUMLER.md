# Sürüm Notları

## 2026.12.09-33
- Sınamada geleceğe bakma yanlılığı giderildi: takım istatistikleri her maç için maçtan bir gün öncesine kesiliyor.
  (İlk sürpriz sınaması +%41 getiri gösterdi; bu, istatistiklerin sınanan maçı ve sonrasını içermesinden kaynaklanan sahte bir sonuçtu.)
- Sızıntılı eski sınama sonuçları hiçbir karar için kullanılmaz.

## 2026.12.09-32
- Sürpriz önerisi denetlendi: dayanağı (model–piyasa farkı) zayıf bulundu. Model az maçta tahmini ortalamaya çektiği için güçlü favorilerde sahte "sürpriz" üretiyordu.
- Düzeltme: turnuvada 10 maçtan az verisi olan takımlar aday yapılmaz; sürpriz yöntemi geriye dönük sınanır (7 gün); kanıtlanmadıkça bahis seçeneği gösterilmez, sürpriz sistemi kurulmaz; kartta dayanak açıkça yazılır.

## 2026.12.09-31
- İlk yarı / ikinci yarı pazarları: İY 1X2, İY Alt/Üst, İY KG, 2Y 1X2, 2Y Alt/Üst, 2Y KG, İY/MS, Golcü Yarı, İki Yarıda Gol (model + oran tanıma + karne sonuçlandırma).
- Kupon motoru: ⏱ İlk yarı, 🔁 İkinci yarı, 🔀 Yarı karma profilleri; canlı yarı kuponu; en iyi sistem seçimi ve kasa önerisi.
- Bahis adları API-Football'un gerçek /odds/bets ve /odds/live/bets listeleriyle doğrulandı (kalıcı test).
- Canlı yarı kuponu (kupon panelinde), maç detayında "İY · 2Y" sekmesi, günlük sayfada kasa önerisi, karnede sınama raporu.
- Sınamada güvenilir çıkmayan yarı pazarları otomatik olarak önerilerden çıkarılır.
- Çalışma disiplini: `kontrol.py` yayın öncesi kontrol, `sinama.py` geriye dönük sınama, yedekli yayın, kupon kuralları.

## 2026.12.09-30
- Biten maçlar ana sayfada "son 30 saat" bölümünde kalıyor; gerçekleşen sonuç işaretli.

## 2026.12.09-29
- Ana sayfada tüm canlı maçlar için küçük bildirimler: gol, VAR iptali, başladı, devre, bitti; bildirim ayarı.

## 2026.12.09-28
- Skor kartı kalıcılık koruması; canlı saha animasyonu (baskı yönü, son olay, saniye saniye ilerleyen dakika).

## 2026.12.09-27
- Yeni tasarım: lig gruplu canlı liste (1·0·2 / Gol / Alt / Üst / Sinyal), sekmeli maç detayı, sohbet çekmecesi; İş Bankası lacivert teması.

## 2026.12.08-26
- İY/MS, 2. yarı sonucu; sürpriz maç tarayıcısı; sistem kuponları (N'nin k'sı); günün maçları sayfası.

## 2026.12.08-25
- İlk yarı paneli: gol olur mu, kim atar, ilk golü kim atar, ilk yarı golcüleri.

## 2026.12.06-23
- Spor Toto robotu: resmi programı otomatik çekme, bütçeye göre optimum tek/çift/üçlü, canlı takip.
