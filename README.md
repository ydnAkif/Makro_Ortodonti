# Makro Ortodonti · V7.5

Ortodonti laboratuvarı için doktor, iş emri, aylık hesap özeti ve tahsilat takibi. Flask, SQLAlchemy ve SQLite kullanır. Tutarlar TL olarak saklanır; işlem kataloğu EUR, USD ve TL fiyatlarını destekler.

V6 yeni bir görsel dil ("Kontur": duru saf beyaz ve nötr serin gri zemin, tek mor-indigo vurgu, sistem yazı tipi, tam koyu tema) ile tahsilat fişi, doktor cari ekstresi, nakit akışı tahmini ve kaçan arka plan işlerini telafi etmeyi getirir. [V6 notları](docs/arsiv/V6.md).

V6.2 günlük akışı hızlandırır: tek ekranda tahsilat (dağılım önizlemeli), ay kapanışı, güne göre gruplanmış iş emri defteri, geçiş için Excel aktarımı ve hareketli geri bildirimler. [V6.2 notları](docs/arsiv/V6.2.md).

V6.5 Türkçe tutar biçimi, renkli gösterge şeritleri, toplu tahsilat ve sayfa geçişlerini getirir. [V6.5 notları](docs/arsiv/V6.5.md). V7 teslimi: [docs/V7.md](docs/V7.md).

V6.1 doktora giden belgeleri sadeleştirir: hesap özeti PDF'i ve ekranında aparey ve ekstra işlemler ayrı sütunlarda değil, tek listede kalem kalem ve TL tutarıyla yazar. Hesap özeti ekranı yeni tasarıma taşındı, açılır listelerdeki görünüm hatası ve rapor PDF'lerindeki taşmalar düzeltildi, kullanılmayan kod kaldırıldı.

**Canlıya geçiş:** Laboratuvar 1 Ocak 2027'de Windows bir bilgisayarda kullanmaya başlar. Açılış borçları ve mevcut işler Excel'den aktarılacak, her ayın 1'inde hesap özetleri WhatsApp'tan gidecek, ardından KDV uygulanan doktorlara e-Fatura entegratörü üzerinden resmi fatura kesilecek. Excel aktarımı ve Windows kurulum araçları hazırdır; Windows cihaz kabulü ve gerçek e-Fatura bağlantısı beklenmektedir; ayrıntılar [TODO.md](TODO.md) içinde.

**V7 / V7.1 / V7.2:** iki seviyeli menü, tek merkezli "Tahsilat al" akışı, sayfa başlıklarında hızlı arama (⌘K), çift sekmeli bildirim merkezi ("Uyarılar" ve denetim kayıtlarından beslenen "Son Hareketler" sekmesi), saf beyaz ve nötr serin gri tablo tasarımı, doktor çalışma alanı, ortak tablolar, doktor bilgisi aktarımı ve sağlayıcısız e-Fatura hazırlığı. Windows kurulumu için [WINDOWS.md](docs/WINDOWS.md), doğrulama için [V7_QA.md](docs/V7_QA.md).

**V7.3:** Özel fiyatı koruyan form, kalem/kur anlık görüntüleri, kalıcı fiş sayacı ve iptal geçmişi, dönem KDV tutarlılığı, yeniden denenebilir gönderim, hazırlık güncelliği ve SQL sayfalaması. **Güncelleme ve migration:** [V7_3.md](docs/V7_3.md).

**V7.5:** Mevcut animasyonlar, çift sekmeli bildirim merkezi, hızlı arama ve klavye kısayolları korunur. Son hareketler ham JSON/teknik satırlar yerine okunabilir iş olayları gösterir; panelden okundu durumu değişir ve son denetim zamanı görünür. Genel bakış, doktor hesabı ve doktor bazlı tahsilat sadeleştirilir. [Sürüm ve kabul notları](docs/V7_5.md).

## Kullanım

- **Genel bakış:** bu ayın iş tutarı ve tahsilatı, son işler ve tahsilat bekleyen doktorlar.
- **Doktorlar:** varsayılan kart görünümü ve isteğe bağlı aranabilir tablo; aktif/pasif kayıtlar, aylık toplamlar ve tüm dönemlerin açık bakiyesi. Doktor detayından iş emri eklenir, devreden borç düzenlenir ve tahsilat kaydedilir.
- **İş emirleri:** günlük, aylık, yıllık ve tüm dönem kayıtları; ayrı formdan ekleme/düzenleme ve PDF çıktısı.
- **Hesap özeti:** dönem toplamı, KDV, devreden borç, tahsilat ve açık bakiye; işler kalem kalem; PDF/Excel çıktısı ve seçilen ay için WhatsApp gönderimi. Tahsilat alınmış dönem kilitlidir.
- **Tahsilat fişi:** her ödeme `TF-2026-00001` biçiminde numaralı tek bir fiştir. Ödeme birden fazla döneme ve açılış borcuna dağılsa da tek fiştir; yazdırılır, PDF alınır ve gerekirse bütün parçalarıyla tek seferde geri alınır (yönetici). İptal fişi saklanır; tahsilat toplamına katılmaz ve numarası yeniden kullanılamaz.
- **Cari ekstre:** doktor detayından açılır; tarih sıralı borç (iş, aylık KDV) ve alacak (fiş) hareketleri ile yürüyen bakiye. Bu ay / son 3 ay / bu yıl / tümü veya özel tarih aralığı; PDF ve WhatsApp ile gönderim.
- **Nakit akışı:** son 12 ayın tahsilatı, aylık hedef (yönetici belirler), alacak yaşlandırması ve önümüzdeki 30 günün beklenen tahsilatı. Tahmin, laboratuvarın kendi geçmiş tahsilat oranlarından hesaplanır; geçmiş yetersizse varsayılan oran kullanıldığı ekranda yazar.
- **Tahsilat al:** tüm tahsilat işlemlerinin tek merkezi (Günlük menüsünde). Dönem ödemeleri, kısmi tahsilat, devreden borç tahsilatı ve geçmiş tahsilat fişleri tek ekranda toplanmıştır; mükerrer menüler sadeleştirilmiştir. Doktor detayındaki **Tahsilat kaydet** ile doğrudan doktora özel tahsilat alınır; hesap özetinin gönderilmiş olması gerekmez.
- **Raporlar ve işlem kataloğu:** dönem raporları, KDV raporu, fiyatlar ve Excel içe aktarımı.
- **Ayarlar:** Genel, Gönderim, Kullanıcılar ve Yedekleme bölümleri; kurum bilgileri, SMTP, kur ve isteğe bağlı doktor portalı.

Hesap özetleri bilgilendirme belgesidir; resmi fatura veya makbuz değildir. KDV yalnızca ilgili dönemin yeni işlerine uygulanır; devreden borca yeniden eklenmez.

**Fatura listesi** (`/makbuzlar/fatura-listesi.xlsx`) KDV uygulanan doktorların aylık kalemlerini muhasebe aktarımı için verir. Belirli bir sağlayıcıya bağlı değildir ve resmi fatura düzenlemez. Doğrulanmamış Luca adaptörü ve arayüzdeki API etkinleştirme seçenekleri kaldırılmıştır. Yeni bir entegrasyon, sağlayıcı seçimi ve resmi API belgeleriyle ayrıca geliştirilmelidir. Mevcut veritabanındaki eski entegrasyon alanları geçmiş kayıtları korumak için tutulur. e-Fatura API'si dış bir sağlayıcıya bağlantı içindir; uygulama dışarıya API hizmeti sunmaz ve erişim token'ı üretmez. Arayüzün JSON istekleri kullanıcı oturumuyla çalışır.

Klavye: **⌘/Ctrl K** her yerde arama ve sayfa açma, **/** liste araması, **Alt N** yeni kayıt, **⌘/Ctrl Enter** form kaydetme, **?** kısayol yardımı. Aparey seçiminde **↑/↓** ve **Enter** kullanılabilir.

## Kurulum

Python 3.13 veya 3.14 kullanın. WhatsApp bağımlılığı için `libmagic` gerekir (`brew install libmagic` veya Debian/Ubuntu'da `sudo apt-get install libmagic1`).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
pre-commit install
cp .env.example .env
```

`.env` içindeki `SECRET_KEY` ve `ENCRYPTION_KEY` değerlerini ayrı, kalıcı ve rastgele değerlerle değiştirin. Her biri için aşağıdaki komutu ayrı çalıştırın:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Yeni kurulumda:

```bash
flask --app run:app db-tools seed
flask --app run:app db upgrade
FLASK_DEBUG=true python run.py
```

Seed yalnızca kurgusal örnek kayıtlar oluşturur; ilk admin şifresini ilk çalıştırmada gösterir. Uygulama [127.0.0.1:5001](http://127.0.0.1:5001) adresinde açılır.

Mevcut veritabanını güncellerken önce yedek alın, sonra migration uygulayın. `seed` çalıştırmak gerekmez. V6, `20261018_01` migration'ı ile tahsilat fişi tablosunu ekler ve mevcut tahsilat satırlarını silmeden fişlere bağlar (v5'te bölünmüş ödemeler tek fişte birleşir).

```bash
flask --app run:app db-tools backup
flask --app run:app db upgrade
```

Şifre sıfırlama ve manuel kur güncelleme:

```bash
flask --app run:app db-tools reset-password --username admin
flask --app run:app refresh-exchange-rate
```

## Veri ve çalıştırma

Gerçek doktor/hasta bilgileri, veritabanları, WhatsApp oturumları ve yedekler `data/` içinde tutulur; Git'e eklenmez. Kaynak koda gerçek kişi bilgileri yazılmaz. `pre-commit` kancaları kişisel veri ve veritabanı dosyalarını kontrol eder. SMTP şifresi uygulama içinde şifrelenir; SQLite dosyasının diskte korunması işletim sisteminin disk şifrelemesine bağlıdır.

Üretimde güçlü anahtarlarla birlikte `SESSION_COOKIE_SECURE=true` ve `FORCE_HSTS=true` ayarlayın. WhatsApp oturumu nedeniyle tek işlem kullanın. Aşağıdaki Gunicorn komutu Linux/macOS içindir; Windows bilgisayar için Waitress ve Görev Zamanlayıcı betikleri `scripts/windows/` içindedir. Hedef cihaz kabulü henüz yapılmadı; [Windows rehberini](docs/WINDOWS.md) izleyin:

```bash
flask --app run:app db upgrade
gunicorn --workers 1 --bind 0.0.0.0:8000 'run:app'
```

Uygulama açıkken gece 02:00'de yedek alınır; o saatte kapalıysa uygulama açıldığında son yedek 26 saatten eskiyse telafi yedeği alınır. Uygulama kapalıyken de yedek almak için macOS'ta aşağıdaki betiği, Windows'ta `scripts/windows/register-tasks.ps1` betiğini kullanın:

```bash
bash scripts/install_backup_schedule.sh
```

Doğrulanmış yedekler `data/backups/` içine yazılır, son 30 yedek saklanır. **Ayarlar → Yedekleme → İkinci yedek klasörü** alanına iCloud Drive veya harici disk yolunu yazarsanız her yedek oraya da doğrulanarak kopyalanır; disk takılı değilse kopya atlanır. Aylık otomatik WhatsApp gönderimi varsayılan olarak kapalıdır; açıldığında ayın 1'inde 09:30'da, uygulama o an kapalıysa ayın ilk 7 günü içinde açıldığında bir kez gönderir.

Uygulamayı demo veya kopya bir veritabanıyla çalıştırırken `SCHEDULER_ENABLED=false` kullanın; aksi halde telafi yedekleri gerçek `data/backups/` klasörüne yazılır.

## Doğrulama

```bash
ruff check app/ tests/ migrations/ scripts/ run.py
ruff format --check app/ tests/ migrations/ scripts/ run.py
mypy app
pytest -m 'not e2e' --cov=app --cov-report=term-missing --cov-fail-under=90
playwright install chromium
pytest -m e2e --browser chromium
```

CI'da birim/entegrasyon testleri için **%90 toplam satır/dal kapsamı** barajı korunur. Tarayıcı testleri, giriş/iş emri/tahsilat akışını, Türkçe aramayı ve erişilebilirliği doğrular. Güncel test sonucu CI çıktısından okunmalıdır.

## Yapı

```text
app/models/       Veritabanı modelleri ve örnek kayıtlar
app/routes/       Flask rotaları ve arayüzün oturumla çalışan JSON uçları
app/services/     Hesap, tahsilat, PDF, Excel, kur ve gönderim servisleri
app/templates/    Jinja2 ekranları
app/static/       Ortak CSS, JavaScript ve yerel bağımlılıklar
migrations/       Alembic şema geçişleri
tests/            Birim, entegrasyon ve Playwright testleri
scripts/          Veri kontrolü ve yedekleme kurulumu
```

Güncel işler [TODO.md](TODO.md), geliştirme kuralları [CLAUDE.md](CLAUDE.md) içinde tutulur.
