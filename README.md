# Makro Ortodonti (v4.1 Modern SaaS & Hızlı İş Defteri) 🌟

[![Python Version](https://img.shields.io/badge/python-3.13%20%7C%203.14-blue.svg)](https://www.python.org/)
[![Flask Version](https://img.shields.io/badge/flask-3.x-green.svg)](https://flask.palletsprojects.com/)
[![Test Suite](https://img.shields.io/badge/pytest-passing-success.svg)]()

Makro Ortodonti; hasta ve diş hekimi müşteri kayıtlarını, iş emri ve aparey takiplerini, **TRY (₺)**, **EUR (€)** ve **USD ($)** çoklu para birimli fiyatlandırmayı, bilgilendirme amaçlı hesap özetlerini, devreden borç takibini, WhatsApp/E-posta bildirimlerini, **Toplu Fatura Excel (`.xlsx`) & e-Fatura API** entegrasyonunu tek noktadan yöneten Flask tabanlı ortodonti laboratuvarı operasyon yazılımıdır.

---

## 🚀 v4.1 Modern SaaS UX, Seri İş Defteri & Fatura Merkezi

- **⚡ Sayfa Yenilenmeden (Zero-Reload AJAX) Seri İş Girişi (`/parties/work-orders/quick-add`)**:
  - **Doktor Sabitleme (Sticky Doctor):** Defterden aynı doktorun birden fazla hastasını arka arkaya girerken doktor seçimi sabit kalır; `Enter`'a basıldığında sayfa yenilenmeden satır anında tabloya eklenir, sadece **Hasta Adı** kutusu temizlenir ve imleç otomatik olarak yeni hastaya odaklanır.
  - **Tek Tıkla Hızlı İşlem Çipleri (Chips):** En sık kullanılan aparey ve işlemler (`Hawley`, `Twinblock`, `Essix Plak`, `RPE` vb.) giriş barının altında tek tık butonları olarak yer alır; tıklandığında işlem seçilir ve EUR/USD fiyatı güncel kurdan otomatik **TL (`₺`)** tutarına çevrilir.
- **🧭 Tüm Listelerde Anında Hareket & Sayfadan Çıkmadan İşlem**:
  - **Anında Canlı Arama (`/` Kısayolu) & Filtre Sekmeleri:** Klavyeden `/` tuşuyla arama kutusuna odaklanıp yazarken tablo satırları 0 saniyede filtrelenir; `Tümü | Borcu Olanlar | Faturalı (+KDV) | Faturasız` sekmeleriyle tek tıkla süzülür.
  - **Tablo Üzerinden Tek Tıkla `Faturalı (+%10)` / `Faturasız` Değiştirme (`POST /parties/<id>/toggle-kdv`):** Doktor detayına girmeden doğrudan tablo satırındaki rozete tıklayarak doktorun fatura/KDV durumu anında değiştirilir.
  - **Tablo Üzerinden Tek Tıkla `Hızlı Tahsilat Al` Penceresi (`POST /payments/quick-collect`):** Herhangi bir doktor satırındaki **Tahsilat Al** butonuna tıklandığında sayfadan ayrılmadan, kalan borcu hazır dolu gelen hızlı tahsilat / kısmi ödeme penceresi açılır.
- **🧾 Toplu Fatura Excel İndirme (Birincil) & Opsiyonel e-Fatura API**:
  - **Fatura Excel İndir (`/makbuzlar/luca-export.xlsx`):** Yalnızca faturalı (`+%10 KDV`) olarak işaretlenen doktorların aylık iş kalemlerini, matrah, KDV ve VKN/TCKN bilgilerini tek Excel dosyasında indirir (herhangi bir fatura kesme programına veya muhasebeye doğrudan aktarılabilir).
  - **Opsiyonel e-Fatura API (`luca_service.py`):** İleride API anahtarı alındığında UBL-TR 2.1 standardında otomatik fatura kesimi (`POST /makbuzlar/luca-bulk`) hazır olarak menüde yer alır.
- **📅 Ayın 1'i Otomasyonu & "Gözden Geçir Gönder" Merkezi (`/makbuzlar/dispatch-period`)**:
  - Hem **Tam Otomatik Gönderim** (her ayın 1'inde 09:30) hem de **Gözden Geçir & Tümünü Gönder** modu.
  - Fatura kesilmeyen doktorlara dahi yapılan tüm işlemleri, devreden bakiyeyi ve ödemeleri içeren detaylı PDF Hesap Özeti WhatsApp veya E-posta üzerinden gönderilir.
- **🔒 KVKK Yıldızlı (`****`) Veri Maskeleme (`POST /privacy/parties/<id>/anonymize`)**:
  - Kişisel verileri tamamen silip referansı kaybetmek yerine KVKK standardına uygun olarak yıldızlayarak maskeler: TCKN/VKN `52534527362` ➔ **`52*******62`**, Telefon `05554796484` ➔ **`055******84`**, İsim `Ahmet Yılmaz` ➔ **`Ah*** Yı****`**.
- **👨‍⚕️ Hekim Self-Servis Portalı (Varsayılan Pasif, Ayarlardan Aç/Kapat)**:
  - Hekim portal girişi (`portal_enabled`) varsayılan olarak **Pasif (Kapalı)** durumdadır; doktor detay sayfasında kalabalık yapmaz. İstenildiğinde **Ayarlar ➔ Fatura, Hekim Portalı & Ayın 1'i Otomasyonu** bölümünden tek tıkla aktif edilebilir.

---

## 🧹 v3.1.2 Teknik Borç Temizliği: Legacy Modeller & Katalog Tek Kaynağı

- **🗑️ Legacy EUR fatura modelleri kaldırıldı**: `Invoice`, `InvoiceItem`, `Payment`, `Patient`, `PatientTreatment` ile `invoice_service.py`/`pdf_service.py` silindi; aktif akış yalnızca **WorkOrder → Makbuz → MakbuzPayment/PartyPayment**. Legacy tablolar `20261016_02` migration'ı ile düşürülür (tablo boş değilse işlem durur — sessiz veri kaybı yok). Hasta kayıtları artık `Party` modelinde `party_type = PATIENT` ile tutulur; `/patients/*` yalnızca `/parties/`'e yönlendirir.
- **📚 Tedavi kataloğu tek kaynakta**: `ANA_ISLEMLER` / `EKSTRA_ISLEMLER` / `TREATMENT_CATALOG` artık yalnızca `app/constants.py`'da tanımlı; hem `seeds.py` hem de `20260720_02` migration'ı buradan beslenir. `Z Zemberek` fiyatı ve ekstra işlem para birimleri üretim verisiyle hizalandı; migration **idempotent ve yıkıcı olmayan** hâle getirildi — hiçbir tedavi satırı silinmez, kliniğin eklediği özel tedaviler ve mevcut satır kimlikleri korunur.
- **💰 API para hassasiyeti**: `/api/v1/` yanıtlarındaki Decimal tabanlı tutarlar JSON string olarak, ondalık hassasiyetleri korunarak döner (ör. `"1250.40"`). İstemciler bu alanları kayan noktalı sayılara çevirmeden decimal destekli biçimde işlemelidir.
- **⚡ Daha hızlı testler**: Test fixture'ı admin/staff bcrypt parolalarını oturum başına bir kez üretip izole test veritabanlarında tekrar kullanır. Yerel birim/entegrasyon paketi coverage ile 5:46'dan 2:08'e indi; 524 test ve %91 coverage korundu.

---

## 🧹 v3.1.1 Toparlama: Yedekleme, Depo Hijyeni & Kalite Bariyerleri

- **💾 Doğrulanmış yedekler & CLI**: Yedekler `PRAGMA integrity_check` ile doğrulanır (bozuk yedek silinir), tek dosya olarak yazılır. `flask db-tools backup` cron/launchd ile uygulama kapalıyken de çalışır.
- **🔒 Depo hijyeni**: Veritabanı, `__pycache__` ve `.pyc` dosyaları git takibinden çıkarıldı; yedekler `.gitignore` kapsamında.
- **✅ Kalite bariyerleri**: `mypy app` sıfır hata; kod tabanı `ruff format` ile biçimli; CI artık `ruff check`, `ruff format --check` ve `mypy app` çalıştırır.
- **🛠️ Enum depolama migration'ı** (`20261016_01`): Eski veritabanlarında `DENTIST` → `dentist` dönüşümü; `db upgrade` çalıştırmadan panel ve hesap özetleri HTTP 500 verir.

---

## 🚀 v3.1.0 Performans İyileştirmeleri, TCMB Kur Entegrasyonu & Yapısal Veri Desteği

- **🇹🇷 TCMB Resmi Kur Servisi Entegrasyonu**: Frankfurter API'sine ek olarak TCMB resmi XML servisi (`tcmb.gov.tr/kurlar/today.xml`) yedek sağlayıcı (fallback) olarak eklendi. Yurt dışı kur servislerinde kesinti olduğunda kurlar TCMB'den otomatik çekilir.
- **⚡ GET İsteği DB Kilitlenme Çözümü**: `/makbuzlar` sayfasındaki her GET isteğinde tüm veritabanını tarayan ve commit atan `sync_all_missing_makbuzlar()` döngüsü kaldırıldı. Makbuz senkronizasyonu iş emri ekleme/silme anına (event-driven) taşınarak sayfa yüklenmesi hızlandırıldı ve SQLite kilitlenmeleri önlendi.
- **📦 WorkOrder Yapısal Liste Desteği**: `WorkOrder` modeline `apparatus_list` ve `extra_addons_list` yardımcı mülkleri eklendi. JSON, virgül ve yeni satır ayrıştırılmış veri formatları tek noktadan standartlaştırıldı.

---

## 🧾 v3.0.0 Sadeleşmiş Hesap Özetleri & Devreden KDV Matematiği

- **⚡ Taslak (Draft) Süreçlerinin Kaldırılması**: Eklenen iş emirleri ve hesap özetleri doğrudan aktif duruma geçer, taslak onaylama zorunluluğu yoktur ve anında bakiyeye yansır.
- **🏷️ "Hesap Özeti" İsimlendirmesi**: Kullanıcı arayüzünde, menülerde ve çıktılarda "Aylık Özetler" ibaresi **"Hesap Özeti"** olarak güncellendi.
- **🔓 Resmi Fatura/Kısıtlama Engellerinin Kaldırılması**: WhatsApp'tan gönderilmiş özetler istenildiği zaman düzenlenebilir veya silinebilir; WhatsApp durumu kilitleme oluşturmaz.
- **🧮 Hassas KDV & Devreden Borç Matematiği**: KDV yalnızca ilgili ayın yeni iş emirleri ara toplamına (`subtotal`) uygulanır. Geçmiş dönemlerden devreden bakiyeye (`carried_over_balance`) veya açılış borcuna **asla yeniden KDV eklenmez**.
- **📊 5 Satırlı Şeffaf Bildirim Kırılımı**: WhatsApp ve özet ekranlarında borç kırılımı net 5 satır olarak gösterilir:
  1. *Bu ayki işler*: Ara toplam
  2. *Bu ay KDV (%10)*: Sadece bu ayın KDV tutarı
  3. *Bu ay toplam*: İşler + KDV
  4. *Devreden borç*: Geçmiş ödenmemiş dönemler + Açılış borcu
  5. *Toplam ödenecek*: Bu ay toplamı + Devreden borç

---

## 🧾 v2.3.0 Ödeme Hareketleri, Aylık Hesap Özeti & KDV Raporlama

- **💰 Gerçek Tahsilat ve Açık Bakiye Ayrımı**: Girilen tutarın tamamı (`MakbuzPayment.amount`) tahsilat hareketi olarak gösterilir. Açık bakiye ise kapanmamış dönemler ile devreden borçtan hesaplanır; fazla tahsilat artık negatif bakiye üretmez.
- **📋 Borçlu Doktorların Listede Kalması**: Cari dönem kapanmış olsa bile devreden borcu (`total_due > 0`) bulunan doktorlar *Ödeme Bekleyenler* listesinde ve “Kimden?” dağılımında görünür.
- **💳 Devreden Borç Tahsilatı**: Hiç aylık özeti bulunmayan fakat veritabanında başlangıç/devreden borcu olan doktorlar için doğrudan kısmi veya tam tahsilat girilebilir. Hareket silinirse borç yeniden açılır.
- **➕ Ay İçinde Çalışmaya Devam**: Doktor ay içinde ödeme yaptıktan sonra aynı döneme yeni iş emri eklenebilir; mevcut tahsilat korunur ve kalan bakiye yeni dönem toplamına göre güncellenir.
- **✏️ Aylık Hesap Özeti Esnekliği**: WhatsApp'tan gönderilmiş bilgilendirme özetleri düzenlenebilir, yeniden üretilebilir ve silinebilir. Tahsilat hareketi bağlanmış özetler muhasebe geçmişini korumak için silinmez; önce tahsilat hareketinin kaldırılması gerekir.
- **🧮 Tutarlı KDV Hesabı**: Aylık ve yıllık özetler aynı KDV kaynağını kullanır; KDV satırı yıllık özette de gösterilir.
- **📑 KDV Uygulanan Doktorlar Raporu**: Doktor profiline kalıcı `applies_kdv` ayarı eklendi. Geçmişte KDV uygulanmış doktorlar otomatik taşınır; `/reports/kdv-doctors` ekranından ay seçilerek yalnızca bu doktorların HTML ve PDF raporu alınır.
- **📝 Resmi Belge Ayrımı**: Kullanıcı arayüzünde “makbuz” yerine “Aylık Hesap Özeti” kullanılır ve PDF/WhatsApp çıktılarında belgenin resmi fatura veya makbuz olmadığı açıkça belirtilir.

---

## 📐 v2.2.1 Hassas Tablo Hizalaması & Header Dönüşümü

- **📐 Evrensel Header & Hizalama Sistemi**: Tüm tablolarda başlık hücreleri (`<th>`) ile gövde hücreleri (`<td>`) jilet gibi dikey çizgide eşlendi.
- **🔢 `tabular-nums` Basamak Hizalaması**: Finansal kolonlardaki sayılar (`text-end`) basamak ve virgül hizasına göre dikeyde kusursuz sıralandı.
- **📌 Sabit Sütun Genişlikleri**: Tarih (`110px`), Telefon (`150px`), Bakiye (`140px`) ve Eylem (`160px`) sütunlarına korumalı genişlikler atandı.

---

## 💎 v2.2.0 Modern Doktorlar UI & Kart Izgarası (Redesign)

- **🎴 Doktor Kart Izgarası (Card Grid View)**: Hekim kayıtları için dairesel gradient başharf balonları (**AD** -> Alicia Demir), doğrudan WhatsApp erişimi ve borç durumu rozetleri içeren modern 3-kolonlu kart tasarımı.
- **📑 Sadeleştirilmiş Modern Tablo**: Tekrarlayan hantal butonlar ve sıfır sütunları yerine birleştirilmiş akıllı finans hücresi ve temiz satır hover'ları.
- **📊 Üst Metrik Kartları**: Doktorlar listesinin üzerinde 3 adet canlı istatistik kartı (Toplam Hekim, Toplam İş Hacmi, Açık Bakiye).
- **🔀 Görünüm Değiştirici (Toggle)**: Kart ve Tablo görünüm modları arasında tek tıkla geçiş ve `localStorage` tercihi saklama.

---

## 🚀 v2.1.0 Yeni Tasarım & UX Dönüşümü

- **🏷️ Soft Tint Badges & İkonlar**: Durum rozetleri yumuşak HSL saydam renk tonları, ikonlar ve mikro parlama efektleriyle yenilendi.
- **🔔 Glassmorphic Notice Strips**: Canlı yanıp sönen uyarı noktaları (`status-pulse-dot`) ve cam efektli duyuru bantları.
- **📊 İş Emri Süreç Steppers**: 4 adımlı görsel iş emri durum ilerleme göstergesi (`Sipariş` ➔ `Üretim` ➔ `Kontrol` ➔ `Teslim`).
- **💳 Makbuz Ödeme Doluluk Çubukları**: Makbuz listesinde tahsilat oranını gösteren canlı yeşil gradient progress bar.
- **🔍 `Cmd + K` Hızlı Arama Paleti**: Tüm sistemde `Cmd+K` / `Ctrl+K` kısayoluyla tetiklenen modal arama ekranı.
- **📱 Mobilde Floating Action Button (FAB)**: Mobil cihazlarda hızlı erişim sağlayan dairesel `+` eylem butonu.

---

## 🚀 v2.0.0 Önceki Özellikler & İyileştirmeler

- **🔌 JSON API Katmanı (`/api/v1/`)**: Salt okunur REST API endpoint'leri eklendi — parties, work-orders, makbuzlar, treatments, exchange-rate, dashboard. Gelecekteki mobil uygulama ve dış entegrasyonlar için hazır altyapı.
- **⚡ Arka Plan PDF Üretim Kuyruğu**: `PdfQueue` servisi ile büyük PDF'ler (çok sayıda makbuz/is emri) arka plan iş parçacığında üretilir; HTTP istek yanıtı engellenmez.
- **🌙 Dark Mode Toggle**: Navbar'daki tema değiştirme düğmesi ile açık/koyu tema geçişi. Tercih `localStorage`'da saklanır.
- **🧪 Kapsamlı Sınır Durumu Testleri**: Permission boundary, kilitli dönem bypass, stale kur uyarıları, category fallback ve KDV sınır testleri (23 yeni test).

### v2.0.0 Hata Düzeltmeleri & Kod Kalitesi

- **🔗 `whatsapp.py` Import Düzeltmesi**: `MONTHS` artık `app.constants`'dan, `STATUS_LABELS` yerine `MAKBUZ_STATUS_LABELS` kullanılıyor.
- **📦 `parties.py` Refactoring**: `_compute_monthly_totals()` ve `_compute_previous_debt()` helper fonksiyonları çıkarıldı; `detail_party` fonksiyonu sadeleştirildi.
- **🔑 ENCRYPTION_KEY Dokümantasyonu**: `config.py`'da Fernet şifreleme kullanımı açıklandı.
- **🔒 Brute Force Koruması Dokümantasyonu**: `auth.py` login fonksiyonuna koruma detayları eklendi.
- **🧬 Party/Patient Mimari Kararı**: Hasta kayıtları tek `Party` modelinde `party_type = PATIENT` ile tutulur; pre-v3 `Patient`/`Invoice` modelleri kaldırılmıştır (bkz. v3.1.2).
- **📝 `Treatment.price_eur` İsim Karmaşası**: Sütun adının historical olduğu, `base_price` property'sinin kullanılması gerektiği açıklandı.
- **🗂️ Test Dosyası Birleştirme**: `test_makbuz_fixes.py` → `test_makbuz.py`'a taşındı.
- **📦 requirements-dev.txt Genişletme**: `ruff`, `mypy`, `pre-commit` eklendi.
- **🔗 `__version__`**: 1.8.0 → 2.0.0

---

## ✨ Öne Çıkan Özellikler

- **Hekim ve İş Emri Yönetimi**: Diş hekimleri, aparey türleri (Ana / Ekstra İşlemler) ve hasta takibi.
- **TRY / EUR / USD Çoklu Para Birimi**: Sabit fatura kuru, günlük TCMB/ECB otomatik kur güncellemesi.
- **Aylık / Yıllık Hesap Özeti**: İş emirlerinden otomatik aylık özet üretimi, devreden borç ve KDV görünümü; tahsilat bağlanana kadar düzenleme/silme.
- **WhatsApp Web Entegrasyonu (Neonize)**: Ücretsiz Go/Neonize altyapısı ile aylık hesap özeti ve mesaj gönderimi.
- **Türkçe Karakter / Akıllı Arama (`tr_fold` & `tr_order`)**: İ/ı, Ş/ş, Ğ/ğ harflerine duyarlı sıralama ve canlı arama.
- **Güvenlik & KVKK Uyumu**: CSRF koruması, bcrypt parola şifreleme, Fernet SMTP şifrelemesi, audit kayıtları ve KVKK anonimleştirme.

---

## 🛠️ Kurulum ve Çalıştırma

Proje `FLASK_APP` ortam değişkeni veya `.flaskenv` kullanmaz; bu yüzden her `flask ...`
komutunda uygulamayı **`--app run:app`** ile açıkça belirtmek gerekir — aksi hâlde
`flask` komutu "Could not locate a Flask application" hatası verir.

### 1. Yerel Geliştirme Ortamı

```bash
# Depoyu klonlayın ve içine girin
git clone https://github.com/ydnAkif/Makro_Ortodonti.git
cd Makro_Ortodonti

# Sanal ortam oluşturun ve etkinleştirin
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# Sistem bağımlılığı: WhatsApp (Neonize) modülü python-magic üzerinden libmagic'e bağlıdır.
# Kurulmazsa WhatsApp testleri ImportError ile düşer.
#   macOS : brew install libmagic
#   Debian: sudo apt-get install -y libmagic1
#   Windows: choco install libmagic
# CI bunu `playwright install-deps` ile kendisi kurar.

# Bağımlılıkları yükleyin
python -m pip install -r requirements-dev.txt

# PII/secret koruma kancalarını kurun (KVKK — gerçek veri commit'ini engeller)
pre-commit install

# Çevre değişkenlerini kopyalayın
cp .env.example .env
```

`.env` dosyasını açıp **`SECRET_KEY`** ve **`ENCRYPTION_KEY`** için gerçek, rastgele
değerler üretip yapıştırın (placeholder değerle bırakırsanız aşağıdaki `flask ...`
komutlarının hiçbiri çalışmaz — `FLASK_DEBUG=true` bu kontrolü *yalnızca*
`python run.py` ile başlatırken atlatır, `flask` CLI komutlarında atlatmaz):

```bash
python -c 'import secrets; print(secrets.token_urlsafe(48))'   # SECRET_KEY için
python -c 'import secrets; print(secrets.token_urlsafe(48))'   # ENCRYPTION_KEY için
```

Üretilen iki değeri `.env` içindeki `SECRET_KEY=` ve `ENCRYPTION_KEY=` satırlarına yazın.

> **Not (KVKK):** Gerçek müşteri verisi — hekim adları, telefon numaraları, vergi
> numaraları, hasta adları — **bu depoda hiçbir zaman tutulmaz**. Bu kural hem çalışma
> ağacı hem de git geçmişi için geçerlidir; depo geçmişinde bir kez yer alan veri
> kalıcı olarak sızmış sayılır ve yalnızca geçmişi yeniden yazmakla temizlenebilir.
>
> - `data/` klasörü **git tarafından yok sayılır**; veritabanı ve yedekler asla
>   depoya eklenmemelidir.
> - `app/models/seeds.py` yalnızca **kurgusal** demo hekimleri içerir. Telefonlar
>   uluslararası kurgusal aralık olan `+90 555` ile başlamak zorundadır.
> - Gerçek kayıtlar arayüzden, Excel içe aktarımından veya doğrulanmış bir
>   veritabanı yedeğinden (`flask db-tools backup`) gelir — kaynak koddan asla.
> - `pre-commit` kancaları bunu zorlar: `no-pii` kancası `+90 555` dışındaki telefon
>   numaralarını, bcrypt hash'lerini ve SQLite dosyalarını commit anında reddeder.
>   Kurulum: `pre-commit install` (bir kez).
>
> Yeni bir kurulumda veritabanı yoktur; `flask db-tools seed` onu oluşturur ve yalnızca
> ilk çalıştırmada admin şifresini bir kez yazdırır. Mevcut bir `admin` kullanıcısı varsa
> seed yeni şifre üretmez; şifre için `db-tools reset-password` kullanın.

```bash
# Veritabanını (yeniden) oluşturun ve seed verilerini yükleyin
# (üretilen admin şifresi yalnızca bu ilk çalıştırmada terminale yazdırılır — not edin)
flask --app run:app db-tools seed

# Mevcut veritabanındaysa şema geçişlerini uygulayın
# (enum depolama biçimi 20261016_01 ile değişti; bu migration OLMADAN
#  / ve /makbuzlar/ sayfaları "LookupError: 'DENTIST'" ile 500 döner)
flask --app run:app db upgrade

# Uygulamayı başlatın
FLASK_DEBUG=true python run.py
```

Uygulama varsayılan olarak `http://127.0.0.1:5001` adresinde açılır; `admin` kullanıcı adı
ve az önce terminale yazdırılan şifreyle giriş yapabilirsiniz.

Şifrenizi unuttuysanız:

```bash
flask --app run:app db-tools reset-password --username admin
```

### 2. CLI Komutları

```bash
# Veritabanı ve katalog verilerini yükleme
flask --app run:app db-tools seed

# Şema güncellemelerini uygulama (yeni migration eklendiğinde)
flask --app run:app db upgrade

# Doğrulanmış veritabanı yedeği alma (data/backups/, son 30 yedek saklanır)
flask --app run:app db-tools backup

# Günlük döviz kurunu güncelleme
flask --app run:app refresh-exchange-rate

# Süresi dolmuş denetim kayıtlarını temizleme
flask --app run:app purge-expired-audit-logs
```

### 3. Production Dağıtımı

```bash
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export ENCRYPTION_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export SESSION_COOKIE_SECURE=true
export FORCE_HSTS=true

flask --app run:app db upgrade
gunicorn --workers 1 --bind 0.0.0.0:8000 "run:app"
```

> **Önemli Not:** WhatsApp entegrasyonu nedeniyle Gunicorn `--workers 1` ile çalıştırılmalıdır.
>
> **Yedekleme:** Gece 02:00 yedeği uygulama içi zamanlayıcıyla alınır ve yalnızca süreç o saatte açıksa çalışır. Garanti için `db-tools backup` komutunu ayrıca işletim sistemi zamanlayıcısıyla çalıştırın.
>
> **macOS (launchd):** Hazır kurulum betiği — uygulama kapalı olsa bile her gece 02:15'te yedek alır:
> ```bash
> bash scripts/install_backup_schedule.sh              # kur
> bash scripts/install_backup_schedule.sh --uninstall  # kaldır
> ```
> Betik `scripts/backup_schedule/com.makroortodonti.backup.plist` şablonunu `~/Library/LaunchAgents/` altına yerleştirir; günlükler `logs/backup.log` dosyasına yazılır. Hemen denemek için: `launchctl kickstart -k gui/$(id -u)/com.makroortodonti.backup`.
>
> **Linux/macOS (cron) alternatifi:**
> ```cron
> 15 2 * * * cd /yol/Makro_Ortodonti && .venv/bin/flask --app run:app db-tools backup
> ```
> Yedekler `PRAGMA integrity_check` ile doğrulanır; bozuk yedek saklanmaz. `data/backups/` klasörünü ayrıca harici bir diske veya şifreli bir buluta kopyalayın (yedekler de gerçek PII içerir).
>
> **Diskte şifreleme:** Uygulama, SQLite veritabanı dosyasını kendisi şifrelemez (yalnızca SMTP şifresi gibi belirli hassas alanlar `ENCRYPTION_KEY` ile Fernet şifrelenir — bkz. `security_service.py`). KVKK kapsamındaki verinin diskte şifrelenmesi gerekiyorsa işletim sistemi seviyesinde tam disk şifrelemesi (LUKS/FileVault/BitLocker) veya SQLCipher gibi bir çözüm operatör tarafından ayrıca kurulmalıdır.

---

## 🧪 Testler ve Kapsama (Coverage)

Tüm iş mantığı, servis katmanı ve kilit kontrolleri Pytest ile kapsanmıştır (%90+ coverage):

```bash
# Tüm testler (e2e/Playwright dahil)
pytest

# Hızlı yol: yalnızca birim/entegrasyon testleri (e2e hariç)
pytest -m "not e2e"

# Coverage raporu ve baraj kontrolü (%90)
pytest --cov=app --cov-report=term-missing --cov-fail-under=90

# Yalnızca E2E testleri — iki eşdeğer yol:
pytest -m e2e --browser chromium          # marker tabanlı (auto-marker ile)
pytest tests/e2e --browser chromium       # dizin tabanlı
```

> **Not:** `tests/e2e/` altındaki tüm testlere `e2e` marker'ı `conftest.py` içindeki
> `pytest_collection_modifyitems` hook'u tarafından **otomatik olarak uygulanır** —
> tek tek `@pytest.mark.e2e` yazmak gerekmez. Her iki çalıştırma yöntemi de aynı
> testleri kapsar.

---

## 📁 Proje Klasör Yapısı

```
Makro_Ortodonti/
├── app/
│   ├── cli.py                    # CLI komut grupları (db-tools)
│   ├── authz.py                  # Merkezi yetki matrisi
│   ├── constants.py              # Uygulama sabitleri (MONTHS, STATUS_LABELS)
│   ├── models/                   # SQLAlchemy 2.0 Mapped modelleri
│   ├── routes/                   # Thin Controller (Blueprints)
│   │   └── api.py                # JSON API (/api/v1/)
│   ├── services/                 # İş mantığı ve Domain servisleri
│   │   ├── party_service.py      # Hekim & İş Emri domain servisi
│   │   ├── pdf_queue.py          # Arka plan PDF üretim kuyruğu
│   │   ├── makbuz_pdf_service.py # Makbuz PDF üretimi
│   │   ├── whatsapp_service.py   # WhatsApp Neonize entegrasyonu
│   │   └── search_service.py     # Türkçe duyarlı arama/sıralama
│   ├── static/                   # HSL tasarım sistemi, CSS ve Vanilla JS
│   └── templates/                # Jinja2 HTML şablonları & bileşenler
├── data/                         # SQLite veritabanı ve oturum dosyaları
├── migrations/                   # Alembic şema taşıma geçmişi
├── tests/                        # Pytest test suitleri (524 birim/entegrasyon + 7 e2e test)
├── run.py                        # Uygulama başlatıcı
├── TODO.md                       # Sürüm geçmişi ve yapılacaklar listesi
├── PROJE_ANALIZ_VE_YOL_HARITASI.md # Kapsamlı teknik analiz ve geliştirme yol haritası
└── README.md                     # Proje dokümantasyonu
```
