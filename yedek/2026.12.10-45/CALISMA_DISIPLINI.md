# Maç Analist · Çalışma Disiplini

Her yeni özellik ve model değişikliği aşağıdaki altı aşamadan geçer. Bir aşama geçilmeden sonrakine geçilmez.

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
