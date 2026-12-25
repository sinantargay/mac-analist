# Sürüm Notları

## 2026.12.25-1
- 🎯 **Spor Toto baştan elden geçti.** Bulunan hatalar: (1) kapanıştan sonra biten maçların sonucu "önerilen kupon"a geriye dönük yazılıyordu, öneri olduğundan iyi görünüyordu; (2) banko yalnız %60 eşiğiydi, gerekçe ve kontrol yoktu; (3) kupon oynanmayan haftalar geçmişte gizleniyordu; (4) ekrandaki "matematiksel olarak en iyi" sözü ikramiyenin büyüklüğünü hesaba katmıyordu.
- 🔬 **Gerekçeli maç analizi (toto_analiz.py):** Her maç banko, şartlı favori, sürpriz adayı ya da dengeli sınıfına sabit kurallarla girer. Banko için olasılık en az %60 olmalı ve büroların görüşü, gol modeli, eksikler, form, saha performansı kontrollerinin hepsi temiz çıkmalı; bilgi eksik ya da eskiyse banko denmez. Eşiklerin gerekçesi: 16.679 maçlık ileriye dönük sınamada %60-65 favoriler %58, %70-75 favoriler %70 kazandı (oran değil Elo ile).
- 📚 **Olasılık kaynağı:** Tek büro yerine en az 3 büronun marjsız medyanı (%90) + gol modeli (%10). Oran hiç yoksa sınıf verilmez. Geçici API arızasında son iyi olasılık korunur.
- 🎟️ **Kupon önerileri (toto_kupon.py):** Tek sistem, aynı tutarla 4 parçalı kupon ve küçük sürpriz kuponu. Öneri 12+ ihtimali yüksek olana verilir. Her birinde 12+/13+/14+ ihtimali ve kuponun parasını çıkarma ihtimali yazar. İkramiye modeli 2026/27'nin 23 haftalık ödemesine uyduruldu; halk tercihi tahmindir.
- 🔒 **Kapanışta donma:** Seçimler, gerekçeler ve üç kupon kapanışta diske yazılıp donar; geçmiş haftalar tablosu yöntemleri yan yana karşılaştırır. Yılbaşı haftasında kapanış olasılığının yanlış okunması da düzeltildi.
- Öz-denetime "Spor Toto" adımı ve test_toto_analiz.py (23 test) eklendi. **Sınama sonucu dürüstçe:** 32 haftalık benzetimde hiçbir yöntem kâr ettirmedi; kuponun parasını çıkarma ihtimali yaklaşık %5. Canlı analiz modeli ve sinyal eşikleri DEĞİŞTİRİLMEDİ.

## 2026.12.24-2
- 🩺 **Canlı maç yorumu sayılarla çelişiyordu (24.12 günlük denetimin ek kontrolü):**
- 🔄 **Karşı senaryo "maç dengeli" diyordu:** Saha istatistiği (şut, topa sahip olma, xG) gelmeyen maçlarda baskın taraf hesaplanamıyor, metin yine de "maç dengeli" yazıyordu; 2-0 öndeki, kazanma ihtimali %92 olan takım için bile (ör. Gaziantep FK - Balıkesirspor). Artık istatistik yoksa "baskı ölçülemiyor" yazar; skor eşit değilse önde olan takım, kazanma ihtimali ve geride kalan gol atarsa bu ihtimalin nasıl değişeceği ayrıca söylenir.
- ⏱️ **"İlk yarıda gol olur" %33:** İlk yarıda gol olmuşken sinyal aslında "devreye kadar bir gol daha" demekti ama başlık eskisi gibi kalıyordu. Başlık artık "İlk yarıda yeni gol (devre sonuna kadar)", İddaa karşılığı (İY x.5 Üst) yazılır. Sohbet asistanındaki aynı satır da düzeltildi.
- ❔ **Hayalet gol:** API bazen iptal edilen golü VAR kaydı olmadan olay listesinde bırakıyor (ör. 0-0 maçta 9. dk golü). Skora yansımayan goller artık "gol" gösterilmez (zaman çizelgesinde ❔, son olaylarda "skora yansımadı"), gol/iptal uyarısı vermez. Aynı kalıp sinyal sonuçlandırmada da vardı: "15 dakikada gol" ve golcü sinyalleri skora yansımayan golle "kazandı" sayılabiliyordu; artık sayılmaz. Seri penaltı golleri de maç golü sayılmaz.
- Yeni testler: test_olay_uzlastir.py (11 test, düzeltme olmadan 8'i düşer). Model olasılıkları ve sinyal eşikleri DEĞİŞTİRİLMEDİ; mevcut karne/defter kayıtlarına dokunulmadı.

## 2026.12.24-1
- 🩺 **Öz-denetim düzeltmeleri (24.12 günlük denetimin iki bulgusu):**
- 🔌 **Reddedilen istekte bağlantı kopması:** Kapı (giriş/abonelik/yönetici) bir POST'u reddettiğinde istek gövdesi okunmadan yanıt veriliyordu. Windows böyle bir bağlantıyı sıfırlıyor, karşı taraf 401/403 yerine "bağlantı koptu" (WinError 10053) alabiliyordu. Gövde artık kapıdan önce bir kez okunur. Öz-denetimde ara sıra düşen `test_uyelik` testinin sebebi buydu; büyük gövdeli reddedilen istekleri 15 kez deneyen yeni test eklendi (düzeltme olmadan düşer).
- 📅 **Ertelenen maçlar:** Yeni tarih verilen maç API'de "PST" yerine yeniden "NS" görünür; bu yüzden iptal sayılmıyor, kayıt aylarca "bekliyor" kalıyor ve sonuçlandırma sırasını (en fazla 40 maç) tıkıyordu (ör. 13.12 Twente - Sparta, 6 Şubat 2027'ye alındı). Maç ilk saatinden 48 saatten uzun ertelendiyse bahisçi kuralındaki gibi iade/iptal sayılır: tahmin defteri, sürpriz avcısı ve kombo defteri. Sinyal karnesi maçın ilk saatini saklamadığı için değiştirilmedi (bekleyen sinyallerin hepsi güncel). Yeni test: test_yayin.test_ertelenen_mac_iade.
- Model olasılıkları ve sinyal eşikleri DEĞİŞTİRİLMEDİ.

## 2026.12.20-1
- 🧪 **KG Var + 2.5 Üst kombo kuponu (deneme modu, kombo.py):** 3 maçlık, toplam oranı en az 3.00 olan "Maç sonu karşılıklı gol + 2.5 üst" kuponu. Az bilinen ligler önce taranır. Kombo olasılığı skor matrisinden doğrudan hesaplanır, bahisçinin kombo oranı ayrıca okunur; maç önü harmanı günlük taramayla aynıdır (piyasa %80).
- 💪 **Takım güç profili:** Her takımın son 10 maçı (puan/maç, gol farkı, attığı/yediği, KG ve 2.5 Üst sıklığı). Kadro piyasa değeri ("yatırım gücü") veri kaynağımızda yok; güç sonuçlardan çıkar.
- 🔎 **Denetçi:** Kupon sunulmadan önce her sayıyı yeniden hesaplar (kombo ≤ KG ve ≤ 2.5 Üst, beklenen getiri, toplam oran ve olasılık çarpımı), beklenen golü düşük maçları, formla ve kontrol listesiyle çelişen ayakları eler, yerine sıradakini koyar. Yapılan düzeltmeler kuponla gösterilir. Değeri olmayan ya da tutarsız kupon sunulmaz.
- Gerçek tutma olasılığı her zaman gösterilir: 3.00+ oranlı bir kuponun %85 tutması mümkün değildir. Garanti yoktur.
- Ayrı defter (veri/kombo_defter.json) ve karne. ≥100 sonuçlanmış kupon ve ROI güven alt sınırı > 0 olmadan üyelere öneri olarak açılmaz. Yönetim paneli → "🧪 KG Var + 2.5 Üst kombo kuponu"; Analizler menüsünden bağlantı. Bilgisayarda otomatik tarama kapalı (KOMBO=1 ile açılır), "Şimdi tara" ile elle çalışır.
- Öz-denetime "Kombo kuponu" adımı eklendi; 14 yeni test (test_kombo.py). Model olasılıkları ve mevcut sinyal eşikleri DEĞİŞTİRİLMEDİ.

## 2026.12.18-2
- ⏱️ **İlk yarı / ikinci yarı sınaması (yari_sinama.py):** Bitmiş maçlarda (veri/mac_detay) gollerin ilk yarıya düşen gerçek payı, modelin sabit payıyla (%40.9) karşılaştırılır. Genel, lige ve takıma göre pay ileriye dönük (yalnız önceki maçlarla) sınanır. Günde bir çalışır; sonuç yönetim panelinde.
- Model, genel pay sınamada daha iyi tahmin ettiği KANITLANIRSA (güven aralığının alt ucu > 0) ilk yarı ağırlığını kendiliğinden düzeltir (veri/yari_ayar.json; sınır ×0.8–1.3). Kanıt yoksa ya da kaybolursa temel modele döner. İlk ön sınama (276 maç): gerçek pay %44.9, model %40.9; fark henüz kanıtlanmadı.
- 📊 **Karne: maç öncesi ve canlı ayrımı.** Canlı, özellikle oranı ≥2.5 sinyallerin getirisi ayrı gösterilir; canlı oranların gecikmeli gelebileceği açıkça yazılır. Kayıtlar değiştirilmedi, yalnız görünüm eklendi.

## 2026.12.18-1
- 🧪 **Sürpriz avcısı (deneme modu):** Az bilinen liglerde (popüler lig listesi dışında), maç öncesi, iki takımı da en az 10 maç verisi olan maçları tarar; oranı 2.4–8 arasında ve modelin piyasadan belirgin yüksek gördüğü en fazla 2 seçimi ayrı bir deftere (veri/kesif_defter.json) yazar, maç bitince sonucunu işler.
- Karnesi (isabet, ROI ve %95 güven aralığı) yönetim panelinde görünür. ≥300 sonuç ve ROI alt sınırı sıfırın üstü olmadan üyelere öneri olarak gösterilmez.
- Neden deneme: Geçmiş kayıt incelemesinde (6.989 sinyal) yüksek oranlı kârın çoğu canlı oranlarda çıktı; bu, gecikmeli gelen canlı oranlardan kaynaklanıyor olabilir. Maç öncesi yüksek oranlı seçimlerde avantaj henüz kanıtlanmadı.
- Yalnız sunucuda çalışır (COK_KULLANICI=1); bilgisayarda kapalıdır (KESIF=1 ile açılır). API kotasına pay bırakır. Model olasılıkları ve mevcut sinyal eşikleri DEĞİŞTİRİLMEDİ.

## 2026.12.14-1
- 🔄 **Karşı senaryo (canlı maçlar):** Bir takım baskılıyken öbür takımın sonraki golü atma ihtimali, bu gol "şimdi" gelirse kazanma ihtimallerinin nasıl değişeceği ve hangi tahminlerin boşa düşeceği her canlı maçta ayrı kartta gösterilir. Baskının verimli olup olmadığı (şut başına xG) ve kontra tehlikesi (öbür tarafın az ama net pozisyonları) uyarı olarak yazılır. Model olasılıkları DEĞİŞTİRİLMEDİ; aynı modelden senaryo hesabı yapılır.
- Sohbet asistanı (Claude ve yerel) canlı maçta tek yönlü yorum yapmaz; ikinci ihtimali ve kontra riskini mutlaka söyler.
- ❤️ **Takımım:** Hesabım'daki favori takımın maçları listede en üstte ayrı grupta görünür (Türkçe harf farkı gözetilmez).
- 🔎 **Araştırma ajanı (Yönetim):** Benzer site/uygulamalarla özellik karşılaştırması tablosu; "İnternetten yeniden tara" düğmesiyle Claude güncel eksikleri arar. Ajan kodu kendisi değiştirmez, öneriler yönetici onayına gelir.

## 2026.12.13-62
- 🔗 Bağlantı önizlemesi: tanıtım ve giriş sayfası WhatsApp, X ve Telegram'da paylaşılınca "Maç Analist · Olasılık temelli futbol analizi" başlığı, kısa açıklama (18+) ve logo ile görünür.

## 2026.12.13-61
- ☁️ Site Oracle sunucusunda 7/24 açık: https://92-5-23-250.sslip.io (bilgisayar kapalıyken de çalışır; GitHub'daki yeni sürümü 10 dakikada bir kendisi alır).
- Düzeltme: sunucuda yönetici "⚙ Diğer ayarlar (API anahtarı)" düğmesini göremiyordu; artık internetten giren yönetici anahtarları girebilir (diğer üyeler göremez).
- `sunucu/olustur.sh`, `sunucu/bak.sh`, `sunucu/teshis.sh`: Oracle Cloud Shell'den sunucu açma ve inceleme betikleri.

## 2026.12.13-60
- ☁️ Sunucuya taşıma hazırlığı: bilgisayar kapalıyken de sitenin açık kalması için `sunucu/kur.sh` kurulum betiği eklendi (Oracle Cloud ücretsiz sanal makine; Ubuntu + otomatik HTTPS + GitHub'dan 10 dakikada bir güncelleme).
- Sunucuda ilk yönetici, kurulumda belirlenen gizli kurulum koduyla kaydolan kişi olur (`/giris?kayit=1&kurulum=…`). Kod yalnızca hiç yönetici yokken işe yarar.
- Program `HOST` ayarıyla yalnız sunucunun içinden dinleyebilir; pazarlama paylaşımları tünel yokken site adresini (`SITE_ADRESI`) kullanır.

## 2026.12.13-59
- 🛟 Program kendiliğinden kapanıp kalmıyor. 16:35 civarında sunucu kapanmış, tünel ayakta kaldığı için telefonda "502 Geçersiz ağ geçidi" görünmüştü.
  - BASLAT.bat: program hangi sebeple kapanırsa kapansın 10 saniye sonra yeniden açılır (pencereyi kapatmak tamamen durdurur).
  - BASLAT.bat dışında açıldığında da güncelleme sonrası kendini yeniden açar; önceden kapanıp kalıyordu.
- Tünel bilgisayardaki programa 127.0.0.1 üzerinden bağlanır (önce IPv6 ::1 deneniyordu).

## 2026.12.13-58
- 🌍 Tünel artık kendini kontrol ediyor: 2 dakikada bir internetteki adresin gerçekten bu programa ulaştığına bakılır; üst üste 2 kez ulaşılamazsa tünel kendiliğinden yeniden açılır. (12.13'te adres düşmüştü ama ekranda "açık" görünüyordu.)
- Yeniden açılınca adres değişir; yeni adres yönetim panelinde, telefon bölümünde ve pazarlama paylaşımlarında otomatik görünür. Panelde son kontrol saati ve kaç kez yeniden açıldığı yazar.

## 2026.12.13-57
- 🎬 Video stüdyosu (`/yonetim/video`, yalnız yönetici; Yönetim → "Video stüdyosunu aç"). Günün gerçek verisiyle Instagram ve X için hareketli video üretir ve indirir. Ek program gerekmez; video tarayıcıda çizilip kaydedilir.
  - Şablonlar: günlük özet (karne, son 7 gün kalibrasyonu, günün ücretsiz analizi, ücretsiz deneme), dünün karnesi (tutan ve tutmayanlar), günün analizi ve "değer nedir".
  - Biçimler: dikey 1080×1920 (Reels, Hikâye, X) ve kare 1080×1080 (gönderi). Süre 15-20 saniye.
  - MP4 (H.264): Instagram ve X'e doğrudan yüklenir. Tarayıcı MP4 kaydedemiyorsa uyarı çıkar.
  - Her sahnede "GERÇEK VERİ" ya da "ÖRNEK" etiketi; altta sürekli "18+ · Kazanç vaadi yoktur · Geçmiş sonuçlar gelecekteki kazancı göstermez". Son sahnede davet kodu ve site bağlantısı (tünel açıksa).
- Test: video stüdyosu üyeye kapalı, yöneticiye açık.

## 2026.12.13-56
- 🎞 Giriş ve tanıtım sayfasında dönen, görselli ve animasyonlu tanıtım kartları (`reklam.js`; veri `pazarlama.reklam_kartlari`, `/api/reklam`). Her açılışta bir sonraki karttan başlar ve 7 saniyede bir döner. İmleç üstündeyken durur, telefonda kaydırılabilir, "hareketi azalt" tercihinde kendiliğinden dönmez.
  - Kartlar: bir günün eksiksiz karnesi (yüzde halkası ve modelin beklediği işaret), son 7 günde "söylediğimiz ve olan" çubukları, bugünün ücretsiz analizi, son sonuçlananlar (zaman sırasıyla, ayıklamadan), değer nedir, kasa disiplini, ücretsiz deneme.
  - Rakamlar yalnızca tahmin defterinden gelir ("GERÇEK VERİ" etiketi). Anlatım amaçlı rakamlar "ÖRNEK" diye işaretlidir. Her kartta "18+ · Geçmiş sonuçlar gelecekteki kazancı göstermez" notu var. Gizli ya da bilinçaltı mesaj ve kazanç vaadi yok (yasak ifadeler kodla engellenir).
- Telefonda giriş formu önce, kartlar altında. Kart sınıfları önekli: sayfanın kendi stilleriyle çakışmıyor.
- Testler: kart rakamlarının defterle aynı olması, örnek etiketleri, tutmayanların gösterilmesi, yasak ifade ve 18+ notu, giriş yapmamış ziyaretçinin kartlara erişimi.

## 2026.12.13-55
- 👤 Üyelik paneli **Hesabım** (`/hesabim`; üye şeridindeki e-postaya ya da ⚙ menüsünde "👤 Hesabım"a tıklayınca açılır). Aboneliği olmayan üye de girebilir. Bölümler:
  - **Hesap bilgileri:** e-posta, üyelik tarihi, durum (yönetici / abone / ücretsiz deneme / abonelik yok), bugünkü kullanım.
  - **Abonelik:** aktif plan ve bitişi, deneme hakkı, planlar, abonelik geçmişi (plan, tarih, kaynak, liste fiyatı).
  - **Profil:** ad soyad, görünen ad, telefon, şehir, favori takım, doğum yılı, iletişim izni. Hepsi üye veritabanında yeni `profil` tablosunda.
  - **Davet:** kod, bağlantı, davet edilen ve kazanılan ödül sayısı.
  - **Güvenlik:** şifre değiştirme (mevcut şifre ister; bütün eski oturumlar kapanır), diğer cihazlardan çıkış, bu cihazdan çıkış.
  - **Hesabı kapat:** şifreyle onaylanır. Kişisel bilgiler silinir, e-posta anonimleşir. Abonelik kayıtları kişiyle bağı koparılmış olarak kalır. Yönetici hesabı buradan kapatılamaz.
- Doğrulama: telefon biçimi, doğum yılı (18 yaş altı kabul edilmez), alan başına en fazla 80 karakter. Bilinmeyen alan (ör. rol) yazılamaz.
- Kayıt formu: "18 yaşından büyüğüm" onayı zorunlu, onay zamanı kaydedilir. "Kampanyalardan haberdar olmak istiyorum" izni isteğe bağlı; verildiği ya da geri alındığı zaman kaydedilir. Yönetim panelindeki üye listesinde ad, telefon ve iletişim izni görünür.
- Gizlilik: üye veritabanında `secure_delete` açık ve hesap kapatılınca günlük dosyası (`-wal`) temizleniyor. Silinen e-posta, ad ve telefon diskte iz bırakmıyor. Test, bu düzeltme olmadan e-postanın günlük dosyasında kaldığını gösterdi.
- Testler: profil kaydı ve doğrulama, izin zamanı, yaş onayı, şifre değişince oturumların kapanması, hesap kapatmada iz kalmaması, aboneliği olmayan üyenin Hesabım'a girebilmesi ve profilinin veritabanına yazılması (toplam 113).

## 2026.12.13-54
- Düzeltme: "🔍 Takım ara" kutusunda e-posta adresi çıkmaya devam ediyordu. Kök neden: aynı sayfadaki API anahtarı kutuları "şifre" türündeydi, tarayıcı bu yüzden sayfayı giriş formu ve arama kutusunu "kullanıcı adı" sanıyordu. Anahtar kutuları artık şifre türü değil (yazılan yine noktalarla gizlenir). Arama kutusu tarayıcı otomatik doldurmasına kapalı. Kutuya @ içeren bir değer düşerse anında siliniyor.

## 2026.12.13-53
- 💳 Fiyatlar (varsayılan; `.env`'de `FIYAT_*` ile değişir): günlük 34,99 ₺ · haftalık 159,99 ₺ · **aylık 299,99 ₺** (öne çıkan) · yıllık 2.299,99 ₺. Benzer veri temelli analiz uygulamalarının (iTahmin haftalık 249,99 / aylık 449,99 / yıllık 2.499,99; BetterBet haftalık 99,99 / aylık 229,99; YZ Futbol aylık 299) ortalamasının biraz altı. Uzun plan günlük maliyette her zaman daha ucuz.
- 🎁 Hoş geldin bonusu, API kotası düşünülerek sınırlı: yeni üyeye 3 gün içinde 10 maç analizi ve günde 3 sohbet (`BONUS_GUN`, `BONUS_ANALIZ`, `BONUS_SOHBET`).
  - Hak maç başına düşer: aynı maçı tekrar açmak ve sayfanın kendini yenilemesi hak harcamaz. Listeler deneme süresince açık.
  - Aynı yerden 30 gün içinde ikinci bonus verilmez; IP'nin kendisi değil tuzlu özeti saklanır.
  - API-Football'da günlük kalan istek `API_YEDEK`'in (40) altına inerse deneme üyeleri o gün durur; yönetici ve aboneler etkilenmez.
- 🤝 Davet: her üyenin davet bağlantısı var (şeritte "Davet et"). Davetle gelen +5 analiz alır; davet eden, davet ettiği kişinin ilk aboneliğinde +3 gün kazanır (bir kez).
- 📣 Pazarlama ajanları (`pazarlama.py`, saatte bir çalışır). Hepsi yalnız gerçek veriyle çalışır, uydurma sonuç ve "garanti" vaadi üretmez, her paylaşımda 18+ notu var:
  - **Vitrin:** tanıtım sayfasındaki karne (kaynak başına isabet, beklenen ve örnek sayısı; son sonuçlananlar, kazanan ve kaybeden birlikte).
  - **İçerik:** her gün X (280 karakter), Instagram ve Telegram metinleri: günün ücretsiz analizi, dünün karnesi (tutmayanlar önce gösterilir), nasıl çalışır.
  - **Dönüşüm:** üyeye durumuna göre teklif (deneme bitiyor, deneme bitti, abonelik bitiyor).
  - **Rapor:** kayıt, deneme, denemeden aboneye geçiş, aktif abone, tahmini aylık gelir, son 30 gün ciro, API kullanımı.
- 🌐 Tanıtım sayfası (`/tanitim`, herkese açık): internetten gelen ziyaretçi artık önce bunu görür.
- 🛠 Yönetim paneli (`/yonetim`, yalnız yönetici; ⚙ menüsünde "📣 Yönetim ve pazarlama"): rapor, kopyalanmaya hazır paylaşımlar, tanıtım bağlantısı, fiyatlar, üye listesi ve tek tıkla abonelik tanımlama.
- Düzeltme: internetten giren üyede sayfa, gizlenen anahtar bilgisini "anahtar girilmemiş" sanıp listeyi boşaltıyor ve ayarlar penceresini açıyordu.
- Testler: deneme hakkı, aynı yerden ikinci bonus, kota koruması, davet ödülü, fiyat sırası, paylaşım kuralları (yasak ifade, 18+, 280 karakter, tutmayanların gösterilmesi), rapor, yönetim yetkisi.

## 2026.12.13-52
- Düzeltme: hesap açıldıktan sonra tarayıcı e-posta adresini "🔍 Takım ara" kutusuna otomatik dolduruyordu; liste o "takımı" aradığı için Bülten'de hiç maç görünmüyordu. Arama kutusu artık tarayıcı ve şifre yöneticisi otomatik doldurmasına kapalı. Kutuya yine de e-posta düşerse (takım adında @ olmaz) kendiliğinden temizleniyor. Giriş formundaki alanlar "kullanıcı adı / şifre" olarak işaretlendi; tarayıcı e-postayı doğru yere kaydeder.

## 2026.12.13-51
- 🌍 Her yerden erişim (başka Wi-Fi, mobil veri), ücretsiz: ⚙ → 📱 Telefondan aç → "Başka Wi-Fi'dan ya da mobil veriden" → **Aç**. Cloudflare'in ücretsiz hızlı tüneli (`tunel.py`) uygulamaya bir `https://….trycloudflare.com` adresi verir.
  - cloudflared programı yoksa Cloudflare'in resmi GitHub sürümünden `veri/araclar/` içine bir kez indirilir.
  - Program güncellenip yeniden başlasa da tünel açık kalır ve aynı adres kullanılır. Tünel kapatılıp yeniden açılırsa adres değişir.
- 🔒 İnternetten (tünel ya da başka bir vekil üzerinden) gelen her istek, `COK_KULLANICI` kapalı olsa bile giriş ve abonelik kapısından geçer. İstek, Cloudflare'in eklediği ve dışarıdan silinemeyen başlıklardan tanınır. Bilgisayarın kendisinden kullanım eskisi gibi girişsizdir.
  - Bilgisayardan açılan ilk hesap (henüz yönetici yoksa) otomatik yönetici olur. İnternetten açılan hesap hiçbir zaman otomatik yönetici olmaz.
  - Tünelden gelen istek "bu bilgisayar" sayılmaz: anahtar ayarları ve tünel düğmeleri yalnız bilgisayarda ya da yönetici hesabında açılır.
  - Tünel https olduğu için oturum çerezi orada Secure. Hatalı giriş sınırı ziyaretçinin gerçek adresine göre işler.
- `.gitignore`: üye veritabanı (şifre özetleri), tünel durumu ve indirilen araçlar GitHub'a gitmez.
- Testler: tünelden gelen isteğin korunması, internetten kaydın yönetici olamaması, ilk yerel hesabın yönetici olması, tünel adresinin okunması (toplam 100 test).

## 2026.12.13-50
- 👥 Çok kullanıcılı mod (site olarak yayın için ilk adım). `.env`'de `COK_KULLANICI=1` ile açılır. **Varsayılan kapalı:** bilgisayardaki tek kişilik kullanım hiç değişmez.
  - Kullanıcı girişi (`/giris`): e-posta ve şifreyle kayıt ve giriş. Şifreler PBKDF2-SHA256 (600.000 tur, kişiye özel tuz) ile saklanır. Oturum çerezi HttpOnly ve SameSite=Lax; veritabanına çerezin kendisi değil özeti yazılır. Art arda yanlış girişe 15 dakikalık sınır var.
  - Abonelik planları: günlük, haftalık, aylık, yıllık. Erken yenilemede gün kaybolmaz (yeni dönem eskisinin bitişinden başlar). Aynı ödeme numarası iki kez işlenmez. Çevrim içi ödeme henüz yok; abonelik şimdilik yönetici tarafından tanımlanıyor: `python uyelik.py abonelik <eposta> <plan>`.
  - Erişim kapısı: giriş yoksa sayfalar giriş ekranına yönlendirir. Abonelik yoksa analiz uçları 402 döner ve sayfada plan bandı çıkar. Anahtar değiştirme, ortak dosyalara yazma, kişisel kupon listeleri ve API kotası harcayan elle yeniden hesaplatma (zorla/çalıştır/başlat/hazırla) yalnız yöneticiye açık.
  - Kullanım sayacı: kişi başı günlük analiz, sohbet ve görüntü okuma sayılır. Claude kullanan uçlara günlük sınır uygulanır (`SOHBET_GUNLUK_SINIR`, varsayılan 30).
  - API anahtarları yalnız sunucuda kalır. Üyelere `/api/durum`'da anahtar ipucu ve iç ağ adresi gösterilmez. Çok kullanıcılı modda anahtarlar yalnız yönetici hesabından değiştirilebilir (vekil arkasında "yerel bilgisayar" kontrolü güvenilmez olduğu için).
- ⚡ Ortak önbellek (`api_football.py`): aynı veriyi aynı anda isteyen kullanıcılar için API'ye tek çağrı gider, ötekiler onun sonucunu bekler. Önbellek boyutu sınırlı. Yönetici `/api/durum`'da API çağrısı ve önbellekten karşılanan istek sayısını görür. Model ve olasılık hesapları değişmedi.
- Sunucu portu `PORT` ortam değişkeniyle değiştirilebilir (barındırma servisleri için). Varsayılan 8765.
- Yeni testler (`test_uyelik.py`, 15 test): şifre, oturum, deneme sınırı, abonelik zinciri, erişim kapısı tablosu, gerçek HTTP akışı (yönlendirme, çerez, 401/402/403), kapalı modda eski davranış, eşzamanlı istekte tek API çağrısı, önbellek sınırı.

## 2026.12.12-49
- Tüm sistem tarandı: Paderborn hatasının (eşitlikte ev sahibini "daha olası" yazma) iki kopyası daha bulundu ve düzeltildi. Biri canlı sohbetteki, diğeri sayfadaki İlk Yarı kartındaki "gol olursa büyük ihtimalle X atar" etiketiydi. Artık bütün taraf etiketleri tek bir ortak kurala (`etiket.py`) bağlı: fark %10'dan küçükse taraf seçilmez, iki pay birlikte gösterilir.
- "En olası sonuç" ve piyasa "favori" ifadeleri, ilk iki seçenek arasında 3 puandan az fark varsa "neredeyse eşit / net favori yok" der.
- Maç bitti bildiriminde beraberlikte ev sahibi logosu gösterilmiyor.
- 🩺 Günlük öz-denetim (`oz_denetim.py`): sistem her gün 09:00'dan sonra kendini baştan sona kontrol eder:
  - kod ve tüm testler;
  - bugünün canlı ve yaklaşan maçlarından 12'si gerçek veriyle: olasılık toplamları, Üst çizgilerinin sırası, İY tutarlılığı, metin–sayı uyumu, sinyal rengi–eşik uyumu, beklenen değer hesabı, kasa sınırı, sahadaki oyuna ters model uyarısı;
  - günün en sağlam seçimlerinin kuralları;
  - tahmin defteri: çift kayıt, çözülmeyen kayıt, beklenenden anlamlı sapma.

  Sonuç Karne → 🩺 Öz-denetim kartında; hata varsa ana sayfada kırmızı bant çıkar. "Şimdi denetle" düğmesiyle elle de çalışır.
- Öz-denetim ilk gerçek çalışmasında kendi iki kusurunu gösterdi, düzeltildi: skor toplamında yuvarlama payı; kod kontrolü Windows'ta UTF-8 ile çalıştırılıyor ve başarısızlıkta son satırları gösteriyor.
- Öz-denetim iki gerçek sorun daha buldu ve ikisi düzeltildi:
  1. Yarı kuponu testleri bilgisayardaki gerçek sınama dosyasına bağlıydı, o yüzden orada başarısız oluyordu. Testler artık bu dosyadan bağımsız; sınama engelinin kendisi ayrı bir testle kontrol ediliyor.
  2. Kod kontrolü (kontrol.py) testlerin sahte maçını (Ev FK – Deplasman SK, 8 sinyal) gerçek sinyal karnesine yazmıştı. Testler artık geçici bir klasörde çalışıyor (`test_ortami.py`). kontrol.py, gerçek `veri/` klasörüne dokunulmadığını her çalışmada doğruluyor. Karneye yazılan 8 sahte kayıt silindi.
- Sinyallerde renk eşikleri çıktıda tutuluyor (denetim rengi doğrulayabilsin). En sağlam seçimlere lig kimliği eklendi (aynı adlı farklı ülke ligleri karışmasın).

## 2026.12.12-48
- Düzeltme: "Önümüzdeki 15 dakikada gol" ve "İlk yarıda gol" sinyallerinde iki takımın payı eşitken ev sahibi "daha olası atan" yazılıyordu (Paderborn 0-4, xG 0.2–1.97 örneği). Artık fark %10'dan küçükse "iki taraf yakın" ve iki pay birlikte; değilse favori payıyla gösterilir.
- Canlı model: maç içi tempo (xG/şut) ağırlığı dk/(dk+40) oldu (60. dk'da %37 → %60, en fazla %70). Sahada açıkça ezilen maç öncesi favori artık "daha olası atan" çıkmaz.

## 2026.12.12-47
- 🛡 Günün en sağlam seçimleri (Günün Maçları sayfasının en üstünde; menüde Analizler ve Kuponlar altında): farklı liglerden en fazla 10 seçim, oran ≥ 1,10 ve piyasaya demirli olasılık ≥ %75, kontrol listesiyle çelişen elenir. Toplu kupon olasılığı, "en fazla bir maç yatar" olasılığı, beklenen getiri ve iki ayrı kupon seçeneği gösterilir; tek tıkla Kuponlarım'a kaydedilir. Seçimler deftere ("🛡 Günün en sağlam seçimleri") yazılır, isabeti Karne'de ölçülür.

## 2026.12.12-46
- ✅ Maç öncesi kontrol listesi (`on_kontrol.py`), kullanıcının öncelik sırasıyla: 1) önceki maç istatistikleri (xG, şut, topla oynama, korner, kart; şanslı/şanssız sonuç işareti), 2) sakat/cezalı/şüpheli + ilk 11 teyidi, 3) saha zemini (doğal/suni çim) ve maç saatindeki hava (Open-Meteo: sıcaklık, yağış, rüzgâr), 4) iç/dış saha gol istatistikleri ve bu sahalara göre beklenen gol, 5) hakem (kart, penaltı, ev/beraberlik/deplasman yüzdeleri).
- Bahis kapısı: kontrol listesiyle çelişen seçimler (ör. yağış/rüzgâr/düşük gol ortalamasında Üst; kart göstermeyen hakemde kart Üst) maç öncesi kararda ve istatistikçide elenir ve gerekçesiyle gösterilir. İlk 11 açıklanmadan ya da madde 2/4 eksikken karar en fazla "izle".
- Önerilen tutar: çeyrek Kelly, kasanın en fazla %2'si; maç öncesi kararda gösterilir.
- Hakem verisine ev/beraberlik/deplasman yüzdeleri ve penaltı oranı eklendi. Şampiyonlar Ligi maç dosyalarına kontrol listesi eklendi (ajanlar bununla çalışır).
- CALISMA_DISIPLINI.md ("0. Analiz öncelikleri") ve KUPON_KURALLARI.md (madde 10) güncellendi.

## 2026.12.10-45
- Menü alt başlıkları tamamlandı: her alt başlık ilgili sayfanın doğru bölümüne gider ve bölüm kısa süre vurgulanır (Günün maçları, Sürpriz izleme listesi, Sistem kuponu önerileri, Kendi sistem kuponum, Toto önerilen kupon / banko-riskli / hafta denetimi / geçmiş haftalar, Karne tahmin defteri / kalibrasyon / sinyal kayıtları / sistem kuponları / sınama). "Canlı İY / 2Y kuponu" kupon panelini açıp yarı kuponu düğmelerini gösterir.
- Seçim yapılınca açılır menü kapanır (fare üstünde kalsa da listeyi örtmez).
- Bülten başlığı: tarih, maç/lig sayısı, Bugün / Yarın düğmeleri. Bültende ligler önem sırasına göre (Süper Lig, 1. Lig, Avrupa kupaları, büyük ligler…).

## 2026.12.10-44
- Düzeltme: yeni üst menü kupon panelinin ve sohbetin üstünde kalıp ✕ düğmesini örtüyordu; paneller artık menünün üstünde açılıyor. Esc tuşu paneli kapatır, 🎫 düğmesi aç/kapa çalışır.

## 2026.12.10-43
- 🧭 Ana sayfa üst menüsü yeniden düzenlendi: lacivert menü çubuğu (Bülten · Canlı Sonuçlar · Analizler · Şampiyonlar Ligi [YENİ] · Kuponlar · Spor Toto · Karne) ve açılır alt başlıklar; ayarlar (yenileme, bildirim, ses, telefon, API) ⚙ menüsünde; tarih · lig · arama · yenile ayrı açık renkli filtre çubuğunda. Telefonda menü yana kayar, alt başlıklar dokununca açılır.

## 2026.12.10-42
- Toto arşivi: yeni program yüklenince önceki hafta maç maç (kapanış olasılığı, oynanan kupon, robot önerisi) arşivlenir; o an sonucu belli olmayan maçlar sonradan kendiliğinden işlenir, haftanın değerlendirmesi ve denetimi yenilenir.

## 2026.12.10-41
- 🎯 Spor Toto tutarlılık düzeltmeleri:
  - Kapanış dondurma: kupon kapanınca o anki olasılıklar ve robotun önerisi saklanır; denetim bunlara göre yapılır (sonradan değişmez).
  - 🔎 Hafta denetimi kartı: oynanan kupon, robotun kapanış önerisi ve tek tahmin (favori) için tutan ↔ beklenen; beraberlik sayısı ↔ beklenen; maç maç tablo; "ikramiyeye ulaşılabilir mi" uyarısı. Geçmiş haftalar tablosuna beklenen ve beraberlik sütunları.
  - ⚠️ Kupon tazelik uyarısı: oynanan kupon kaydedildikten sonra bir seçimin tutma olasılığı 8 puandan fazla düştüyse kapanıştan önce uyarır.
  - Canlı oran artık maç önü piyasa olasılığının üstüne yazılmıyor (canli_piyasa_p ayrı).
  - Toto olasılığında piyasa ağırlığı %80 → %90 (model piyasadan isabetli değil).
- Kuponlarım sekmesi son 10 yerine son 200 kuponu gösterir.

## 2026.12.10-40
- ⭐ Maç takibi: her maç satırının solunda yıldız. Yıldızlanan maçlar listenin en üstünde "⭐ Takip ettiklerim" grubunda (lig adıyla) görünür; biten maçlar bölümünde de en üstte. Seçim tarayıcıda saklanır, maçtan 3 gün sonra kendiliğinden düşer.

## 2026.12.10-39
- 🎫 Kupon paneli iki sekmeye ayrıldı: "Kupon oluştur" ve "📒 Kuponlarım". Kuponlarım'da Bekleyen / Tutan / Tutmayan / Tümü filtreleri (sayılarıyla), güne göre gruplu liste ve özet: tutma oranı, beklenen (kuponların olasılığı), birim net kâr/zarar. Bekleyen kupon sayısı sekmede rozet olarak görünür.

## 2026.12.10-38
- 📈 İstatistikçi ajanı (`istatistik.py`): her takımın son 10 maçı (tüm turnuvalar) için form serisi, gol atar/yer, 2.5 Üst, KG, gol yemedi/atamadı, ilk yarı golü, korner kullanır/verir, kart, şut. İç/dış saha ayrımı, yeni maçlar daha ağır; korner ve kart negatif binom; kart beklentisine hakem ortalaması katılır; oran varsa piyasa %60 + istatistik %40.
- Maç detayında "📈 İstatistikçi" kartı (Tümü, Sinyaller, Alt/Üst·Gol, Korner/Kart sekmelerinde).
- Takip: her maç için gol, korner ve kart başına en güçlü tek tahmin deftere yazılır (ist_gol / ist_korner / ist_kart); korner ve kart maç bitince istatistikle sonuçlanır. Sunucu 3 saatte bir (09-23) önemli liglerde önümüzdeki 14 saatin maçlarını kendiliğinden analiz eder (kota 2500'ün altındaysa durur).
- Bitmiş maç detayları `veri/mac_detay/` altında saklanır (API kotası korunur).
- Defter ROI'si yalnız oranı bilinen kayıtlarla hesaplanır; 3 günde istatistiği gelmeyen kayıt "iade" sayılır.

## 2026.12.09-37
- 📒 Tahmin defteri (`yayin.py`, Karne sayfasında): gösterilen her tahmin (yorumcunun İY/MS bahsi, daha sağlamı, maç öncesi kararı, ŞL masası seçimleri) maç başlamadan kaydedilir, maç bitince kendiliğinden sonuçlanır; isabet, beklenen isabet, birim kâr ve ROI. Kayıt silinmez, başlamış maçın tahmini değiştirilemez.
- ŞL masası tahmin dosyasındaki seçimler `kural` taşırsa deftere girer.
- `test_yayin.py` eklendi; duman testi gerçek deftere yazmaz.

## 2026.12.09-36
- 🎙 Yorumcunun bahsi (İY/MS): başlamamış her maçta liste satırında, maç öncesi yorum kartında ve Şampiyonlar Ligi sayfasında.
  Piyasaya demirli en olası İY/MS (9 seçenek marjı çıkarılmış %80 + model %20), olasılığı, "kaç maçta 1 tutar" ve güven etiketi (≥%40 görece sağlam, %30–40 orta, altı düşük).
- 🛡 Daha sağlamı: aynı maç sonucuna giden iki İY/MS (ör. 1/1 + 0/1) iki ayrı bahis, tutar oranlara göre bölünür; tutma olasılığı ve birlikte oran gösterilir.
- İY/MS sınamada güvenilir çıkmadıysa kartta "küçük tutar" uyarısı yazılır.

## 2026.12.09-35
- 🗒 Maç öncesi yorum: canlıdaki Gidişat yorumunun maç öncesi karşılığı. Maç detayında (başlamamış maçlar) ve "Analiste sor" sohbetinde.
  Bölümler: tablo/motivasyon, son 6 maç formu (İY önde/geride eğilimi), eksikler ve ilk 11, aralarındaki maçlar, piyasa ne diyor, ilk yarı/ikinci yarı, 🎯 karar (oyna / küçük tutar-izle / pas).
- Karar piyasaya demirli olasılıkla verilir (oran %80 + model %20); sınamada güvenilir çıkmayan yarı pazarları önerilmez; değer +%3 altındaysa "pas".
- İlk 11 açıklanınca yorum kendini tazeler (10 dk önbellek); şüpheli oyuncuların ilk 11'de olup olmadığı yazılır.
- `kontrol.py`'ye maç öncesi yorum duman testi eklendi.

## 2026.12.09-34
- 🏆 Şampiyonlar Ligi özel alanı: maç dosyası (oranlar, eksikler, API tahmini, ilk 11, son maçlar, puan durumu) + ajanlı tahmin masası (araştırmacı, nicel analist, bağımsız denetçi); yalnız denetimden geçen gerekçeli seçimler yayınlanır.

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
