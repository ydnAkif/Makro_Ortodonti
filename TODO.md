# Yapılacaklar · V8.2

Son güncelleme: 18 Ekim 2026. [V7 notları ve ekranlar](docs/V7.md).

## V6'da tamamlandı

- [x] Tahsilat fişi: numaralı fiş, bölünmüş ödemenin tek fişte izlenmesi, yazdırma/PDF, fiş düzeyinde geri alma; eski hareketler migration ile fişlere bağlandı.
- [x] Doktor cari ekstresi: tarih sıralı borç/alacak ve yürüyen bakiye, dönem seçimi, PDF ve WhatsApp gönderimi.
- [x] Nakit akışı: 12 aylık tahsilat, aylık hedef, alacak yaşlandırması, geçmiş tahsil oranlarından 30 günlük tahmin.
- [x] Kaçan işleri telafi: aylık özet, otomatik gönderim (ilk 7 gün), günlük hatırlatıcı ve yedek; ikinci yedek klasörü.
- [x] Yeni görsel dil (v6.css, tek stil dosyası), yeni kabuk ve genel bakış, koyu tema, PDF paleti.
- [x] V5 incelemesindeki yedi hata: Türkçe dosya adlı PDF'ler, KDV değişiminde kaybolan tahsilat, yarım silinen ödemeler, personelin özet silmesi, portal yönlendirme döngüsü, günlük görünüm hesapları, aralık dışı parametreler.

## V6.1 (17 Ekim 2026)

- [x] Açılır listelerde okun metnin üstüne binmesi giderildi (tüm form seçicileri).
- [x] Hesap özeti ekranı yeni tasarıma taşındı; dönem seçici, tek gösterge şeridi, kilitli dönem bilgisi.
- [x] Doktora giden PDF'lerde aparey ve ekstra işlemler tek listede, kalem kalem ve TL tutarıyla.
- [x] Doktor/dönem raporu PDF'lerinde taşan özet, yanlış rapor tarihi ve eksik "resmi fatura değildir" uyarısı düzeltildi.
- [x] Ulaşılamayan kod kaldırıldı: 10 JSON uç noktası + PDF kuyruğu, eski /patients yönlendirmeleri, toplu özet oluştur/sil, ayar sıfırlama ve tüm veriyi silme rotaları, kullanılmayan yardımcılar, `users.api_token_hash` sütunu (migration 20261018_02).

## V6.2 (18 Ekim 2026) · ayrıntı: docs/arsiv/V6.2.md

- [x] Cari ekstrede ay ortasında biten aralıkta KDV'nin görünmemesi (doktor alacaklı görünüyordu) düzeltildi.
- [x] İş emri formu: hata sonrası veri korunur, "Kaydet ve yenisini ekle", formda doktor seçimi, silmede 30 sn geri al.
- [x] İş emirleri sayfası güne göre gruplanmış deftere dönüştü; KDV hariç/KDV/KDV dahil şeridi.
- [x] Doktor bazında tek "Tahsilat al" ekranı, dağılım önizlemesi; ödeme fişinde işlem/KDV dökümü ve WhatsApp gönderimi.
- [x] Ay kapanışı ekranı (özet → kontrol → gönderim → yeniden dene).
- [x] Doktora dönük metinlerde "Ödeme/Ödenen".
- [x] Hareket ve kutlamalar; varlık önbelleği dosya zamanıyla sürümleniyor.

## V6.5 (18 Ekim 2026) · ayrıntı: docs/arsiv/V6.5.md

- [x] Türkçe tutar biçimi her yerde (`₺1.234,56`).
- [x] İkonlu, bağlantılı, eğilim rozetli ve renkli gösterge şeridi tüm sayfalarda; bildirim yığını, sekmeler, numaralı sayfalama.
- [x] Toplu tahsilat / toplu özet silme, borçlu filtresi, katalogda satır içi kaydet, ⌘K komutları, doktor zaman çizelgesi, genel bakış grafikleri.

## V7 (18 Ekim 2026) · ayrıntı: docs/V7.md

- [x] Waitress `serve.py`, PowerShell kurulum/başlangıç/Görev Zamanlayıcı/yedek betikleri; Windows rehberi.
- [x] İki seviyeli daraltılabilir menü; doktor sekmeleri ve yapışkan hesap kartı; yapılacak kartları ve dönem seçimi.
- [x] Ortak sıralanabilir, sütun tercihli, seçilebilir tablolar; mobil kart satırları; genel bakıştaki büyük boşluğun giderilmesi.
- [x] WhatsApp, Ayarlar, Raporlar, portal ve formlarda ortak tasarım; açık/koyu ve 390/1440 px görsel kontroller.
- [x] Doktor bilgisi Excel önizleme/onay aktarımı; bildirim merkezi; hızlı not/hatırlatma; iş emri kopyalama; son açılanlar ve Alt+Enter.
- [x] Tek sorguda toplu bakiyeler, route dosyalarının ayrılması ve eski stil kurallarının temizliği.
- [x] Sağlayıcısız UBL-TR hazırlık modeli, numara/ETTN/durum ve Faturalanacaklar; nötr alan migration'ı.
- [x] Gerçek yedeğin kopyasında 237 bakiye ve sağlayıcı alanı korunumu; sıfırdan kurulum testi.
- [ ] Windows hedef cihaz kabulü (betikler, görevler, Neonize/WhatsApp, DejaVu PDF) — **Windows'ta denenmedi**.

## V7.1 Arayüz ve Akış Sadeleştirmesi (18 Ekim 2026)

- [x] **Tahsilat Al Konsolidasyonu:** Ay Sonu menüsündeki mükerrer Tahsilatlar rotası kaldırıldı; Günlük menüsündeki "Tahsilat al" tüm ödeme süreçlerinin (bekleyenler, tahsil edilen fişler, doktor özetleri) tek merkezi haline getirildi.
- [x] **Sayfa Başlık Eylemleri:** Tüm sayfa başlıklarına Hızlı Arama (`⌘K`) ve Bildirim Merkezi açılır paneli entegre edildi; butonların dairesel ve tutarlı tasarımı güvenceye alındı.
- [x] **Nötr Renk Paleti ve Tablo Yenilemesi:** Eski sarımtırak/bej zemin ve kirli zebra şeritleri temizlendi; saf beyaz (`#ffffff`), duru açık gri başlıklar (`#f8fafc`) ve nötr çizgilerle modern tablo tasarımı uygulandı.
- [x] **Mobil ve Dar Ekran İyileştirmeleri:** Doktor kartı butonlarının taşması önlendi; e-Fatura ve toolbar filtre formlarının hizalamaları düzeltildi.
- [x] **Regresyon ve Akış Testleri:** 56 test ile kart yerleşimi, tahsilat iş akışları ve bildirim entegrasyonu doğrulandı.

## V7.2 Bildirim Merkezi ve İşlem Geçmişi (18 Ekim 2026)

- [x] **Çift Sekmeli Bildirim Paneli:** Zil simgesi (Notification Dock) "Uyarılar" ve "Son Hareketler" olarak iki sekmeye ayrıldı; Bootstrap pill ve segmented kontrol ile akıcı geçiş sağlandı.
- [x] **Kritik Sistem Uyarıları:** 6 operasyonel risk durumu (WhatsApp bağlantısı, başarısız gönderimler, 60 günü aşan borçlar, eksik hesap özetleri, yedekleme gecikmesi ve eski kurlar) "Uyarılar" sekmesinde korundu.
- [x] **Son Hareketler (AuditLog Entegrasyonu):** `AuditLog` tablosundaki son 10 işlem kullanıcı dostu başlıklar ve doğrudan ilgili detay sayfalarına yönlendiren bağlantılarla (tahsilatlar `/payments/`, iş emirleri `/parties/work-orders`, doktor kayıtları `/parties/<id>`, ayarlar `/settings/`) "Son Hareketler" sekmesinde listelendi.
- [x] **WhatsApp ve Ayar Durum Bildirimleri:** WhatsApp otomatik gönderim ve ödeme hatırlatıcı switch'lerinin açılıp kapatılması gibi kullanıcı eylemleri açıklayıcı metinlerle işlem geçmişine yansıtıldı.
- [x] **Navigasyon ve Yenileme Koruması:** Bildirim panelindeki denetle butonunda `request.referrer` koruması sağlanarak kullanıcının bulunduğu sayfadan ayrılmadan bildirimleri tazelemesi sağlandı.
- [x] **Birim ve Entegrasyon Testleri:** `tests/test_notification_dock_audit_logs.py` test paketi ile sekme yapıları, işlem formatlamaları ve yetkilendirme kontrolleri doğrulandı.

## V7.3 · Doğruluk düzeltmeleri

- [x] Özel fiyatı koruyan form ve açık yeniden hesaplama; kalem/kur geçmişi.
- [x] Atomik fiş sayacı, iptal geçmişi ve ana tahsilatta tekrar istek koruması.
- [x] Dönem KDV'si ve eksik kura açık EUR raporu.
- [x] Kalıcı yeniden denenebilir gönderim kilidi ve hazırlık güncelliği.
- [x] Sunucu doğrulaması, sağlam denetim, SQL sayfalaması ve ekran hataları.
- [x] Migration ve regresyonlar; [V7_3.md](docs/V7_3.md).

## V7.5 · Günlük kullanım ve anlaşılır hareket geçmişi

- [x] Animasyonlar, bildirim merkezi, arama ekranı ve klavye kısayolları kullanıcı tercihiyle korundu.
- [x] Son hareketlerde katalog JSON'u yerine işlem adları; doktor/hasta/dönem bağlamı, doğru detay bağlantıları ve yeni kayıt kimlikleri.
- [x] Teknik kayıtlar günlük hareket listesinden ayrıldı; tahsilat parçaları ve iş emrinin otomatik özet güncellemeleri aynı istek içinde tek olayla temsil edilir. Tam denetim geçmişi korunur.
- [x] Bildirim panelinden okundu/okunmadı işlemi, iki zilin birlikte güncellenmesi ve son başarılı denetim zamanı.
- [x] Mobilde kısa gündem, kompakt bağlantı/yedek durumu, açılabilir grafikler; ana iki eylem ilk ekranda.
- [x] Doktor bazlı tahsilat ve açılabilir dönem dökümü; dönem bazlı toplu işlemler korunur. Filtreler tüm sekmelerde kullanılabilir.
- [x] Doktor özetinde açık dönemler ve son gönderim; aktarım menüsü ve ETTN ayrıntısı. [V7_5.md](docs/V7_5.md).

## Canlıya geçiş · 1 Ocak 2027 (Windows)

- [x] **Excel aktarımı:** Doktorlar → Geçiş aktarımı (başlık adına göre sütun tanıma, önizleme, mükerrer koruması, şablon). Sahibin gerçek dosyası gelince önizlemede denenmeli; tanınmayan başlık varsa `HEADER_ALIASES`'a eklenir. Aktarımdan önce `db-tools backup`.
- [x] **Doktor bilgileri aktarımı:** başlık tanıma, önizleme ve onayla e-posta, TCKN/VKN, vergi dairesi ve fatura ünvanı güncelleme. Gerçek dosya sahibi tarafından denenmeli.
- [ ] **Geçiş temizliği:** gerçek veritabanındaki deneme iş emri ve özetin yedek alınarak temizlenmesi.
- [x] **Windows kurulum araçları:** Waitress, oturum açılışı ve gece yedeği betikleri hazır.
- [ ] **Windows kabulü:** sahibin bilgisayarında kurulum, oturum/uyku/yedek, WhatsApp ve Türkçe PDF denemesi; [rehber](docs/WINDOWS.md).
- [ ] **Aylık gönderim:** otomatik WhatsApp gönderimini açıp Şubat 2027'nin ilk günlerinde ilk gerçek gönderimi izlemek.

## e-Fatura

- [x] Kapsam: resmi fatura yalnızca KDV uygulanan doktorlara.
- [ ] Entegratör seçimi (sahip): **dinamik IP ile çalışmalı** (IP kısıtlaması olmadan API anahtarı/token). Öneri Turkcell e-Şirket; alternatif Paraşüt.
- [ ] Mali müşavire sorulacak: aylık toplu faturanın 7 gün kuralıyla uyumu, doğru KDV oranı (uygulama %10 kullanıyor).
- [x] Entegratörden bağımsız hazırlık çekirdeği: UBL-TR alan modeli, numara/ETTN/durum, protokol ve sahte sağlayıcı testleri.
- [ ] Seçilen sağlayıcıyla mükellef sorgusu, imzalı XML ve güncel GİB XSD/Schematron doğrulaması; test faturası olmadan adaptör yazılmaz.
- [ ] Seçilen entegratör için bağlantı katmanı; test ortamında gerçek fatura kesilip doğrulanmadan canlıya alınmaz.

## Diğer

- [x] Tutarları Türkçe biçimde (`₺1.234,56`) göster (v6.5).
- [x] Eksik kurda 1:1 dönüşüm kaldırıldı; EUR raporu eksikliği açıkça gösterir (v7.3).
- [ ] Aparey/ekstra kayıtlarını veri kaybettirmeyen bir migration ile yapılandırılmış JSON alanına taşımanın gerekliliğini değerlendir.

Yeni ayar, gösterge veya ekran yalnızca somut kullanım ihtiyacıyla eklenir. %90 CI kapsam eşiği korunur.

## V8.0 · Sadeleştirme ve canlıya hazırlık (18 Ekim 2026) · ayrıntı: docs/V8.md

- [x] Mobil arayüz ve mobil testler kaldırıldı; testler paralel (~1 dk) ve "test en sonda" kuralı.
- [x] Ödeme önce en eski borca (açılış borcu → en eski ay); tahsilatlı ayda hasta adı/not düzeltme; tahsilatlı ayın KDV'si korunur.
- [x] Sade tahsilat ekranı ve "Ödenecek işlemler"; onay pencerelerinin yanlış türü (sil → WhatsApp) düzeldi.
- [x] Bildirim merkezi (bütün gecikmiş borçlar, ses yalnız yeni uyarıda), kullanım sayacı.
- [x] e-Fatura taslak görünümü/silme/toplu hazırlama ve ayar; e-posta 465/Gmail/test düğmesi.
- [x] Ayarlar: hatırlatma ve uyarılar, sistem, sıfırlama, güvenli geri yükleme, dosyadan geri yükleme, klasör seçici.
- [x] Bütün ekranları tıklayarak hata avı (docs/V8_1_QA.md).
- [x] CSS sadeleştirmesi birleştirildi (piksel karşılaştırmalı).
- [x] Excel geçiş provası ve 1 Ocak kontrol listesi (docs/GECIS.md).

## V8.2 · sıradakiler · komutlar: docs/V8_2_PROMPTS.md

- [ ] Gerçek Excel kopyasıyla geçiş önizlemesi (1 Ocak'tan önce).
- [ ] Windows bilgisayarda kabul (sahibiyle).
- [ ] Personel rolüyle tur; gerçek WhatsApp/e-posta gönderimleri.
- [ ] e-Fatura entegratörü (seçildikten sonra).
- [ ] Kullanım sayacına göre sadeleştirme (Şubat 2027).
- [ ] Küçük bakım: hedef formu tek yerde, sqlite tarih uyarıları, kullanılmayan CSS.
