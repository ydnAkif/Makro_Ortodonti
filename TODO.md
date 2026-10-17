# Makro Ortodonti — Yapılacaklar (TODO) ve Yol Haritası

> **Sürüm**: v3.1.2
> **Test Durumu**: 524 birim/entegrasyon testi ve 7 e2e testi geçti | %91 coverage | `ruff check`, `ruff format --check` ve `mypy app` CI'da zorunlu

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

## 🚀 Gelecek Yol Haritası (v2.0 Planları)

### 🧹 0. Teknik Borç (Öncelikli)
- [x] **Eski EUR Fatura Modelinin Kaldırılması**:
  - `Invoice`, `InvoiceItem`, `Payment`, `Patient`, `PatientTreatment`, `invoice_service.py` ve `pdf_service.py` kaldırıldı; `Base.metadata` ve `SoftDeleteMixin` temizlendi. Aktif akış: **WorkOrder → Makbuz → MakbuzPayment/PartyPayment**.
  - `20261016_02_drop_legacy_invoice_tables` migration'ı legacy tabloları düşürür (tablo boş değilse durur); `20260719_01` içindeki legacy hasta taşıma bloğu tablolar yoksa atlanacak şekilde koşullandırıldı.
  - `/patients/*` yalnızca `/parties/`'e yönlendirir; seed, raporlar, ayarlar ve e-posta servisi legacy referanslardan arındırıldı. Raporlar yalnızca `Makbuz`/`WorkOrder` ve `Party` verisini okur.
  - **Üretim DB'sine uygulandı** (`20261016_02`, head); 237 hekim ve 54 tedavi kaydı korundu.
- [x] **Tedavi Kataloğunun Tek Kaynağa İndirilmesi**:
  - Katalog hem `seeds.py` hem `20260720_02` migration'ında kopyalanmış ve drift yapmıştı (ekstra işlem para birimleri; `Z Zemberek` fiyatı). `app/constants.py` içindeki `TREATMENT_CATALOG` tek doğru kaynak yapıldı (üretim DB'siyle hizalı); migration aynı kaynaktan beslenir ve **idempotent** hâle getirildi.
- [x] **Hekim Veritabanının Git Geçmişinden Temizlenmesi**:
  - `data/makroortodonti.db` (gerçek hekim adları/telefonları) git geçmişinden `git filter-repo` ile çıkarıldı ve force-push edildi; depo private yapıldı.
- [ ] **Düşük Kapsamalı Modüller**: `cli.py` (%63), `backup_service.py` (%77), `base_pdf.py` (%73), `bulk_message_queue.py` (%78), `makbuz_send_queue.py` (%85), `reports_service.py` / `reports_pdf_service.py` (%86).
- [x] **Bağımlılık Güncellemesi**: `ruff` (0.17.0), `mypy` (2.4.0), `pytest` (9.1.1), `pytest-playwright` (0.10.0) ve gruplanmış 10 üretim paketi güncellendi; SQLAlchemy 2.1 tip değişikliklerine uyum sağlandı.

### 🔐 1. Rol Yetkilendirme Sistemi
- [x] **Admin / Staff ayrımı**: `app/authz.py` ile merkezi yetki matrisi; ödeme hareketi silme, ödendi işaretini geri alma, hekim silme ve tüm ayarlar yalnızca admin'e açıktır.
- [ ] **Staff için ince ayar**: Gerekirse staff rolüne kısıtlı geri alma/iptal yetkileri tanımlanacak ve audit ekranında rol bazlı filtre eklenecek.

### 🎨 1. Arayüz ve Kullanıcı Deneyimi (UI/UX)
- [ ] **Diğer Listelerde Mobil Kart Dönüşümü**:
  - Aylık hesap özeti ve rapor sayfalarındaki geniş tablolar için mobilde dikey kart görünümü eklenecek.
- [x] **Dark Mode Tema Değiştirici Düğmesi (UI Toggle)**: ✅ v1.8.0'da tamamlandı.
- [x] **Ciro & Tahsilat Trend Grafikleri**: ✅ **v2.0'da tamamlanmıştı**. Raporlar panelinde Chart.js ile "Fatura" (ciro) ve "Tahsilat" serilerini içeren line chart, dark mode uyumlu. Canlı doğrulandı (ör. Mayıs–Temmuz 2026 dönemi verileriyle).

---

### ⚡ 2. Altyapı ve Veritabanı (Infrastructure & Database)
- [ ] **WorkOrder JSON Column Dönüşümü**:
  - `apparatus_type` ve `extra_addons` alanları Text → JSON sütununa dönüştürülecek. `tr_contains` LIKE araması SQL JSON fonksiyonlarına taşınacak.
- [ ] **PostgreSQL Migration Desteği (İsteğe Bağlı)**:
  - Laboratuvar eşzamanlı personel ve hekim sayısı arttığında SQLite'tan PostgreSQL'e geçiş ve `pg_trgm` indeksleme desteği sağlanacak.
- [ ] **Dağıtık WhatsApp Kilit Yapısı (Redis Lock)**:
  - Multi-node Gunicorn/Kubernetes ortamına geçilirse `flock` yerine Redis Distributed Lock entegrasyonu sağlanacak.

---

### 📱 3. Müşteri Portalı ve Bildirimler (Customer Portal & Reminders)
- [ ] **Diş Hekimi Müşteri Portalı (Dentist Self-Service)**:
  - Diş hekimlerinin kendi kullanıcı hesaplarıyla sisteme girip iş emirlerini ve aylık hesap özetlerini izleyebilecekleri müşteri portalı eklenecek.
- [x] **Otomatik Ödeme Hatırlatıcı**: Günlük 10:00'da (ayar açıksa) 15+ gündür ödenmemiş `sent` özetler için WhatsApp hatırlatması gönderilir; aynı özet için 7 gün bekleme süresi uygulanır.
- [ ] **SMS Hatırlatma**: WhatsApp dışı kanal (yalnızca ihtiyaç olursa).
