# Makro Ortodonti · v7 görev istemi (Codex için)

Aşağıdaki metni olduğu gibi Codex'e verin.

---

Sen Makro Ortodonti deposunda çalışan kıdemli bir full-stack mühendis ve ürün tasarımcısısın. Görevin uygulamayı **v6.5.0'dan v7.0.0'a** taşımak. v7 kozmetik bir sürüm değil: laboratuvarın 1 Ocak 2027'de Windows bilgisayarda canlıya geçişini hazırlayan, görünümü ve bilgi mimarisini gerçekten yenileyen bir sürüm.

## Önce oku, sonra başla

1. `CLAUDE.md`'yi baştan sona oku. Proje kuralları, para ve KDV mantığı, güvenlik ve veri koruma kuralları orada. Hepsine uy.
2. `docs/V6.md`, `docs/V6.2.md`, `docs/V6.5.md` ve `TODO.md`'yi oku; neyin zaten yapıldığını bil.
3. Mevcut testleri çalıştır ve yeşil olduklarını gör:
   `ruff check app/ tests/ migrations/ run.py`, `ruff format --check ...`, `mypy app`, `pytest -m "not e2e" --cov=app --cov-fail-under=90`, `pytest -m e2e --browser chromium`.

## Değişmez kurallar

- **`data/` klasörüne ve gerçek veritabanına asla dokunma.** Görsel kontrolü hayali verili bir demo veritabanında yap: `DATABASE_URL=sqlite:////tmp/.../demo.db`, `SCHEDULER_ENABLED=false`, `flask db upgrade` + `flask db-tools seed`.
- **Kodda, testte ve fixture'da gerçek kişi verisi olmayacak.** Telefonlar yalnızca `+90 555` aralığında, isimler uydurma. `pre-commit` bunu denetler.
- Arayüzdeki bütün metinler **Türkçe**. Doktorun okuduğu her yerde para girişi "Ödeme / Ödenen" olarak geçer, asla "Alacak / Tahsilat" değil. Belgeler resmi fatura değildir ve bu her belgede yazar.
- **KDV kuralı:** KDV yalnızca o ayın `subtotal`'ına uygulanır. Devreden borca KDV eklenmez. Ödemesi olan dönemin toplamı, tahsil edilenin altına düşürülemez.
- Para her zaman `Decimal` ve `MONEY_SCALE` ile; ekranda `|tl` (`₺1.234,56`).
- Tek işlem: WhatsApp oturumu ve APScheduler aynı süreçte çalışır.
- Her şema değişikliği bir Alembic migration'ı ile gelir. Migration'ı gerçek veritabanının **yedek kopyasında** dene ve doktor bakiyelerini öncesi/sonrası karşılaştır.
- Kalite kapıları sonunda yeşil olacak. Kapsam ≥ %90. Bir testi silmek ya da gevşetmek yerine nedenini bul. Davranış bilerek değiştiyse testi yeni davranışa göre güncelle ve bunu commit mesajında söyle.
- Entegratör (e-Fatura) bağlantı katmanını, o entegratörün test ortamında gerçek bir fatura kesilmeden **yazma**.

## v7 kapsamı

### 1. Canlıya geçiş (Windows) — öncelik 1
- Windows'ta çalışan tek süreçli sunucu: `waitress` ile `serve.py` (Gunicorn Windows'ta çalışmaz). Gerekirse `requirements` güncellemesi.
- `scripts/windows/` altında PowerShell betikleri:
  - `install.ps1`: venv, bağımlılıklar, `.env` şablonu, güçlü `SECRET_KEY` ve `ENCRYPTION_KEY` üretimi;
  - `start.ps1`;
  - Görev Zamanlayıcı kaydı: oturum açılınca uygulama başlar ve her gece 02:00'de `flask db-tools backup` çalışır.
- Windows'a özgü konuları kontrol et: yol ayrıcıları, dosya kilitleri, PDF Türkçe yazı tipleri (DejaVu), Neonize/WhatsApp. Test edemediğin her şeyi `docs/WINDOWS.md`'de "denenmedi" diye açıkça işaretle.
- `docs/WINDOWS.md`: adım adım kurulum, yedekten geri dönüş, güncelleme (`git pull` + `db upgrade`), sorun giderme.

### 2. Bilgi mimarisi ve tasarım — gerçekten yeni bir görünüm
- Kenar çubuğu iki seviyeli olsun:
  - **Günlük:** Genel bakış, İş emirleri, Tahsilat al, Doktorlar;
  - **Ay sonu:** Ay kapanışı, Hesap özetleri, Tahsilatlar;
  - **Analiz:** Nakit akışı, Raporlar;
  - **Ayarlar:** Katalog, WhatsApp, Ayarlar.
  Daraltılabilsin; tercih tarayıcıda saklansın.
- **Doktor çalışma alanı:** doktor sayfası; Özet · İş emirleri · Ekstre · Ödemeler · Bilgiler sekmelerinden oluşan tek bir alan olsun. Sağda yapışkan bir hesap kartı dursun (bakiye, son ödeme, hızlı eylemler). Sekmeler adres çubuğunda (`?sekme=`) tutulsun.
- **Genel bakış:**
  - "Bugün yapılacaklar" kartları: gönderilmemiş özetler, 60 günü aşan borçlar, eksik bilgiler, son yedek, WhatsApp durumu;
  - her biri tek tıkla çözülebilsin;
  - dönem seçici: bu ay / geçen ay / yıl.
- **Tutarlı tablo bileşeni:**
  - sıralanabilir sütun başlıkları (sunucu tarafında, `?sirala=`);
  - sütun göster/gizle;
  - yapışkan başlık;
  - satır seçimi ve toplu eylem çubuğu (Tahsilatlar'daki örneği genelleştir);
  - aynı bileşen Doktorlar (tablo görünümü), İş emirleri ve Hesap özetleri'nde kullanılsın.
- Kalan eski ekranlar baştan yazılsın: WhatsApp sayfası, Ayarlar, Raporlar, portal, bütün formlar (doktor, katalog, eski dönem ödeme formları). Hepsi `page-head` + `stat()` makrosu + `v6.css` jetonlarıyla. Eski Bootstrap uyum katmanı sonunda küçülsün.
- Koyu tema her ekranda elle kontrol edilsin; kontrast WCAG AA (axe testleri). Mobil 390 px'te yatay kaydırma olmasın.
- Hareket dili korunsun ve genişlesin (`window.MakroMotion`, `prefers-reduced-motion` saygısı). Abartma: amaç geri bildirim.

### 3. Kolaylıklar
- **Doktor bilgilerini toplu güncelleme:** Excel'den e-posta, TCKN/VKN, vergi dairesi ve fatura ünvanı. Geçiş aktarımındaki gibi başlık tanıma, önizleme ve onay akışıyla.
- **Bildirim merkezi:**
  - zil simgesi; başarısız WhatsApp gönderimleri, gecikmiş borçlar, yedek uyarıları, kur hatası;
  - okundu/okunmadı;
  - kalıcı olarak `Settings` yerine yeni bir tabloda tutulsun (migration ile).
- **İş emri kopyala:** "aynısından bir tane daha" (aynı doktor ve işlemler, yeni hasta).
- **Hızlı not:** doktor kartına kısa not ve hatırlatma tarihi; genel bakışta "bugün hatırlatılacaklar".
- **⌘K:** son açılanlar, klavyeyle eylem ("Alt+Enter ile tahsilat al").

### 4. Performans ve kod sağlığı
- N+1 sorgularını gider: doktor listesi kartları, `payments.collect` doktor seçici, "Borcu olanlar" filtresi. Bunlar her doktor için `party_balance` çağırıyor. Bakiyeyi tek bir gruplu sorguyla hesaplayan bir `balances_for(party_ids)` yaz, bütün çağıranları ona geçir ve testle `party_balance` ile eşitliğini koru.
- `app/routes/parties.py` çok büyüdü: iş emri, geçiş aktarımı ve ekstre route'larını ayrı blueprint dosyalarına böl (URL'ler değişmesin).
- `v6.css` 4.500 satırı aştı: bileşen bölümlerine göre düzenle, tekrarlanan ve ölü kuralları sil. Tek stil dosyası kuralı geçerli; yeni bir framework getirme.

### 5. e-Fatura çekirdeği (entegratörden bağımsız) — yalnızca hazırlık
- UBL-TR belge modeli, numaralama, ETTN/durum alanları; `makbuzlar.luca_*` sütunlarını migration ile nötr `einvoice_*` adlarına taşı.
- "Faturalanacaklar" ekranı: yalnızca `applies_kdv` doktorlar, ay bazlı; eksik bilgisi olan doktor uyarıyla engellensin.
- Gerçek entegratör adaptörü **yazılmayacak**; yalnızca arayüz (`EInvoiceProvider` protokolü) ve testlerde sahte bir sağlayıcı.

## Teslim

- Her ana başlık ayrı bir commit olsun. Mesajlar İngilizce `feat:` / `fix:` biçiminde ve kısa bir gövdeyle yazılsın.
- `app/__init__.py` içinde `__version__ = "7.0.0"`.
- `docs/V7.md` yazılsın: yenilikler; doktor ve sahip için ekran açıklamaları, Türkçe; denenmeyenler açıkça belirtilsin.
- `CLAUDE.md` ve `TODO.md` güncellensin.
- Bütün kalite kapıları yeşil olsun. Demo veritabanında masaüstü (1440 px) ve mobil (390 px), açık ve koyu temada ekran görüntüleriyle doğrulama yapılsın; görüntüler `docs/images/v7-*.png` olarak eklensin (yalnız hayali veri).
- Bitirdiğinde: ne yapıldı, ne denenmedi, sahibin yapması gerekenler (Windows kurulumu, yedek + `db upgrade`) kısa bir özetle raporlansın.
