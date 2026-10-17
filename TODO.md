# Makro Ortodonti — Yapılacaklar (TODO) ve Yol Haritası

> **Sürüm**: v4.1 (Modern SaaS UX, Seri İş Defteri & Fatura Merkezi Tamamlandı)
> **Test Durumu**: 533 birim/entegrasyon testi ve 7 e2e testi geçti | `ruff check`, `ruff format --check` ve `mypy app` CI'da zorunlu

---

## ✅ v4.1 Modern SaaS Tasarım, Seri Giriş & KVKK Güncellemesinde Tamamlananlar

- [x] **Sayfa Yenilenmeden (Zero-Reload AJAX) Seri İş Defteri (`/parties/work-orders/quick-add`)**:
  - Doktor seçimi sabit kalır (`Sticky Doctor`), `Enter` ile kayıt anında tabloya eklenir, sadece Hasta Adı alanı temizlenip yeniden odaklanır.
  - **Tek Tıkla Hızlı İşlem Çipleri (Chips):** Sık kullanılan aparey/işlemler tek tıkla seçilir, EUR/USD fiyatları güncel kurdan otomatik TL (`₺`) tutarına çevrilir.
- [x] **Modern Başlık & Liste Ergonomisi (`/` Ana Masa, `/makbuzlar` Fatura Merkezi, `/parties/work-orders` İş Defteri)**:
  - Karmaşık çok renkli buton yığınları kaldırılarak sade 2 ana buton + `⋮` açılır menü yapısına geçildi.
  - **Anında Canlı Arama (`/` Kısayolu) & Tek Tık Filtre Sekmeleri (`Tümü | Borcu Olanlar | Faturalı (+KDV) | Faturasız`)** eklendi.
  - **Tablo Üzerinden Tek Tıkla `Faturalı (+%10)` / `Faturasız` Değiştirme (`POST /parties/<id>/toggle-kdv`)** eklendi.
  - **Tablo Üzerinden Tek Tıkla `Hızlı Tahsilat Al` Modalı (`POST /payments/quick-collect`)** eklendi — sayfadan ayrılmadan tam veya kısmi tahsilat girilir.
- [x] **KVKK Yıldızlı (`****`) Veri Maskeleme (`POST /privacy/parties/<id>/anonymize`)**:
  - Kişisel veriler silinip kaybedilmek yerine yıldızlanarak maskelenir: TCKN/VKN `52534527362` ➔ `52*******62`, Telefon `05554796484` ➔ `055******84`, İsim `Ahmet Yılmaz` ➔ `Ah*** Yı****` (iş emirlerindeki hasta adları dahil).
- [x] **Hekim Self-Servis Portalı Varsayılan Pasif & Ayarlar Anahtarı (`portal_enabled`)**:
  - Hekim portal girişi varsayılan olarak pasif (`false`) yapıldı; doktor detay ekranından gizlendi ve **Ayarlar** menüsüne açıp kapatma seçeneği eklendi.
- [x] **Toplu Fatura Excel İndirme (Birincil) & Opsiyonel e-Fatura API**:
  - Faturalı (`+%10 KDV`) doktorlar için **Fatura Excel İndir (`/makbuzlar/luca-export.xlsx`)** birincil dışa aktarım yöntemi yapıldı; e-Fatura API entegrasyonu (`luca_service.py`) opsiyonel olarak hazır tutuldu.
- [x] **Ay Sonu "Gözden Geçir & Gönder" Merkezi (`/makbuzlar/dispatch-period`)**:
  - Ayın 1'inde hem otomatik gönderim hem de tek tıkla "Gözden Geçir & Tümünü Gönder" desteği.

---

## ✅ v3.1.2 Sürümünde Tamamlananlar

- [x] **API Para Hassasiyeti**: JSON API'de Decimal tutarlar kayan noktalı sayıya çevrilmek yerine tam ondalık gösterimle string olarak döndürülür. Dashboard toplamı da Decimal değerler üzerinden toplanır.
- [x] **Test Hızı**: Admin/staff bcrypt parolaları session-scoped fixture ile bir kez üretilir; tam birim/entegrasyon koşusu yerelde 5:46'dan 2:08'e indi.
- [x] **Doğrulama**: 524 birim/entegrasyon testi (%91 coverage), 7 e2e testi, Ruff lint/format ve mypy başarılı.

---

## ✅ v3.1.1 Sürümünde Tamamlananlar (Güvenlik & KVKK)

- [x] **Kişisel Veri Temizliği (KVKK)**: Public repoda gerçek hekim verisi tespit edildi
  (kaynak kodda 237 ad + 209 telefon, testlerde 3 ad + 3 telefon, geçmişteki
  veritabanı ve bytecode'da tüm müşteri listesi). Depo **private** yapıldı; ardından
  `git filter-repo` ile `seeds.py`, `data/makroortodonti.db` ve `.pyc` dosyaları tüm
  geçmişten çıkarıldı, gerçek telefon numaraları değiştirildi ve force-push edildi.
  Temizlik taze bir klonda tüm blob'lar taranarak doğrulandı.
- [x] **Sentetik Seed Verisi**: `app/models/seeds.py` artık yalnızca kurgusal 12 hekim
  içerir; tüm telefon numaraları uluslararası kurgusal aralık olan `+90 555` ile başlar.
- [x] **Nüks Koruması**: `scripts/check_no_pii.py` + `.pre-commit-config.yaml` — `+90 555`
  dışı telefon numarası, bcrypt hash'i, SQLite dosyası veya `.pyc` içeren commit'ler
  engellenir. Gerçek numarayla commit denemesi yapılarak doğrulandı.
- [x] **Kimlik Bilgisi Döndürme**: Geçmişteki veritabanında sızan admin bcrypt hash'i
  nedeniyle admin şifresi `db-tools reset-password` ile yenilendi.
- [x] **Bağımlılık Güvenliği**: Dependabot (pip gruplanmış minor/patch + GitHub Actions)
  eklendi; CI action'ları node24 sürümlerine yükseltildi (checkout v7, setup-python v7,
  cache v6) ve Node 20 deprecation uyarısı giderildi.

---

## ✅ v3.1.1 Sürümünde Tamamlananlar (Toparlama)

- [x] **Yedekleme Güvenliği**: Yedekler `PRAGMA integrity_check` ile doğrulanır (bozuk yedek silinir, eski sağlamlar korunur), tek dosya olarak yazılır. `flask db-tools backup` CLI komutu ve macOS için `scripts/install_backup_schedule.sh` (launchd LaunchAgent, her gece 02:15) eklendi; yedekler uygulama kapalıyken de alınır (`launchctl kickstart` ile doğrulandı).
- [x] **Depo Hijyeni**: `data/makroortodonti.db`, `__pycache__` ve `.pyc` dosyaları git takibinden çıkarıldı; `.gitignore` `data/backups/` ve `data/*.backup*` dosyalarını kapsar.
- [x] **Kalite Bariyerleri**: `mypy app` 24 hatadan 0 hataya indi; tüm kod `ruff format` ile biçimlendi; CI'a `ruff format --check` ve `mypy app` adımları eklendi.
- [x] **Temizlik**: Ölü `app/models/invoice_service.py` shim'i ve var olmayan modüllere işaret eden `TYPE_CHECKING` importları kaldırıldı; `__version__` README ile hizalandı.

## ✅ v3.1.1 Sürümünde Tamamlananlar (bakım)

- [x] **Enum Depolama Biçimi Migration'ı**: `SQLEnum` kolonları `values_callable` ile
  küçük değerlere (`dentist`) geçirilmişti ama mevcut satırlar eski biçimde (`DENTIST`)
  kaldığı için `/` ve `/makbuzlar/` sayfaları `LookupError` ile 500 dönüyordu.
  `20261016_01` migration'ı ile `parties.party_type`, `invoice_items.item_type` ve
  `payments.method` kolonları geri dönüşümlü olarak normalize edildi.
- [x] **Tarihe Bağımlı Test Düzeltmesi**: `test_overpayment_does_not_double_deduct_outstanding`
  testi Temmuz 2026'ya sabitlenmişti, ancak `/parties/` üzerindeki "Bu Ayki İş Hacmi"
  kartı yalnızca içinde bulunulan dönemi sayıyor — test yalnızca gerçek takvim Eylül
  2026 iken geçiyordu. Dönem artık `date.today()`'den türetiliyor.
- [x] **Kurulum Dokümantasyonu**: `libmagic` sistem bağımlılığı ve `db upgrade`
  adımı README'ye eklendi; `.venv/` ve yerel veritabanı yedekleri `.gitignore`'a alındı.

---

## ✅ v3.1.0 Sürümünde Tamamlananlar

- [x] **TCMB Resmi Döviz Kuru Entegrasyonu**: Frankfurter API'sine ilave olarak TCMB'nin resmi `today.xml` servisi yedek kur kaynağı olarak entegre edildi.
- [x] **GET İsteği DB Kilitlenme & Performans İyileştirmesi**: `/makbuzlar` sayfasındaki her istekte çalışan senkronizasyon döngüsü kaldırılarak SQLite kilitlenmeleri çözüldü ve sayfa açılışı hızlandırıldı.
- [x] **WorkOrder Yapısal Veri Yardımcıları**: `apparatus_list` ve `extra_addons_list` mülkleri ile JSON ve metin formatlı veri işleme standartlaştırıldı.

---

## ✅ v3.0.0 Sürümünde Tamamlananlar

- [x] **Sadeleşmiş Hesap Özetleri**: Taslak onay süreçleri kaldırıldı, iş emirleri anında bakiyeye yansıtıldı.
- [x] **Hesap Özeti Terminolojisi**: Tüm arayüz ve çıktılarda belgenin resmi fatura olmadığı netleştirildi.
- [x] **Devreden KDV Matematiği**: KDV yalnızca ilgili ayın işlerine uygulandı, devreden borca KDV eklenmesi engellendi.

---

## ✅ v2.3.0 Sürümünde Tamamlananlar

- [x] **Tam Ödeme Hareketi Kaydı**: Tahsil edilen nakit/havale tutarı (`MakbuzPayment.amount`) eksiksiz olarak hareket geçmişine kaydedilir; ekranda dönem tutarıyla sınırlandırılmaz.
- [x] **Devreden Borçlu Doktor Görünürlüğü**: Cari makbuzu kapansa dahi devreden borcu (`total_due > 0`) bulunan hekimler *"Ödeme Bekleyenler"* sekmesinde görünmeye devam eder.
- [x] **Devreden Borç Tahsilat Hareketleri**: Aylık özeti olmayan doktorun başlangıç borcu doğrudan kısmi/tam tahsil edilebilir ve silindiğinde borç yeniden açılır.
- [x] **Tahsilat Sonrası Yeni İş Emri**: Aynı ayda tahsilat yapılmış olsa bile yeni iş emri eklenebilir; ödeme korunarak kalan bakiye yeniden hesaplanır.
- [x] **Negatif Açık Bakiye Düzeltmesi**: Doktor listesi, tahsilatlar ve “Kimden?” dağılımı aynı açık dönem + devreden borç hesabını kullanır.
- [x] **Gönderilmiş Aylık Özetleri Düzenleme & Silme**: Resmi belge olmayan gönderilmiş özetler değiştirilebilir; tahsilat hareketi bulunan özetler geçmiş bütünlüğü için korunur.
- [x] **Aylık / Yıllık KDV Tutarlılığı**: KDV hem aylık hem yıllık hesap özetinde aynı hesapla gösterilir.
- [x] **KDV Uygulanan Doktor Profili & PDF Raporu**: `Party.applies_kdv` alanı, geçmiş KDV kayıtlarının otomatik taşınması, doktor kartı rozeti, aylık filtre ekranı ve `/reports/kdv-doctors/pdf` çıktısı.
- [x] **Resmi Belge Terminolojisi**: Kullanıcı arayüzü, WhatsApp metni ve PDF çıktıları “Aylık Hesap Özeti” olarak adlandırılır; resmi fatura/makbuz olmadığı belirtilir.

---

## ✅ v1.8.0 Sürümünde Tamamlananlar

- [x] **JSON API Katmanı (`/api/v1/`)**: Parties, work-orders, makbuzlar, treatments, exchange-rate, dashboard endpoint'leri eklendi.
- [x] **Arka Plan PDF Üretim Kuyruğı**: `PdfQueue` servisi ile büyük PDF'ler threading ile arka planda üretilir.
- [x] **Dark Mode Toggle**: Navbar tema değiştirme düğmesi + localStorage tercih saklama.
- [x] **Sınır Durumu Testleri**: Permission boundary, kilitli dönem bypass, stale kur, category fallback, KDV sınır testleri (23 yeni test).
- [x] **whatsapp.py Import Düzeltmesi**: `MONTHS` artık `app.constants`'dan import ediliyor.
- [x] **parties.py Refactoring**: Helper fonksiyonları çıkarıldı, `detail_party` sadeleştirildi.
- [x] **Dokümantasyon İyileştirmeleri**: ENCRYPTION_KEY, brute force koruması, Party/Patient mimarisi, price_eur isim karmaşası dokümante edildi.
- [x] **Test Dosyası Birleştirme**: `test_makbuz_fixes.py` → `test_makbuz.py`'a taşındı.
- [x] **requirements-dev.txt**: `ruff`, `mypy`, `pre-commit` eklendi.
- [x] **conftest.py Fixture Düzeltmesi**: DENTIST partisi test fixture'ı iyileştirildi.

---

## 🚀 Gelecek Yol Haritası (v3.2.0+ Planları)

> Detaylı teknik inceleme ve dosya/satır referansları için bkz. [`PROJE_ANALIZ_VE_YOL_HARITASI.md`](PROJE_ANALIZ_VE_YOL_HARITASI.md).

### 🔴 0. Kritik Hata Düzeltmeleri (Faz 1 — Tamamlandı ✅)
- [x] **Raporlarda Ciro Çift Sayımı ve Tahsilat Eksikliği (`reports_service.py`)**:
  - `build_period_overview` ve `build_monthly_trend` içinde hem `WorkOrder.total_price` hem `Makbuz.grand_total` toplanarak cironun 2 kat görünmesine yol açan hata düzeltildi.
  - Devreden açılış borcu tahsilatları (`PartyPayment`) rapor özetlerine, günlük satırlara, trend grafiğine ve doktor özetlerine dahil edildi.
  - `VATSummary` içinde `gross` tutarın `subtotal` yerine `grand_total` olması sağlandı; doktor raporu PDF'indeki mükerrer `"Durum"` sütunu kaldırıldı.
- [x] **KVKK Veri Dışa Aktarma (`export_party`) `AttributeError` Düzeltmesi (`privacy.py`)**:
  - `v3.0` öncesinden kalan `order_date`, `price_eur`, `period_year`, `total_eur` alan referansları güncel `WorkOrder`, `Makbuz` ve `PartyPayment` şemasına uyarlandı.
  - `anonymize_party` içine `previous_balance_outstanding > 0` kontrolü eklendi; `REDACTED_FIELDS` kümesine `api_token_hash` ve `smtp_password` dahil edildi.
- [x] **Hekim Ekleme / Düzenleme Rotalarının `PartyService` İle Birleştirilmesi (`parties.py`)**:
  - `add_party` ve `edit_party` rotalarının ORM'i doğrudan değiştirmesi yerine `PartyService` kullanması sağlanarak `applies_kdv` değiştiğinde mevcut dönem özetlerinin otomatik yeniden hesaplanması ve `previous_balance >= previous_balance_collected` doğrulaması garanti altına alındı.
- [x] **`Cmd + K` Hızlı Arama Paleti ve XSS Düzeltmesi (`api.py`, `app.js`)**:
  - `/api/v1/parties?q=...` ve `/api/v1/search?q=...` uç noktalarına arama filtresi eklendi; `app.js` içindeki `innerHTML` kullanımı güvenli DOM oluşturma ile değiştirildi; iş emri formundaki Türkçe `ı -> i` arama normalizasyonu düzeltildi.

---

### 🧹 1. Gereksiz İşlemler, Performans ve Teknik Borç (Faz 2 — Tamamlandı ✅)
- [x] **Bloklayıcı Kur Kontrolünün Kaldırılması (`exchange_service.py`, `app/__init__.py`)**:
  - Her HTTP isteğinde çalışan `ensure_daily_rate` içindeki `t.join(timeout=5)` bloklaması production için kaldırıldı; `scheduler_service.py` içine günlük 08:30 kur çekme görevi eklendi ve `get_rate_health()` sonucu önbelleklendi.
- [x] **Hesap Özetleri Sorgu Optimizasyonu ve Dark Mode CSS Temizliği (`makbuz_service.py`, `makbuzlar/list.html`)**:
  - `resolve_makbuzlar_query` içinde tüm veritabanındaki `Makbuz` kayıtlarını belleğe çeken sorgu yalnızca ilgili hekimlerle sınırlandırıldı ve sayfalama eklendi.
  - `makbuzlar/list.html` içindeki Dark Mode'u bozan 130 satırlık `!important` inline CSS kaldırıldı.
- [x] **Atıl Servis ve Ayarların Aktifleştirilmesi & Şema Temizliği**:
  - `PdfQueue` servisi (`/api/v1/makbuzlar/<id>/pdf-job`), `email_service.py` (`send_makbuz_email` ve `/makbuzlar/<id>/send-email`), fatura ön eki/dip notu (`invoice_prefix`, `invoice_footer_text`) ve `BasePDF` ortak başlık/altbilgi metodları aktif hale getirildi; `Party` tablosundaki atıl sütunlar `20261017_01` migration'ı ile temizlendi.
- [x] **Eski EUR Fatura Modelinin Kaldırılması**: ✅ `20261016_02` migration'ı ile tamamlandı.
- [x] **Tedavi Kataloğunun Tek Kaynağa İndirilmesi**: ✅ `app/constants.py` (`TREATMENT_CATALOG`) tek kaynak yapıldı.
- [x] **Hekim Veritabanının Git Geçmişinden Temizlenmesi**: ✅ `v3.1.1`'de tamamlandı.
- [x] **Bağımlılık Güncellemesi**: ✅ `v3.1.1`'de tamamlandı.

---

### 🛠️ 2. Operasyonel Özellikler, Yetkilendirme ve UI/UX (Faz 3 — Tamamlandı ✅)
- [x] **Admin / Staff ayrımı**: `app/authz.py` ile merkezi yetki matrisi.
- [x] **Kullanıcı & Personel (Staff) Yönetim Ekranı**:
  - Ayarlar ekranından personel (`staff`) hesabı oluşturma, pasife alma, kendi şifresini değiştirme ve `flask db-tools create-user` CLI komutu eklendi.
- [x] **Pasif (Arşivlenmiş) Doktorları Görüntüleme ve Geri Aktifleştirme**:
  - Doktorlar listesine *"Aktif / Pasif / Tümü"* filtresi ve arşivlenmiş hekimi yeniden aktifleştirme aksiyonu (`POST /parties/<id>/activate`) eklendi.
- [x] **Muhasebe İçin Excel (`.xlsx`) Dışa Aktarma**:
  - İş emirleri (`/parties/work-orders/export.xlsx`), aylık hesap özetleri (`/makbuzlar/export.xlsx`) ve muhasebe raporları (`/reports/export.xlsx`) için filtrelenmiş Excel dışa aktarma desteği eklendi.
- [x] **Güvenli Yedekten Geri Yükleme (`flask db-tools restore`)**:
  - SQLite `-wal`/`-shm` dosyalarını güvenli şekilde temizleyip `PRAGMA integrity_check` doğrulamasıyla yedeği geri yükleyen CLI komutu ve Ayarlar arayüzü aksiyonu eklendi.
- [x] **İş Emirleri ve Hesap Özetlerinde Sayfalama (Pagination)**:
  - `/parties/work-orders` ve `/makbuzlar` listelerine sunucu taraflı sayfalama eklendi.
- [x] **Denetim Kayıtları (`/privacy/audit`) İyileştirmesi**:
  - Ayarlar menüsüne bağlantı, `changes_json` fark görünümü, kullanıcı/varlık/aksiyon filtreleri ve doktor detayında KVKK dışa aktarma/anonimleştirme butonları eklendi.
- [x] **Tamir / Garanti (Yeniden Yapım) İş Emri İşareti (`is_remake`)**:
  - Ücretsiz tamir/garanti işlerinin fiyat girilmeyi unutulmuş işlerden ayrılması için `WorkOrder.is_remake` alanı (`20261017_01` migration'ı), form anahtarı ve liste rozeti eklendi.
- [x] **Dark Mode Tema Değiştirici Düğmesi (UI Toggle)**: ✅ v1.8.0'da tamamlandı.
- [x] **Ciro & Tahsilat Trend Grafikleri**: ✅ v2.0'da tamamlandı.

---

### ⚡ 3. Altyapı ve Uzun Vadeli Hedefler
- [x] **Döviz Kuru Kaynak Etiketi (`ecb` vs `tcmb`)**:
  - `fetch_and_store_rate` içinde kurun gerçek kaynağının (`ecb` veya `tcmb`) doğru kaydedilmesi sağlandı.
- [ ] **WorkOrder JSON Column Dönüşümü**:
  - `apparatus_type` ve `extra_addons` alanları Text → JSON sütununa dönüştürülecek.
- [ ] **PostgreSQL Migration & Redis Lock Desteği (İsteğe Bağlı)**:
  - Çoklu sunucu/worker ortamına geçilirse PostgreSQL ve Redis Distributed Lock entegrasyonu sağlanacak.
- [ ] **Diş Hekimi Müşteri Portalı (Dentist Self-Service) & SMS Hatırlatma**:
  - İhtiyaç halinde hekimlerin kendi iş emirlerini ve özetlerini görebileceği self-servis portal.
- [x] **Otomatik Ödeme Hatırlatıcı**: ✅ Günlük 10:00'da 15+ gündür ödenmemiş özetler için WhatsApp hatırlatması.

