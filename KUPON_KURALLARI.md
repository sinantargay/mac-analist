# Kupon Kuralları (kasa yönetimi)

Program bu kurallara göre öneri yapar; kullanıcıya da aynısını önerir.

1. **Kasa belirle, ayrı tut.** Bahise ayrılan para kaybedilmesi göze alınan paradır; günlük harcama parasından ayrıdır.
2. **Tek kupona en fazla kasanın %2'si.** Program yatırım önerisini çeyrek-Kelly ile hesaplar ve %2 ile sınırlar.
3. **Beklenen getirisi negatif kupon oynanmaz.** Tabloda "beklenen getiri" eksi ise program "oynamayın ya da en küçük tutarla oynayın" der.
4. **Her maçtan tek ayak.** Aynı maçtan birbirine bağlı seçimler (ör. MS 1 + 2.5 Üst) gerçek riski gizler; ilişki hesaba katılmadan birleştirilmez.
5. **Sistem kuponu riski dağıtır, ortadan kaldırmaz.** Kolon sayısı kadar maliyet artar; "kâr olasılığı" en az %30 olan sistem tercih edilir.
6. **Kayıpları kovalamak yok.** Kaybeden kupondan sonra tutar artırılmaz. Günlük kayıp kasanın %6'sına ulaşırsa o gün durulur.
7. **Her kupon karneye yazılır.** Ölçülmeyen başarı başarı değildir; haftalık sonuç karneden okunur.
8. **Canlı bahiste gecikme payı.** Veriler 15–60 sn gecikmeli gelir; sinyalin "geçerlilik süresi" 1 dakikanın altındaysa oynanmaz.
9. **Yasal çerçeve.** Yalnızca yasal, lisanslı platformlar kullanılır; 18 yaş altı oynayamaz.
10. **Kontrol listesi olmadan bahis yok.** Her seçim önce beş maddeden geçer: önceki maç istatistikleri, sakat/cezalı, saha zemini ve hava, iç/dış saha gol istatistikleri, hakem. Çelişen seçim elenir; ilk 11 açıklanmadan karar "izle"dir.
