# Makro Ortodonti — Kapsamlı Proje Analizi, Eksikler ve Geliştirme Yol Haritası

> **İncelenen Sürüm**: `v3.1.2`  
> **Kapsam**: Tüm veri modelleri, domain servisleri, HTTP rotaları, arka plan kuyrukları, zamanlayıcılar, şablonlar, önyüz (JS/CSS) ve dokümantasyon.

Bu doküman, projenin mevcut durumunu dört ana başlık altında inceler:
1. **Kritik Eksikler ve Hatalar (Bugs & Shortcomings)** — Çalışma zamanı hataları, finansal hesaplama sapmaları ve kırık özellikler.
2. **Gereksiz Sayılacak İşlemler ve Ölü Kodlar (Redundant & Dead Operations)** — Performansı düşüren bloklayıcı çağrılar, hiç çağrılmayan servisler ve eski sürümlerden (v1/v2) kalan atıl yapılar.
3. **Geliştirilmesi Gereken Yönler (Improvements)** — Mimari tutarlılık, ölçeklenebilirlik, arayüz ve operasyonel iyileştirmeler.
4. **Aklınıza Gelmeyebilecek Noktalar (Blind Spots & Edge Cases)** — Günlük laboratuvar işleyişinde ileride sorun çıkarabilecek uç durumlar.

---

## 🔴 1. Kritik Eksikler ve Hatalar (Öncelikli Düzeltilmesi Gerekenler)

### 1.1. Raporlarda Ciro Çift Sayımı (Double-Counting) ve Devreden Borç Tahsilatı Eksikliği
* **Dosyalar**: [`app/services/reports_service.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py#L217-L227), [`app/services/reports_pdf_service.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_pdf_service.py#L180-L205)
* **Sorun 1 — Çift Sayım (`issued_try` / `issued`)**:
  * `v3.0` mimarisinde her iş emri (`WorkOrder`) kaydedildiğinde [`PartyService.create_work_order`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/party_service.py#L140-L185) otomatik olarak o ayın `Makbuz` kaydını oluşturur veya günceller.
  * Ancak [`build_period_overview`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py#L217-L227) ve [`build_monthly_trend`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py#L484-L496) fonksiyonları, dönem cirosunu hesaplarken **hem `WorkOrder.total_price` toplamını hem de `Makbuz.grand_total` toplamını birbiriyle topluyor**. Bu nedenle Raporlar sayfasındaki *"Toplam İş"* kartı ve *Ciro & Tahsilat Trendi* grafiğindeki ciro çizgisi gerçek tutarın **2 katını** göstermektedir.
* **Sorun 2 — `PartyPayment` (Açılış Borcu Tahsilatları) Raporlarda Yok**:
  * Hekimlerin devreden açılış borcuna (`previous_balance`) yapılan tahsilatlar `PartyPayment` tablosunda tutuluyor.
  * `reports_service.py` içindeki [`build_period_overview`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py#L219-L237), [`build_daily_rows`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py#L291-L321), [`build_monthly_trend`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py#L488-L502) ve [`build_doctor_summaries`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py#L343-L378) yalnızca `MakbuzPayment` tablosunu sorguluyor; `PartyPayment` tahsilatları raporlara hiç yansımıyor.
* **Sorun 3 — KDV Özeti (`VATSummary`) Net/Brüt Hatası**:
  * [`build_vat_summary`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_service.py#L426-L428) içinde hem `gross` hem de `net` alanına `m.subtotal` atanmış (`gross = money(m.subtotal)`). Brüt tutar `m.grand_total` (`subtotal + vat_amount`) olmalıdır.
* **Sorun 4 — Doktor Raporu PDF'inde Çift "Durum" Sütunu**:
  * [`generate_doctor_report_pdf`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/reports_pdf_service.py#L182) içinde tablo başlıkları `("Dönem", "Durum", "Toplam (₺)", "Tahsil (₺)", "Kalan (₺)", "Durum")` şeklinde tanımlanmış; aynı satırda 2. ve 6. sütunlarda `status_tr` iki kez basılıyor.

### 1.2. KVKK Veri Dışa Aktarma (`export_party`) Çalışma Zamanı Hatası (`500 AttributeError`)
* **Dosyalar**: [`app/routes/privacy.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/privacy.py#L32-L97), [`app/services/audit_service.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/audit_service.py#L16)
* **Sorun**:
  * [`export_party`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/privacy.py#L32-L70) fonksiyonu `WorkOrder` ve `Makbuz` kayıtlarını JSON'a dönüştürürken `v3.0` öncesinde kaldırılmış olan `wo.order_date`, `wo.delivery_date`, `wo.price_eur` ve `m.period_year`, `m.period_month`, `m.total_eur`, `m.total_try` özniteliklerine erişmeye çalışıyor. İş emri veya hesap özeti olan herhangi bir hekim için bu uç nokta çağrıldığında **`AttributeError` (HTTP 500)** fırlatır.
  * [`anonymize_party`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/privacy.py#L73-L97) açık borç kontrolünde yalnızca `Makbuz.status != "paid"` kontrolü yapıyor; hekimin ödenmemiş açılış borcunu (`party.previous_balance_outstanding > 0`) kontrol etmiyor ve `first_name` / `last_name` alanlarını temizlemiyor.
  * [`REDACTED_FIELDS`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/audit_service.py#L16) kümesinde `api_token_hash` ve `smtp_password` yer almıyor.

### 1.3. `Cmd + K` Hızlı Arama Paleti Çalışmıyor & DOM XSS Açığı
* **Dosyalar**: [`app/static/js/app.js`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/static/js/app.js#L416-L433), [`app/routes/api.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/api.py#L112-L124), [`app/templates/parties/work_order_form.html`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/parties/work_order_form.html#L204)
* **Sorun**:
  * `app.js` içindeki komut paleti `/api/v1/parties?q=...` adresine istek atıyor ancak [`list_parties`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/api.py#L112-L124) `q` parametresini tamamen yok sayıp alfabetik ilk 8 doktoru döndürüyor. Kullanıcı ne yazarsa yazsın hep aynı 8 hekim listeleniyor.
  * Arama kutusunda *"Doktor, hasta veya iş emri ara..."* yazmasına rağmen uç nokta hasta veya iş emri araması yapmıyor.
  * [`app.js` satır 428](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/static/js/app.js#L428)'de `a.innerHTML = '<div><strong>' + item.name ...` ile HTML escape edilmeden DOM'a yazılıyor (DOM XSS riski).
  * [`work_order_form.html` satır 204](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/parties/work_order_form.html#L204)'teki `normalizeText` fonksiyonunda Türkçe `ı -> i` (`\u0131`) dönüşümü unutulmuş (oysa `app.js` içinde var).

### 1.4. Hekim Ekleme / Güncelleme Rotalarının `PartyService`'i Bypass Etmesi
* **Dosyalar**: [`app/routes/parties.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/parties.py#L409-L426), [`app/services/party_service.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/party_service.py#L64-L128)
* **Sorun**:
  * [`PartyService.update_party`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/party_service.py#L108-L120) içinde hekimin `applies_kdv` ayarı değiştirildiğinde mevcut hesap özetlerinin (`Makbuz`) KDV tutarlarını yeniden hesaplayan kritik iş mantığı var.
  * Ancak [`parties.py` içindeki `edit_party`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/parties.py#L805-L831) ve [`add_party`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/parties.py#L409-L426) rotaları `PartyService`'i hiç çağırmayıp `Party` nesnesini doğrudan güncelliyor!
  * **Sonuç**: Arayüzden bir doktorun *"KDV Uygulanır"* kutucuğu işaretlendiğinde veya kaldırıldığında, o doktorun mevcut dönem hesap özetlerindeki KDV tutarları güncellenmiyor. Ayrıca aynı isim ve telefonla mükerrer doktor eklendiğinde `uq_party_identity` kısıtı yakalanmadığı için kullanıcıya anlamlı bir mesaj yerine 500 hatası dönebiliyor.

---

## 🧹 2. Gereksiz Sayılacak İşlemler ve Ölü Kodlar

### 2.1. Her HTTP İsteğinde Bloklayıcı Kur Thread'i (`t.join(timeout=5)`) ve Context Processor Sorgusu
* **Dosyalar**: [`app/services/exchange_service.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/exchange_service.py#L221-L242), [`app/__init__.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/__init__.py#L156-L185)
* **Sorun**:
  * `@app.before_request` kancası her HTTP isteğinde [`ensure_daily_rate()`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/exchange_service.py#L221-L242) çağırıyor. Günün ilk isteğinde (veya internet kesikken 15 dakikada bir) arka plan thread'i başlatıp hemen alt satırda **`t.join(timeout=5)`** ile ana HTTP isteğini 5 saniyeye kadar blokluyor!
  * Ayrıca [`inject_globals`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/__init__.py#L168) her sayfa render'ında [`get_rate_health()`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/exchange_service.py#L245-L263) çağırarak veritabanına ek sorgu atıyor (diğer ayarlar `_SETTINGS_CACHE` ile önbelleğe alınırken kur sağlığı önbelleğe alınmamış).
  * **Çözüm**: Kur çekme işlemi `t.join()` olmadan gerçek asenkron yapılmalı, `scheduler_service.py` içine günlük sabah kur çekme işi eklenmeli ve `get_rate_health()` sonucu `_RATE_CHECK_STATE` içinde önbelleklenmelidir.

### 2.2. Hiç Kullanılmayan `PdfQueue` Arka Plan Servisi
* **Dosyalar**: [`app/services/pdf_queue.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/pdf_queue.py), [`app/__init__.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/__init__.py#L235)
* **Durum**: `PdfQueue` servisi uygulama açılışında başlatılıyor ancak **hiçbir rota veya servis `PdfQueue.submit()` metodunu çağırmıyor**. Tüm PDF indirme ve WhatsApp gönderim işlemleri PDF'i senkron üretiyor. Ya toplu PDF işlemlerinde kullanılmalı ya da gereksiz karmaşıklık yaratmaması için kaldırılmalıdır.

### 2.3. Hiç Kullanılmayan SMTP / E-posta Altyapısı ve Ayar Paneli
* **Dosyalar**: [`app/services/email_service.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/email_service.py), [`app/templates/settings/index.html`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/settings/index.html#L45-L92), [`app/routes/settings.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/settings.py#L96-L115)
* **Durum**: Ayarlar sayfasında 6 alanlık büyük bir *"E-posta gönderimi (SMTP)"* formu, şifreleme mantığı ve `email_service.py` mevcut; fakat uygulama içinde **e-posta gönderen tek bir yer bile yok** (`get_smtp_config()` hiçbir yerde çağrılmıyor). Kullanıcının kafasını karıştıran bu ölü panel ya kaldırılmalı ya da gerçekten e-posta ile hesap özeti / yedek raporu gönderimine bağlanmalıdır.

### 2.4. Eski Sürümlerden (v1 / v2) Kalan Atıl Ayarlar, Rotalar ve Şablon Hesaplamaları
* **Ayarlar sayfasındaki ölü alanlar** ([`settings/index.html`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/settings/index.html#L18-L24), [`models.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/models/models.py#L223-L228)):
  * *"Fatura ön eki (`invoice_prefix`)"*, *"Fatura dip notu (`invoice_footer_text`)"*, `invoice_next_number`, `currency_symbol_eur`, `currency_symbol_try` alanları veritabanında ve ayarlar ekranında duruyor ama hiçbir PDF veya ekranda kullanılmıyor.
* **Taslak (Draft) döneminden kalan ölü kodlar**:
  * [`makbuzlar.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/makbuzlar.py#L140-L248) içinde `resolve_makbuzlar_query` fonksiyonu her sayfa yüklemesinde `preparation_count`, `draft_count`, `awaiting_payment_count`, `paid_count`, `deletable_count`, `grand_total_apparatus`, `grand_total_extra` hesaplıyor; ancak [`makbuzlar/list.html`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/makbuzlar/list.html) bu değişkenlerin hiçbirini kullanmıyor.
  * Ayrıca [`resolve_makbuzlar_query` satır 189](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/makbuzlar.py#L189)'da devreden bakiye hesabı için **veritabanındaki tüm yılların tüm `Makbuz` kayıtları** belleğe çekiliyor (`select(Makbuz)` filtresiz!).
  * [`scheduler_service.py`](file:///Users/akroortodonti/app/services/scheduler_service.py) içindeki `_generate_monthly_drafts` (her ayın 1'i 06:00'da çalışan iş) artık `PartyService` her iş emri eklendiğinde özeti anında oluşturduğu için büyük ölçüde işlevsizdir.
* **PDF Miras Kodu Tekrarı**:
  * [`BasePDF`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/base_pdf.py#L61-L111) içinde `draw_header_banner` ve `draw_footer_bar` tanımlanmış ama `MakbuzPDF` ve `ReportPDF` kendi `header()`/`footer()` metodlarını baştan yazarak bu metodları hiç çağırmıyor.
* **Modeldeki Atıl Sütunlar**:
  * [`Party`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/models/models.py#L36-L86) modelindeki `PartyType.PATIENT`, `DENTIST_CUSTOMER`, `COMPANY_CUSTOMER` enum değerleri ile `first_name`, `last_name`, `date_of_birth`, `treatment_status`, `contact_person`, `contact_phone`, `referred_by_id` sütunları `v3.0` sonrasında hiçbir yerde kullanılmıyor.
  * [`app/routes/patients.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/patients.py) yalnızca `/parties/` adresine redirect yapıyor.
* **Dark Mode Bozan Inline CSS**:
  * [`makbuzlar/list.html` satır 14-144](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/makbuzlar/list.html#L14-L144) arasında 130 satırlık inline `<style>` bloğu var ve `#ffffff !important` / `#0f172a !important` kullanarak **Hesap Özetleri sayfasında Dark Mode'u tamamen bozuyor**.

---

## 🛠️ 3. Geliştirilmesi Gereken Yönler

1. **Kullanıcı & Personel (Staff) Yönetim Ekranı ve Şifre Değiştirme**:
   * Sistemde `admin` ve `staff` rolleri ([`app/authz.py`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/authz.py)) mevcut, fakat **yeni personel hesabı açmak, mevcut personeli pasife almak veya giriş yapmış kullanıcının kendi şifresini değiştirmesi için hiçbir arayüz veya CLI komutu yok**. Ayarlar altına *"Kullanıcı Yönetimi"* sekmesi ve `flask db-tools create-user` CLI komutu eklenmeli.
2. **Pasif (Arşivlenmiş) Doktorları Görüntüleme ve Geri Aktifleştirme**:
   * Doktor silindiğinde (`delete_party`) `is_active = False` yapılıyor (soft-delete). Ancak [`list_parties`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/parties.py#L53) yalnızca `is_active == True` olanları listelediği için, yanlışlıkla pasife alınan bir doktoru arayüzden bulup geri aktifleştirmenin yolu yok (üstelik aynı isim/telefonla yeni kayıt açmaya çalışınca `uq_party_identity` veritabanı kısıtına takılır). Doktorlar listesine **"Aktif / Pasif / Tümü"** filtresi ve **"Yeniden Aktifleştir"** butonu eklenmeli.
3. **İş Emirleri ve Hesap Özetlerinde Sayfalama (Pagination)**:
   * `/parties/work-orders` (`view=all` veya `view=year`) ve `/makbuzlar` sayfaları eşleşen tüm kayıtları tek seferde belleğe ve DOM'a yüklüyor. Yıllık binlerce iş emrine ulaşıldığında sayfa açılışı yavaşlayacaktır. Server-side pagination (`page`, `per_page`) eklenmeli.
4. **Denetim Kayıtları (`/privacy/audit`) ve KVKK Arayüzü**:
   * [`privacy/audit.html`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/templates/privacy/audit.html) yalnızca 11 satırlık ham bir tablo; `changes_json` (eski/yeni değer farkları), `ip_address` veya filtreleme yok ve sol menüden/Ayarlar'dan hiçbir link verilmemiş.
   * Doktor detay sayfasında KVKK Veri Dışa Aktarma (`/privacy/parties/<id>/export`) veya Anonimleştirme (`/privacy/parties/<id>/anonymize`) için arayüz butonu bulunmuyor.
5. **Dokümantasyon Tutarsızlıkları**:
   * [`pyproject.toml` satır 52-55](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/pyproject.toml#L52-L55)'te `mypy`'nin CI dışında tutulduğunu söyleyen eski yorum güncellenmeli (CI'da zorunlu).
   * [`app/routes/auth.py` satır 31](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/routes/auth.py#L31)'de var olmayan `purge-old-login-logs` CLI komutuna yapılan atıf düzeltilmeli.

---

## 💡 4. Aklınıza Gelmeyebilecek Noktalar (Blind Spots)

1. **Muhasebe İçin Excel / CSV Dışa Aktarma (Export)**:
   * Sistemde Excel'den doktor ve tedavi **içe aktarma (import)** var, ancak İş Emirleri, Aylık Hesap Özetleri, Tahsilat Hareketleri ve KDV Raporu için **Excel (`.xlsx`) / CSV dışa aktarma yok**. Mali müşavirler ve laboratuvar sahipleri PDF yanında filtrelenmiş tabloları Excel olarak indirmeye sıkça ihtiyaç duyar.
2. **Döviz Kuru Kaynak Etiketi (`source="ecb"`) ve Çift Para Birimli İş Emirleri**:
   * [`fetch_and_store_rate`](file:///Users/akifaydin/Developer/Projects/Makro_Ortodonti/app/services/exchange_service.py#L202) kuru TCMB yedeğinden çekse bile veritabanına `source="ecb"` olarak kaydediyor. Hangi gün ECB, hangi gün TCMB kullanıldığı doğru kaydedilmeli.
   * Bir iş emrinde hem EUR aparey hem USD ekstra işlem seçildiğinde `WorkOrder.exchange_rate_applied` yalnızca EUR kurunu saklıyor; raporlardaki `_wo_to_eur` dönüşümü ise tüm TL toplamını EUR kuruna bölüyor.
3. **Yedekten Geri Yükleme (`restore`) Komutu ve WAL Güvenliği**:
   * Yedek alma (`flask db-tools backup`) çok iyi kurgulanmış; fakat acil bir durumda yedeği geri yüklerken SQLite `-wal` ve `-shm` dosyalarını güvenli şekilde temizleyip doğrulayarak geri yükleyen bir **`flask db-tools restore <yedek_dosyasi>`** CLI komutu yok. Elle dosya kopyalanırsa eski `-wal` dosyası yeni yedeği bozabilir!
4. **Açılış Borcu (`previous_balance`) Tahsilatın Altına Düşürüldüğünde Sessiz Maskeleme**:
   * Bir hekimin `10.000 ₺` açılış borcuna `6.000 ₺` tahsilat (`PartyPayment`) yapıldıktan sonra, hekim düzenleme ekranından açılış borcu yanlışlıkla `4.000 ₺`'ye düşürülürse `previous_balance_outstanding` `max(0, ...)` nedeniyle `0 ₺` gösteriyor ve `2.000 ₺` fazla tahsilat sessizce gizleniyor. Düzenleme sırasında `previous_balance >= previous_balance_collected` doğrulaması yapılmalı.
5. **İş Emri Formunda Hızlı "Son İş Emrini Kopyala / Tekrarla" veya Tamir/Garanti İşareti**:
   * Ortodonti laboratuvarlarında aynı hastaya veya aynı hekime benzer apareyler sıkça girilir ya da ücretsiz **"Tamir / Garanti / Yeniden Yapım (Remake)"** iş emri açılır. Sıfır fiyatlı iş emirlerinin "Ücretsiz Tamir/Garanti" mi yoksa fiyat girilmeyi unutulmuş bir iş mi olduğunu ayırt eden bir işaret (`is_remake` / `is_warranty`) hem gelir kaçaklarını önler hem de laboratuvarın yeniden yapım (fire) oranını raporlamayı sağlar.

---

## 📋 Önerilen Uygulama Sırası (Fazlar)

| Faz | Odak | Kapsam |
| :--- | :--- | :--- |
| **Faz 1 (Acil Hata Düzeltmeleri)** | Veri & Hesap Doğruluğu | 1) `reports_service.py` ciro çift sayımı, `PartyPayment` tahsilatları ve `VATSummary` düzeltmesi, 2) `privacy.py` KVKK `export_party` / `anonymize_party` düzeltmesi, 3) `parties.py` rotalarının `PartyService` ile birleştirilmesi (`applies_kdv` senkronizasyonu), 4) `Cmd+K` arama API'si ve XSS düzeltmesi. |
| **Faz 2 (Temizlik & Performans)** | Ölü Kod & Hız | 1) `ensure_daily_rate` içindeki bloklayıcı `t.join(timeout=5)` kaldırılması ve `get_rate_health` önbelleklemesi, 2) `makbuzlar/list.html` inline CSS temizliği (Dark Mode uyumu) ve tüm DB'yi çeken sorgunun optimize edilmesi, 3) Kullanılmayan fatura/SMTP ayarlarının ve `PdfQueue`'nun temizlenmesi veya işlevsel hale getirilmesi. |
| **Faz 3 (Operasyonel Özellikler)** | UX & Yönetim | 1) Pasif doktor filtresi ve geri aktifleştirme, 2) Kullanıcı/Personel (`staff`) yönetim ekranı ve şifre değiştirme, 3) Excel (`.xlsx`) dışa aktarma, 4) `flask db-tools restore` komutu, 5) İş emirleri ve hesap özetlerinde sayfalama (pagination). |
