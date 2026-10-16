# Makro Ortodonti — Yapılacaklar (TODO) ve Yol Haritası

> **Sürüm**: v3.1.0
> **Mimari Seviye**: A+ (95+)  
> **Test Durumu**: Pytest birim ve entegrasyon paketiyle doğrulanır | %90+ Coverage hedefi (554+ test)

---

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
- [x] **Coverage Barajı**: `app/services/invoice_service.py` için 20 yeni test ile
  kapsam %89,27 → **%90,45** seviyesine çıkarıldı (%90 CI barajı geçiyor).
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

### 🔐 1. Detaylı Kullanıcı & Rol Yetkilendirme Sistemi (Staff Role Restrictions)
- [ ] **Admin ve Kullanıcı (Staff) Rol Kısıtlamaları**:
  - Şu anda Admin tüm yetkilere (`*`) sahip olup sınırsız işlem yapabilmektedir.
  - İleride eklenecek `staff` (sekreter/muhasebeci) rolü için:
    - Manuel ödeme hareketi silme ve geçmiş aylık hesap özeti iptali yetkileri sınırlandırılacak.
    - Sadece onaylı süreçlerde kayıt girebilme imkanı sunulacak.

### 🎨 1. Arayüz ve Kullanıcı Deneyimi (UI/UX)
- [ ] **Diğer Listelerde Mobil Kart Dönüşümü**:
  - Aylık hesap özeti ve rapor sayfalarındaki geniş tablolar için mobilde dikey kart görünümü eklenecek.
- [x] **Dark Mode Tema Değiştirici Düğmesi (UI Toggle)**: ✅ v1.8.0'da tamamlandı.
- [ ] **Ciro & Tahsilat Trend Grafikleri**:
  - Raporlar paneline Chart.js / ApexCharts entegrasyonu ile grafiksel görselleştirme eklenecek.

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
- [ ] **Otomatik Ödeme Hatırlatıcı Cron Job**:
  - Vadesi geçen alacaklar için periyodik otomatik WhatsApp / SMS hatırlatma altyapısı kurulacak.
