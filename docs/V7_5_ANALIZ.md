**Makro Ortodonti — mevcut sürüm incelemesi ve v7.5 önerisi**

18 Ekim 2026. İnceleme tabanı: `3164141` commit'i üzerindeki yerel çalışma ağacı; commit edilmemiş arayüz ve bildirim değişiklikleri de incelendi. Uygulamanın sürüm sabiti `7.0.0`; bu belge v7.5 için öneridir.

**Genel değerlendirme**

Uygulamanın en güçlü yanı, küçük bir ortodonti laboratuvarının gerçek işine odaklanması: doktor → iş emri → aylık hesap özeti → gönderim → tahsilat. Flask/SQLite mimarisi, tek bilgisayar ve küçük ekip hedefi için makul. Ortak tablolar, doktor çalışma alanı, tek fişte ödeme dağıtımı, Türkçe arama, yerel varlıklar, rol kontrolleri ve test altyapısı korunmalı.

v7.5'in önceliği finansal kayıtların değişmezliği, hatalardan toparlanma ve günlük ekranların sadeleşmesi olmalı. Yeni renk paleti veya daha fazla gösterge bu sorunların önüne geçmemeli. Özellikle bir kaydın yalnız düzenleme ekranını açarak fiyatının değişmesi ve iptal edilen fiş numarasının yeniden kullanılması canlı kullanım öncesinde çözülmeli.

**Kapsam ve yöntem**

- Python servisleri, rotalar, modeller, Jinja şablonları, ortak JavaScript/CSS, migration testleri, kurulum ve yedekleme betikleri incelendi.
- Mevcut birim/entegrasyon ve Chromium testleri çalıştırıldı. Ek olarak, mevcut testlerin kapsamadığı finansal senaryolar ayrı geçici bir veritabanında denendi.
- Güncel arayüz, hayali doktor ve iş emirleriyle 1440 px masaüstü ve 390 px mobilde görüntülendi. Mevcut tarayıcı testleri iki temayı da kapsıyor. Ek elle görsel inceleme açık temada yapıldı.
- Gerçek veritabanı, gerçek WhatsApp oturumu ve gerçek doktor bilgileri kullanılmadı. Arka plan görevleri ve otomatik bağlantı kapatıldı. Mesaj gönderimi yapılmadı.
- Windows hedef cihazı, gerçek telefon, gerçek Excel geçiş dosyası ve gerçek e-Fatura sağlayıcısı doğrulanmadı. Bunlar proje belgelerinde de açık kabul maddeleri.
- Uygulama kodunda düzeltme yapılmadı. Bu inceleme raporu eklendi.

**Doğrulama durumu**

İlk tam birim/entegrasyon koşusunda **601 geçti, 7 başarısız**; birleşik satır/dal kapsamı **%91,07** idi. Başarısızlıklar yeni ortak “Son Hareketler” içeriğindeki isimlerin, sonuç tablosu yerine bütün HTML içinde aranmasından kaynaklanıyordu. Bu sonuç, tek başına arama veya Türkçe sıralamanın bozulduğunu göstermiyordu.

İnceleme sırasında `audit_service.py` ve yeni test dosyasında başka yerel değişiklikler görüldü. Sonraki odak koşusunda önceki yedi test ve yeni bildirim testleri birlikte **15/15 geçti**. Bunun ardından tam birim/entegrasyon paketi yeniden çalıştırıldı: **610 test geçti, hata yok, kapsam %92,44**. İlk koşudaki yedi başarısızlık güncel durumda sürmüyor. Arayüzdeki isimli hareket başlıkları da bu arada değişti.

| Kontrol | Sonuç |
|---|---|
| Chromium uçtan uca | 29 geçti |
| Mypy | 64 kaynak dosyada hata yok; tiplenmemiş fonksiyon gövdeleri varsayılan kapsam dışında |
| Ruff lint | Yeni bildirim testinde 6 kullanılmayan import nedeniyle başarısız |
| Ruff format | `audit_service.py` ve yeni bildirim testi biçim nedeniyle başarısız |
| Son tam birim/entegrasyon koşusu | 610 geçti; birleşik satır/dal kapsamı %92,44 |

Yüksek kapsam, fiyatın korunması, belge güncelliği ve kesinti sonrası yeniden deneme gibi iş kurallarının tamamının test edildiği anlamına gelmiyor. Aşağıdaki bulguların birçoğu mevcut testler geçerken ayrı senaryolarla üretilebildi.

**Öncelikler**

P1: Canlı kullanım öncesinde düzeltilmesi gereken fiyat, para veya otomatik işlem güvenilirliği sorunu. P2: Doğruluk, görünürlük ve bakım sorunu; v7.5 kapsamına alınmalı. Tasarım tercihi ve gelecekteki ihtiyaçlar ayrıca belirtilmiştir.

**1. P1 — Düzenleme ekranı mevcut fiyatı kendiliğinden değiştiriyor**

Kaynak: [work_order_form.html](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/parties/work_order_form.html:438).

Katalog kalemleri yüklenirken `renderApparatusTags()` ve `renderExtraTags()` fiyat alanlarını yeniden hesaplıyor. Ardından tarih için kur getirilip tekrar hesaplanıyor. Böylece veritabanındaki elle belirlenmiş TL tutarı, katalog toplamıyla değişebiliyor. Düz metin eski kayıt katalogda bulunamazsa sıfır fiyatlı kaleme dönüştürülmesi de aynı kök sorunun başka biçimi.

**Doğrulama:** Katalog fiyatı 100 TL olan kalemle toplamı elle 175 TL kaydedilmiş iş emrinin düzenleme ekranını açtım. Hiçbir alan değiştirmeden fiyat ve toplam **100 TL** oldu. Ekranı açmak veritabanını hemen değiştirmiyor; kullanıcı yalnız hasta adı/not düzeltip kaydederse değişen fiyatı da kaydedebilir.

**Öneri:** İlk yüklemede kayıtlı tutar ve uygulanan kur aynen korunsun. Yeniden fiyatlama açık bir “Katalog fiyatıyla yeniden hesapla” eylemi olsun. Fiyat farkının nedeni ve eski/yeni toplam gösterilsin. Hata sonrası formun yeniden çizilmesinde de kullanıcının girdiği tutar korunmalı.

**Kabul:** Aç → hiçbir şey değiştirmeden kaydet işlemi; JSON kalemli, düz metin eski, özel fiyatlı ve dövizli kayıtta toplamı değiştirmemeli.

**2. P1 — İptal edilen son fişin numarası yeniden kullanılabiliyor**

Kaynak: [makbuz_account_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/makbuz_account_service.py:90).

Yeni numara, mevcut fişler içindeki en büyük numaradan türetiliyor. `void_receipt()` fişi ve parçalarını siliyor. Son fiş iptal edilince numara tekrar kullanılabilir hale geliyor.

**Doğrulama:** `TF-2026-00001` oluşturuldu, geri alındı ve yeni ödeme kaydedildi. Yeni ödeme tekrar **TF-2026-00001** aldı. Eski PDF veya WhatsApp belgesi dolaşımdaysa iki farklı ödeme aynı numarayla anılabilir.

**Öneri:** Fiş için kalıcı yıllık sayaç kullanılsın; iptal edilmiş fiş kaydı numarasıyla saklansın. İptal eden kullanıcı, zaman ve gerekçe tutulsun; finansal etki ters kayıtla veya açık iptal durumu ile geri alınsın. Üretimde iki isteğin aynı anda numara ayırması da atomik olmalı. Mevcut “en büyüğü oku, bir artır” yaklaşımı dört Waitress iş parçacığı için ayrıca yarış riski taşıyor; eşzamanlı hata bu incelemede üretilmedi.

**Kabul:** İptal sonrası ve paralel tahsilatlarda numara tekrarlanmamalı; fiş toplamı dağıtım parçalarının toplamıyla eşit kalmalı.

**3. P1 — Aylık gönderim kuyruğa alınmadan çalıştı olarak işaretleniyor**

Kaynak: [scheduler_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/scheduler_service.py:217).

Aylık çalışma anahtarı kalıcı olarak yazıldıktan sonra `start_batch()` çağrılıyor. Kuyruk meşgulse bu çağrı başarısız oluyor, fakat aylık anahtar geri alınmıyor. Sonraki telafi döngüsü bu ayın işi yapılmış kabul ediyor.

**Doğrulama:** Bağlantı açık, önceki ayın taslakları mevcut, kuyruk meşgul senaryosu iki kez çalıştırıldı. Kuyruğu başlatma yalnız **bir kez** denendi; aylık anahtar yine de **2026-10** olarak kaldı. Gerçek mesaj gönderilmedi; kuyruk sonucu sahte olarak verildi.

**Öneri:** İşin bekliyor/çalışıyor/tamamlandı/başarısız durumları ayrı tutulsun. Kuyruğa alınamayan iş yeniden denenebilsin. Uygulama kapanması halinde gönderilmemiş alıcılar kalıcı kayıttan sürdürülsün. Aynı belge ve alıcıya başarılı gönderim tekrarının önüne iş anahtarıyla geçilsin.

**Kabul:** Kuyruk meşgul, uygulama yeniden başladı ve toplu gönderim yarıda kesildi senaryolarında iş kaybolmamalı; başarılı alıcıya gereksiz tekrar gitmemeli.

**4. P1 — Geçmiş KDV ile satır/gösterge KDV'si ayrışabiliyor**

Kaynaklar: [models.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/models/models.py:399), [work_orders.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/work_orders.py:129), [party_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/party_service.py:146).

`recalculate_totals()` kayıtlı `vat_rate` yerine her seferinde genel `VAT_RATE` sabitini yazıyor. `generate_makbuz()` parametre olarak oran almasına rağmen hesapta aynı sabiti kullanıyor. Ayrıca iş emri satırları, geçmiş dönem özetini değil doktorun bugünkü KDV tercihini kullanıyor.

**Doğrulama 1:** %20 verilerek yeniden hesaplanan örnek dönem %10 oldu. Bu deney herhangi bir yasal oran önermiyor; fonksiyonun aldığı oranı korumadığını gösteriyor.

**Doğrulama 2:** Ödeme hareketi bulunduğu için geçmiş özeti korunmuş bir doktorun KDV tercihi kapatıldı. Aylık özette KDV **75 TL**, aynı geçmiş işin satır gösteriminde **0 TL** oldu.

**Öneri:** Dönemin KDV tercihi ve oranı oluşturulma anında saklansın. Geçmiş dönem okumaları bu kaydı kullansın. Ayarın hangi tarihten itibaren geçerli olduğu açık olsun. Aylık KDV ile satır bazında yuvarlanmış KDV arasındaki fark da ortak politikayla yönetilsin.

**Kabul:** Doktorun bugünkü ayarı veya varsayılan oran değişince geçmiş dönem tutarları değişmemeli. Satır toplamları ile aylık belge arasındaki kuruş farkı açıklanmalı.

**5. P2 — Hazırlanmış e-Fatura kaydı güncel hesapla çelişebiliyor**

Kaynaklar: [einvoice_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/einvoice_service.py:137), [party_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/party_service.py:234).

Hazırlanan JSON belge bir anlık görüntü. İş emri değişince özet yenileniyor; mevcut hazırlık kaydı ise kendiliğinden geçersizleşmiyor. Arayüz güncel özet tutarını eski hazırlığın “Hazırlandı” durumuyla birlikte gösterebiliyor.

**Doğrulama:** KDV dahil **110 TL** için hazırlık oluşturuldu. İş emri değişince özet **220 TL**, kayıtlı belge **110 TL**, durum hâlâ **prepared** kaldı.

**Öneri:** Hazırlığa kaynak özeti ve doktor/satıcı bilgilerinin sürümü veya özeti eklensin. Kaynak değişirse durum “Güncelleme gerekli” olsun. Sağlayıcıya gönderme eklendiğinde bu kontrol zorunlu olmalı. Hazırlık numarası, numaranın ait olduğu yıl ve düzenleme tarihi politikası da entegratörle netleştirilmeli.

**Kabul:** Tutar, adres veya vergi bilgisi değişen belge güncel hazırlık sayılmamalı. Güncelleme sonrası numara/ETTN politikası belirli ve testli olmalı.

**6. P2 — Tek kur alanı EUR ve USD için yeterli değil**

Kaynaklar: [work_order_items.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/work_order_items.py:45), [reports_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py:39).

`exchange_rate_applied` bazı kayıtlarda EUR, bazı kayıtlarda USD kurunu tutuyor; rapor EUR dönüşümünde bu alanı EUR kuru kabul ediyor. Karışık EUR/USD iş emrinde USD kalemi geçmiş kur tablosundan yeniden hesaplanıyor. Kur tablosu düzeltilirse geçmiş kalem dökümü de değişiyor.

**Doğrulama 1:** 350 TL toplam, USD kuru 35 ve EUR kuru 40 örneğinde rapor **10 EUR** üretti; EUR karşılığı **8,75 EUR** olmalıydı.

**Doğrulama 2:** 10 USD kalemi önce **350 TL** görünüyordu. Geçmiş USD kuru 35'ten 37'ye düzeltilince aynı kalem **370 TL** ve ayrıca **−20 TL Fiyat düzeltmesi** oldu. İş emrinin toplamı 750 TL olarak korundu; sorun toplamın değil, geçmiş dökümün değişmesi.

**Ek sorun:** Kur hiç bulunamazsa rapor 1:1 dönüşüm kullanıyor. Bu, TODO'da da açık. Kayıt düşmek kullanıcıya yanlış EUR rakamını göstermeyi engellemiyor.

**Öneri:** Kalem başına kaynak para birimi, kaynak fiyat, uygulanan kur ve nihai TL tutarı saklansın. Eski kayıtta bulunmayan kur bilgisi uydurulmasın. EUR raporu iş için gerekli değilse kaldırılması en sade çözüm; gerekli ise eksik veriye “Hesaplanamadı” denmeli.

**7. P2 — Sunucu geçersiz iş emrini sıfır tutarla kabul ediyor**

Kaynak: [party_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/party_service.py:181).

Geçersiz tutar `None` olduğunda `or Decimal('0.00')` ile sıfıra çevriliyor. Hasta ve aparey zorunluluğu sunucuda aynı güçte uygulanmıyor.

**Doğrulama:** Hasta ve aparey boş, fiyat `abc` olan oturumlu POST isteği **302** ile başarı yönlendirmesi döndürdü ve boş hasta adlı kayıt veritabanına eklendi. HTML `required` normal kullanımı sınırlar, fakat servis doğrulamasının yerini tutmaz.

**Öneri:** Eksik, geçersiz ve bilinçli sıfır tutar ayrı ele alınsın. Hasta adı, işlem seçimi, metin uzunluğu, para sınırı ve kalem JSON yapısı ortak sunucu doğrulamasına bağlansın. Ücretsiz garanti işi açık bir iş kuralı olsun. Hatalı alanlar 422 ve alan altı mesajla dönsün.

**8. P2 — Tek bozuk hareket kaydı bütün “Son Hareketler” listesini boşaltabiliyor**

Kaynaklar: [audit_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/audit_service.py:201), [audit_service.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/audit_service.py:351).

Bazı alanlarda `new` listesi doğrudan `[0]` ile okunuyor. ORM silme kayıtlarında bu liste boş olabiliyor. Listeyi oluşturan dış fonksiyon tüm istisnaları yakalayıp `[]` döndürdüğünden kullanıcı “henüz kayıt yok” görebilir.

**Doğrulama:** `WorkOrder` silme kaydında `apparatus_type.new=[]` ile `format_audit_log()` **IndexError** verdi. Bu, veritabanındaki denetim geçmişinin silindiği anlamına gelmiyor; sunumdaki liste kaybolabiliyor.

**Öneri:** Eski/yeni değer okuyan güvenli yardımcı kullanılsın. Bir kaydın biçimlendirme hatası diğerlerini düşürmesin. İstisna kayda alınsın; kullanıcıya boş liste yerine kısmi sonuç veya hata durumu gösterilsin. Oluşturma kayıtlarında kalıcı kimliğin alınması da iyileştirilsin; `before_flush` anında yeni nesnenin kimliği bulunmayabiliyor.

**9. P2 — İş emri sayfalaması veritabanında yapılmıyor**

Kaynak: [work_orders.py](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/work_orders.py:123).

Filtrelenen bütün iş emirleri ORM nesnesi olarak yüklenip Python listesi içinde dilimleniyor. `Party.work_orders` gibi varsayılan `selectin` ilişkileri de ihtiyaç duyulmayan geçmişi yüklemeyi artırabilir. Tahsilat merkezi ve raporların da geniş veri okumaları var.

**Doğrulama:** 1.509 hayali kayıtla, 50 satırlık ilk sayfa için **1.509 WorkOrder nesnesi** yüklendi. Bu küçük yerel deney hızlıydı; ölçülen 0,095 saniye gerçek veriyle bir performans garantisi veya mevcut bir yavaşlık iddiası değildir. Doğrulanan sorun, maliyetin sayfa boyutuyla sınırlanmaması.

**Öneri:** Liste `LIMIT/OFFSET` veya `db.paginate` kullansın; özetler SQL `SUM/COUNT` sorgularında hesaplansın. Excel/PDF dışa aktarımı tüm sonucu isteyen ayrı yoldan geçsin. Genel ilişki yükleme politikası yerine ekran ihtiyacına göre veri seçilsin.

**Kabul:** Örneğin 10 bin kayıtta ilk sayfanın iş emri nesne sayısı 50 civarında kalmalı. Sorgu sayısı, bellek ve gecikme için ölçüm alınmalı.

**10. P2 — Kontroller ile gösterilen içerik bazı yerlerde uyuşmuyor**

- [İş emri görünüm seçicisi](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/work_orders/list.html:87): URL'de `gorunum` yokken tablo gösteriliyor, “Günlük defter” aktif işaretleniyor. Aynı varsayılan tek değişkenden okunmalı.
- [Tahsilat doktor seçicisi](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/static/js/app.js:623): ekranda ad, telefon veya vergi no ile arama vaat ediliyor; filtre yalnız `o.name` üzerinde çalışıyor ve veri kümesinde telefon/vergi no yok. Vaat edilen alanlar gerçekten aranmalı veya metin düzeltilmeli.
- [Genel bakış gösterge bağlantısı](/Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/dashboard/index.html:33): “Geçen ay” iş tutarından açılan bağlantı seçili yıl/ayı taşımıyor; iş emri listesi varsayılan bu aya açılabilir. Dönem bağlamı sonraki ekrana aktarılmalı.
- Bildirim panelinde tıklama okundu durumunu değiştirmiyor; bunun için ayrı tam sayfaya gitmek gerekiyor. Kısa panelde doğrudan okundu işaretleme kullanımını kolaylaştırır. Bu son madde ürün tercihi, muhasebe hatası değil.

**Tasarım değerlendirmesi**

Mevcut beyaz/nötr yüzeyler, indigo vurgu, sistem yazı tipi ve sağa hizalı tutarlar iyi bir temel. Baştan tasarım değişikliği önermiyorum. Asıl ihtiyaç bilgi sırası, işlem hızı ve daha az tekrar.

**Genel bakış:** Masaüstünde beş yapılacak kartı, dört finans göstergesi, son işler, borçlular, grafik, yoğunluk takvimi ve fişler aynı sayfada. Mobilde incelediğim içerik yaklaşık **3.237 px** yüksekliğindeydi. Bu uzunluk veri miktarına bağlı, fakat temel eylemlerin önüne çok sayıda kart girdiğini açıkça gösteriyor. Mobil üst bölümde “İş emri ekle” ve “Tahsilat al”, ardından bugün gereken 2–3 eylem yer almalı. Sorunsuz/sıfır uyarılar kompakt bir sağlık satırına çekilmeli. Grafikler ve takvim ikincil bölüm olmalı.

**Renk kullanımı:** Açık borçların tamamını kırmızı bantlarla sunmak normal ticari alacağı sürekli tehlike gibi gösterebilir. Kırmızı gecikmiş borç, başarısız gönderim ve gerçek hata için ayrılsın. Normal bakiye nötr, gecikme ayrıca etiketli olsun. Çok renkli gösterge şeritlerinde yalnız anlam taşıyan renkler korunsun.

**Doktor listesi:** Kart görünümü az sayıda doktor ve dokunmatik kullanım için iyi. Çok doktorla tahsilat taraması yapan kullanıcı için tablo daha verimli. Görünüm tercihi korunmalı; kartlar kaldırılmamalı. “İçe aktar / Bilgileri toplu güncelle / Geçiş aktarımı” üçlüsü üst başlığı kalabalıklaştırıyor. Bunlar açıklamalarıyla tek “Aktarım” menüsünde toplanabilir; ilk geçiş işlemi günlük ana eylem olmamalı.

**Doktor detayı:** Üst göstergede toplam açık bakiye, sağ kartta aynı bakiye; başlıkta cari ekstre, sekmede Ekstre, sağ kartta Ekstreyi incele ve içerikte tekrar cari ekstre bağlantısı var. Sağ hesap kartı tahsilat için korunmalı. Birincil bakiye burada verilebilir; üst şerit dönem neti/KDV/ödemesine odaklanabilir. Özet sekmesindeki genel “hesaplarınızı gözden geçirin” kartı yerine açık dönemler, son gönderim durumu ve eksik bilgiler gibi somut içerik gösterilmeli.

**Tahsilat merkezi:** Tek giriş noktası doğru karar. Ancak “Ödeme bekleyen dönemler” tablosundaki satırın “Tahsilat al” eylemi doktorun tüm hesabına gidiyor. Dönem bazlı satır ile doktor hesabı bazlı tahsilat arasındaki fark açık yazılmalı. Aynı doktorun çok sayıda dönemi için tekrar tekrar eylem göstermek yerine doktor bazlı liste, açılabilir dönem dökümü ve tek tahsilat düğmesi daha net olur.

**Tablolar:** Ortak bileşen genişletilmeli; bağımsız eski tablolar aşamalı taşınmalı. Sıfır seçimde görünen “0 satır seçildi / Seçimi kaldır” çubuğu kapatılabilir. İç içe sayfa ve tablo kaydırması dikkatle azaltılmalı. Mobil genel bakıştaki son işler tablosunun tutar sütunu yatay kaydırma gerektiriyor; sayfa yatay taşmasa bile tutar ilk bakışta görünmüyor. Bu alan mobilde doktor/hasta, işlem ve tutarı aynı kartta göstermeli.

**Hareket ve ses:** Sayısal tutarların sıfırdan sayması, çok sayıda satırın sırayla belirmesi ve her tahsilatta parçacık kutlaması günlük muhasebe akışında azaltılmalı. Kısa başarı mesajı, doğru fiş numarası ve görünür “geri al” daha değerli. Bildirim sesi sayfa açılışında okunmamış sayı varsa deneniyor; gerçekten yeni bir olay geldiğinde ve kullanıcı tercih ettiğinde çalması daha uygun. Klavye kısayolları ve azaltılmış hareket desteği korunmalı.

**Faturalanacaklar:** Belgenin resmi fatura olmadığı uyarısı yerinde. ETTN uzunluğu tabloyu kalabalıklaştırıyor; detay içinde veya kopyalama eylemiyle sunulabilir. Asıl görünür bilgi eksik alan, hazırlığın güncelliği ve sonraki eylem olmalı. Gerçek sağlayıcı bulunmaması, mevcut kapsam açıkça hazırlık olarak tanımlandığı için tek başına kod hatası değildir.

**Bildirimler:** Uyarı ve son hareket ayrımı yararlı; fakat doktorla ilgili tek iş işlemi iş emri, özet ve ödeme parçaları nedeniyle birden çok teknik kayıt üretebiliyor. Kullanıcıya olay düzeyinde özet sunulmalı. Bildirim listesi boşken son denetim zamanı gösterilmeli; hiç denetlenmemiş sistem “her şey yolunda” izlenimi vermemeli. Teknik denetim kayıtları yöneticinin ayrıntı ekranında kalabilir.

**Kod ve bakım önerileri**

- **Mimariyi koruyun.** Bu ölçek için React dönüşümü, mikroservisler veya PostgreSQL geçişi bir öncelik değil. Daha fazla araç günlük akışın doğruluğunu kendiliğinden artırmaz.
- **Finansal iş kurallarını merkezileştirin.** KDV; model, servis, rota ve Jinja yardımcısında tekrar ediliyor. Dönem hesabı, ödeme dağıtımı, bakiye ve belge toplamları ortak sonuç nesnelerinden üretilsin.
- **İş emri kalemlerini sürümlü yapılandırın.** Metin/JSON çift biçimi mevcut veriyi korumak için anlaşılabilir; yeni kayıtlarda doğrulanmış kalem şeması ve saklanan nihai TL tutarları kullanılmalı. Geçiş eski kayıtları sessizce yeniden fiyatlamamalı.
- **İşlem sınırını belirleyin.** Bazı servisler commit ediyor, bazıları yalnız flush ediyor. Tek iş akışının atomik olup olmadığını anlamak zorlaşıyor. İşlem sahibi açık olmalı; kısmi güncelleme ve tekrar istek senaryoları testlenmeli.
- **Sunucuda tekrar işlem koruması ekleyin.** JavaScript'in çift tıklamayı kapatması iyi; ağ tekrarı ve iki sekmeden gönderim için tahsilat/aktarım/gönderim isteklerinin işlem anahtarı olmalı. Bu ek koruma önerisidir; ayrı bir eşzamanlı veri bozulması bu incelemede üretilmedi.
- **Büyük dosyaları sorumluluğa göre düzenleyin.** `v6.css` yaklaşık 6.153, ortak JS 967, doktor rotası 891, tahsilat rotası 778 satır. Uzunluk tek başına hata değil; CSS katmanları, form davranışları ve finansal sorumluluklar ayrıştıkça değişiklik riski azalır. Üretilen CSS tek dosya kalabilir.
- **Tip kontrolünü gerçek çekirdeğe taşıyın.** Mypy'nin geçmesi iyi; tiplenmemiş fonksiyon gövdelerinin varsayılan olarak denetlenmediği görülüyor. Önce finans/gönderim/aktarım servislerine imza eklenip kontrol kademeli sıkılaştırılmalı.
- **Sessiz hata yakalamayı azaltın.** `except Exception: return []` gibi yollar, veri yok ile servis hatasını aynılaştırıyor. İstek kimliği ve hata kaydı korunmalı; kullanıcı eyleme geçebilmeli.
- **Tek tasarım kaynağı belirleyin.** `DESIGN.md` öneri olan teal/Geist yönünü açıkça tarif ediyor; çalışan arayüz indigo/sistem yazı tipi kullanıyor. Bu bilinçli ayrım sürüm etiketiyle korunmalı. `CLAUDE.md` içindeki eski sıcak palet ve README'deki “Windows betikleri henüz eklenmedi” ifadeleri güncel kodla eşitlenmeli.
- **Bağımlılık yönetimini sadeleştirin.** Mevcut `requirements` dosyaları sabitlenmiş; yeni `uv.lock` ise paket listesi içermeyen 3 satırlık bir dosya. CI requirements kuruyor. Pip veya uv için gerçek tek akış seçilmeli; bu haliyle lock dosyası kurulumu yeniden üretme güvencesi vermiyor.

**Güvenlik ve işletim**

Oturum izinleri, CSRF, bcrypt, üretim sırlarının kontrolü, SMTP şifreleme, SQLite yabancı anahtarları/WAL, doğrulanmış yedek ve portal belge sahipliği kontrolleri olumlu. Bu inceleme bir sızma testi veya mevzuat uygunluk onayı değildir.

v7.5'te hassas oturum sayfaları ve JSON yanıtları için önbellek politikası netleştirilmeli; ortak yanıtta `no-store` görünmüyor. CSP'deki `unsafe-inline` bağımlılığı, şablon içi scriptler ortak modüllere taşındıkça azaltılabilir. Öncelik mevcut fiyat ve işlem güvenilirliği sorunlarıdır.

Yedek dosyasının sağlam olması geri dönüş sürecinin tamamının doğrulandığı anlamına gelmez. Ayrı bir dizine geri yükleme, migration, giriş, bakiye karşılaştırması ve Türkçe PDF kabulü birlikte denenmeli. İkinci kopya alınamadığında yalnız log yerine yöneticiye durum gösterilmeli. `.env` ve şifreleme anahtarının kurtarma sürecine dahil edilmesi mevcut rehberle uyumlu biçimde doğrulanmalı.

Windows betikleri mevcut; hedef bilgisayar kabulü halen gerekli. Oturum kapalıyken/uykudayken görev davranışı, yeniden başlatma, tek süreç koruması, gerçek Neonize bağlantısı, yazdırma ve yedekten dönüş ayrıca görülmeli. Vergi oranı ve faturalama takvimi hakkındaki açık muhasebe kararları proje TODO'sunda yer alıyor; bu rapor bu kararları çözülmüş kabul etmiyor.

**İşlevsellik için eklenebilecekler**

Önce mevcut çekirdek düzeltildikten sonra şu küçük geliştirmeler değerlendirilebilir:

1. Laboratuvar günlük üretimi de bu uygulamadan yönetecekse “Alındı / Üretimde / Hazır / Teslim edildi” durumları. Finansal ödeme durumundan ayrı tutulmalı; birden fazla süreç gerekmedikçe ayrı kanban, takvim ve randevu modülü eklenmemeli.
2. Özel fiyat/indirim nedeni ve kaydı kimin değiştirdiği; fiyat farkları doktora anlaşılır biçimde açıklanabilmeli.
3. Garanti/tamir işini ilk işe bağlama. Sadece `is_remake` bayrağı neden ve tekrar oranını izlemeye yetmeyebilir; gerçek kullanım ihtiyacına göre eklenmeli.
4. Tahsilat hatırlatma tarihi ile borç yaşını ayırma. “60 günü aşan” dönem yaşını gösteriyorsa bunu açıkça adlandırmalı; gerçek vade takibi gerekiyorsa ayrıca tarih tanımlanmalı.
5. Doktor bazında avans/alacak bakiyesi ihtiyacı varsa bunun için ayrı iş kuralı. Mevcut akış borçtan fazla tahsilatı engelliyor; bu davranış yanlışlıkla kaldırılmamalı.

**Gereksiz veya ertelenmesi gerekenler**

Sıfır uyarıların büyük kartları, aynı bakiyenin çok kez vurgulanması, aynı ekstre için çok sayıda bağlantı, seçim yokken toplu işlem çubuğu, başlangıç aktarımının kalıcı birincil eylem olması ve muhasebe ekranında yoğun kutlama animasyonları sadeleştirilebilir. Genel bilgilendirme metinleri yerine somut sorun ve sonraki eylem tercih edilmeli.

Yeni dashboard grafikleri, yapay zekâ tahminleri, çok klinik desteği, kapsamlı hasta dosyası, randevu/klinik modülü ve sağlayıcı seçilmeden yazılan e-Fatura adaptörü v7.5'e yüklenmemeli. Doktor portalı gerçek kullanım planı yoksa ayarla kapalı kalabilir; hemen silmek gerekmez. Resmi belge olmadığı açıklaması kısaltılabilir, fakat kaybolmamalı.

**Önerilen v7.5 teslim sırası**

| Aşama | Somut çıktı | Çıkış koşulu |
|---|---|---|
| 1 — Finansal güvenilirlik | Fiyatı koruyan form, kalıcı fiş sayacı/iptal, dönem KDV'si, kur düzeltmeleri | Belirtilen yeniden üretim senaryoları testle korunur; geçmiş toplamlar değişmez |
| 2 — Kesintiden toparlanma | Kalıcı gönderim durumu, yeniden deneme, güncelliği kontrol edilen hazırlık, sunucu doğrulaması | Meşgul kuyruk ve yeniden başlatmada iş kaybolmaz; geçersiz kayıt oluşmaz |
| 3 — Günlük kullanım | Kompakt mobil başlangıç, sade doktor özeti, doktor odaklı tahsilat listesi, doğru filtreler | Ana iki eylem mobilde ilk ekranda; dönem ve görünüm bağlamı korunur |
| 4 — Teknik temizlik | SQL sayfalaması, dar veri yükleme, ortak hesap sonucu, CSS/JS düzeni | 10 bin kayıtla ilk sayfa yükü sınırlı; lint/format/mypy ve tüm testler geçer |
| 5 — Windows kabulü | Hedef bilgisayarda kurulum, WhatsApp, PDF, yedek ve geri yükleme tutanağı | Kullanıcı günlük işi tamamlar; doğrulanmış kopyadan hesapları geri açabilir |

**Sürüme eklenecek anlamlı regresyon testleri**

- Özel fiyatlı ve eski metinli iş emrini açıp değiştirmeden kaydetme.
- Kur tablosu veya katalog fiyatı değiştikten sonra geçmiş belgeyi yeniden okuma.
- Fiş iptalinden sonra yeni fiş; paralel iki tahsilat; aynı isteğin tekrar gönderilmesi.
- Kısmi tahsilat bulunan eski dönemde bugünkü KDV ayarının değiştirilmesi.
- Hazırlık oluşturma → iş emri/doktor bilgisi değiştirme → hazırlığın güncelliği.
- Aylık gönderimde meşgul kuyruk, süreç kapanması ve yarım kalmış alıcılar.
- Gerçek ORM silme kaydının son hareketler listesinde güvenle gösterilmesi.
- Geçersiz fiyat/boş hasta/bozuk kalem yapısının sunucuda reddedilmesi.
- Varsayılan görünümün aktif düğmeyle eşleşmesi; telefon/vergi no araması; seçili dönem bağlantısı.
- 10 bin iş emrinde sayfa yükünün bütün kayıtları ORM'e almaması.

**İnceleme görselleri ve deney kanıtı**

Görsellerdeki bütün kişi ve kurumlar hayalidir. Görseller, ürün kusurlarını göstermek için eklenmiş geçersiz kayıt gibi deney verileri de içerebilir; gerçek işletme verisini temsil etmez.

- [Masaüstü genel bakış](/Users/akifaydin/.codex/visualizations/2026/10/18/01a14f87-618d-7b80-b122-938c85d04037/v75-review/dashboard.png)
- [Mobil genel bakış ve bildirim paneli](/Users/akifaydin/.codex/visualizations/2026/10/18/01a14f87-618d-7b80-b122-938c85d04037/v75-review/notifications-mobile.png)
- [Doktor çalışma alanı](/Users/akifaydin/.codex/visualizations/2026/10/18/01a14f87-618d-7b80-b122-938c85d04037/v75-review/doctor.png)
- [İş emirleri](/Users/akifaydin/.codex/visualizations/2026/10/18/01a14f87-618d-7b80-b122-938c85d04037/v75-review/orders.png)
- [Faturalanacaklar](/Users/akifaydin/.codex/visualizations/2026/10/18/01a14f87-618d-7b80-b122-938c85d04037/v75-review/einvoice.png)
- [Fiyat formu dahil ilk deney sonuçları](/Users/akifaydin/.codex/visualizations/2026/10/18/01a14f87-618d-7b80-b122-938c85d04037/v75-review/results.json)
- [Kur, KDV ve sayfalama dahil ek deney sonuçları](/Users/akifaydin/.codex/visualizations/2026/10/18/01a14f87-618d-7b80-b122-938c85d04037/v75-review/results-extra.json)

İlk deney dosyasındaki eski iş emri hareket bağlantısı inceleme sırasında yerel değişiklikle düzeltilmiştir; bu nedenle güncel bulgulara alınmamıştır. Sonraki ek deneyler USD/EUR rapor hatasını, geçmiş KDV gösterim farkını ve 50 satırlık sayfada 1.509 nesnenin yüklenmesini ayrıca doğrulamıştır.
