# Makro Ortodonti

Ortodonti laboratuvarı için doktor, iş emri, aylık hesap özeti ve tahsilat takibi. Flask, SQLAlchemy ve SQLite kullanır. Tutarlar TL olarak saklanır; işlem kataloğu EUR, USD ve TL fiyatlarını destekler.

## Kullanım

- **Genel bakış:** bu ayın iş emirleri, hesapları ve toplam açık bakiye.
- **Doktorlar:** varsayılan kart görünümü ve isteğe bağlı aranabilir tablo; aktif/pasif kayıtlar, aylık toplamlar ve tüm dönemlerin açık bakiyesi. İş emri eklemek için doktorun satırındaki **İş emri ekle** bağlantısı kullanılır.
- **İş emirleri:** günlük, aylık, yıllık ve tüm dönem kayıtları; ayrı formdan ekleme/düzenleme ve PDF çıktısı.
- **Hesap özeti:** dönem toplamı, KDV, devreden borç, tahsilat ve açık bakiye; PDF/Excel çıktısı ve seçilen ay için WhatsApp gönderimi.
- **Tahsilatlar:** dönem ödemeleri, kısmi tahsilat ve açılış borcu tahsilatı.
- **Raporlar ve işlem kataloğu:** dönem raporları, KDV raporu, fiyatlar ve Excel içe aktarımı.
- **Ayarlar:** Genel, Gönderim, Kullanıcılar, Yedekleme ve Gelişmiş bölümleri; kurum bilgileri, SMTP, kur ve isteğe bağlı doktor portalı.

Hesap özetleri bilgilendirme belgesidir; resmi fatura veya makbuz değildir. KDV yalnızca ilgili dönemin yeni işlerine uygulanır; devreden borca yeniden eklenmez.

**Fatura listesi** (`/makbuzlar/fatura-listesi.xlsx`) KDV uygulanan doktorların aylık kalemlerini muhasebe aktarımı için verir. Belirli bir sağlayıcıya bağlı değildir ve resmi fatura düzenlemez. Doğrulanmamış Luca adaptörü ve arayüzdeki API etkinleştirme seçenekleri kaldırılmıştır. Yeni bir entegrasyon, sağlayıcı seçimi ve resmi API belgeleriyle ayrıca geliştirilmelidir. Mevcut veritabanındaki eski entegrasyon alanları geçmiş kayıtları korumak için tutulur.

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

Mevcut veritabanını güncellerken önce yedek alın, sonra migration uygulayın. `seed` çalıştırmak gerekmez. Bu arayüz temizliği yeni migration gerektirmez.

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

Üretimde güçlü anahtarlarla birlikte `SESSION_COOKIE_SECURE=true` ve `FORCE_HSTS=true` ayarlayın. WhatsApp oturumu nedeniyle tek worker kullanın:

```bash
flask --app run:app db upgrade
gunicorn --workers 1 --bind 0.0.0.0:8000 'run:app'
```

Uygulama açıkken gece 02:00'de yedek alınır. Uygulama kapalıyken de macOS yedeği almak için:

```bash
bash scripts/install_backup_schedule.sh
```

Doğrulanmış yedekler `data/backups/` içine yazılır, son 30 yedek saklanır. Harici yedek kopyalarını ayrıca yönetin. Aylık otomatik WhatsApp gönderimi varsayılan olarak kapalıdır; ayarlardan açıldığında her ayın 1'inde 09:30'da önceki ayın özetlerini gönderir.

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
app/routes/       Flask rotaları ve salt okunur /api/v1 API'si
app/services/     Hesap, tahsilat, PDF, Excel, kur ve gönderim servisleri
app/templates/    Jinja2 ekranları
app/static/       Ortak CSS, JavaScript ve yerel bağımlılıklar
migrations/       Alembic şema geçişleri
tests/            Birim, entegrasyon ve Playwright testleri
scripts/          Veri kontrolü ve yedekleme kurulumu
```

Güncel işler [TODO.md](TODO.md), geliştirme kuralları [CLAUDE.md](CLAUDE.md) içinde tutulur.
