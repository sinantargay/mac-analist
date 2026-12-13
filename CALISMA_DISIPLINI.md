# Maç Analist · Çalışma Disiplini

## 0. Analiz öncelikleri (her maç, her ajan, her bahis önerisi)
Sistemin tüm bileşenleri (maç öncesi yorum, yorumcunun bahsi, istatistikçi, Şampiyonlar Ligi masası, Spor Toto, günlük tarama)
ve bu bileşenler için çalıştırılan bütün ajanlar bir bahis önerisinden önce şu beş maddeyi **bu sırayla** kontrol eder
(`on_kontrol.py`, maç detayında "✅ Kontrol listesi"):

1. **Bir önceki maçın istatistikleri** – iki takımın son maçı: skor, şut/isabet, xG, topa sahip olma, korner, kart; skoru yansıtmayan performans işaretlenir.
2. **Sakat ve cezalı takibi** – bu maçın eksikleri, cezalılar, şüpheliler; ilk 11 açıklanınca teyit.
3. **Saha zemini ve hava durumu** – zemin (doğal / suni çim), maç saatindeki sıcaklık, yağış, rüzgâr.
4. **İç saha / dış saha gol istatistikleri** – ev sahibinin evinde, deplasmanın dışarıda attığı/yediği; gol yemeden ve gol atamadan biten maçlar.
5. **Hakem** – maç başı kart ve penaltı, yönettiği maçlarda ev / beraberlik / deplasman yüzdeleri. (TFF gözlemci raporları kamuya açık değildir; elde edilirse elle eklenir.)

**Bahis kapısı:** Kontrol listesiyle çelişen seçim önerilmez (ör. yoğun yağış / sert rüzgâr / düşük gol ortalamasında "Üst";
kart göstermeyen hakemde "kart Üst"). İlk 11 açıklanmadıysa ya da 2. veya 4. madde eksikse karar en fazla "izle" olur.
**Para kazandırma ilkesi:** Kazanç yalnız iki şeyden gelir: (a) oranın olasılığın üstünde olduğu seçimler (değer), (b) kasayı koruyan tutar
disiplini. Değeri olmayan bahis "pas"tır; her öneri olasılık, beklenen getiri ve önerilen tutarla (çeyrek Kelly, en fazla kasanın %2'si) verilir,
deftere yazılır ve sonucu ölçülür.

Her yeni özellik ve model değişikliği aşağıdaki altı aşamadan geçer. Bir aşama geçilmeden sonrakine geçilmez.

## 0.1 Günlük öz-denetim (kullanıcının uyarmasını bekleme)
- Sistem her gün `oz_denetim.py` ile kendini denetler; sonuç Karne → Öz-denetim kartındadır.
- Bulunan her hata aynı gün düzeltilir. Düzeltmeden sonra kontrol.py geçmelidir, sonra yeni sürüm yayınlanır.
- Bir hata türü bulunduğunda (ör. eşitlikte taraf seçme) bütün kod aynı kalıp için taranır.
- O hatayı yakalayan bir test ya da öz-denetim kuralı eklenir.
- Testler gerçek veriye (karne, defter, kalibrasyon, sınama) asla dokunmaz ve onlara bağımlı olmaz. kontrol.py bunu her çalışmada doğrular.
- İki taraf arasında "daha olası / favori / lehine" demeden önce `etiket.py` kuralı kullanılır.

## 1. Planlama
- İş, görev listesine yazılır: amaç, kabul ölçütü, sorumlu (ajan ya da yönetici).
- Ajanlara verilen her görev bir **sözleşme** içerir: dosya sınırları (hangi dosyaya dokunabilir), fonksiyon imzaları, pazar adları, zorunlu testler.
- İki ajan aynı dosyaya aynı anda yazmaz.

## 2. Geliştirme
- Her modül kendi birim testleriyle teslim edilir (`test_*.py`).
- Olasılık üreten her fonksiyon için: toplamlar 1'e eşit mi, sınır durumları (0. dk, devre, maç sonu), kaba kuvvetle karşılaştırma.

## 3. Bağımsız denetim
- Kodu yazmayan ayrı bir denetçi ajan: kodu okur, testleri yeniden koşturur, sözleşmeye uyumu ve mantık hatalarını raporlar.
- Denetçinin "önemli" bulduğu her madde düzeltilmeden yayın yapılmaz.

## 4. Geriye dönük sınama (model değişikliklerinde zorunlu)
- `sinama.py`: model son günlerin bitmiş maçlarında denenir; pazar başına Brier skoru, temel tahmine göre beceri, kalibrasyon kovaları ve mümkünse piyasa kıyası.
- Karar kuralı: **"güvenilir"** çıkmayan pazar, hazır kupon önerilerinde kullanılmaz ya da düşük ağırlık alır.
- Sonuçlar Sinyal Karnesi sayfasında herkese açık gösterilir.

## 5. Kontrollü yayın
1. `python kontrol.py` çalıştırılır: sözdizimi, tüm birim testleri, duman testi, sürüm eşleşmesi. **Hepsi geçmeden yükleme yapılmaz.**
2. Bilgisayardaki çalışan sürüm `yedek/<sürüm>/` klasörüne kopyalanır (geri dönüş noktası).
3. Dosyalar yüklenir; program kendini yeniden başlatır.
4. Gerçek maç verisiyle doğrulama: sürüm numarası, ilgili ekran, ilgili uç noktalar.
5. `SURUMLER.md`'ye ne değiştiği yazılır.

**Geri dönüş:** sorun çıkarsa `yedek/<önceki sürüm>/` içindeki dosyalar ana klasöre kopyalanır; program kendini yeniden başlatır.

## 6. Ölçüm ve gözden geçirme
- Her sinyal ve kupon otomatik olarak karneye yazılır; maç bitince sonuçlanır.
- Haftalık gözden geçirme: karne + sınama raporu. Kalibrasyonu bozulan pazar düzeltilene kadar önerilerden çıkarılır.
- Kullanıcıya hiçbir zaman "garanti" denmez; her öneri olasılığı, beklenen getirisi ve riskiyle gösterilir.
