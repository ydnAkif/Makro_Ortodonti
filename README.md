# Makro Ortodonti · V8.1

Ortodonti laboratuvarı için doktor, iş emri, aylık hesap özeti ve tahsilat takibi. Masaüstü uygulamasıdır (lab bilgisayarında geniş tarayıcı penceresi); Flask, SQLAlchemy ve SQLite kullanır. Tutarlar TL olarak saklanır; işlem kataloğu EUR, USD ve TL fiyatlarını destekler.

**Canlıya geçiş:** Laboratuvar 1 Ocak 2027'de Windows bir bilgisayarda kullanmaya başlar ve kâğıt defteri bırakır. Açılış borçları ve mevcut işler Excel'den aktarılır, her ayın 1'inde hesap özetleri WhatsApp'tan gider. Adım adım kontrol listesi: [docs/GECIS.md](docs/GECIS.md).

Hesap özetleri bilgilendirme belgesidir; resmi fatura veya makbuz değildir. e-Fatura entegratörü henüz bağlı değil; uygulama yalnızca fatura taslağı hazırlar.

## Belgeler

| Belge | İçerik |
|---|---|
| [docs/V8.md](docs/V8.md) | Güncel sürüm: v8.0 – v8.1'de değişenler, para kuralları, ayarlar |
| [docs/GECIS.md](docs/GECIS.md) | 1 Ocak kontrol listesi ve geçiş provası sonucu |
| [docs/V8_1_QA.md](docs/V8_1_QA.md) | Ekran ekran hata avı raporu |
| [docs/V8_2_PROMPTS.md](docs/V8_2_PROMPTS.md) | Sıradaki işler için hazır komutlar |
| [docs/WINDOWS.md](docs/WINDOWS.md) | Windows kurulumu ve kabul maddeleri |
| [TODO.md](TODO.md) | Yapılanlar ve yapılacaklar |
| [CLAUDE.md](CLAUDE.md) | Geliştirme kuralları (yapay zekâ oturumları dahil) |
| `docs/V7*.md`, [docs/arsiv/](docs/arsiv/) | Eski sürüm notları |

## Kullanım

- **Genel bakış:** bu ayın iş tutarı ve tahsilatı, yapılacaklar, son işler, borçlular ve grafikler.
- **İş emirleri:** tablo (varsayılan) ve günlük defter görünümü; gün, ay, yıl ve tümü. Formda doktor ve işlem katalogdan seçilir, fiyat ve kur gelir. Kopyalama, silme (30 sn geri al) ve PDF/Excel çıktısı var.
- **Doktorlar:** kart (sayfa başına 24) ve tablo görünümü; doktor sayfasında özet, işler, ekstre, ödemeler ve bilgiler sekmeleri, hızlı not ve hatırlatma.
- **Tahsilat al:** tek arama kutusu ve borçlu doktor listesi (açık bakiye, en eski borç ve yaşı, son ödeme). Doktor seçilince ödeme formu, dağılım önizlemesi ve **ödenecek işlemler** listesi açılır. **Ödeme önce devreden (açılış) borca, sonra en eski aya düşer.** Her ödeme `TF-2026-00001` biçiminde numaralı tek fiştir; yönetici fişi bütün parçalarıyla iptal edebilir, iptal fişi saklanır.
- **Hesap özeti ve ay kapanışı:** dönem işleri kalem kalem, KDV, devreden borç, bu ay alınan ödeme ve açık bakiye; PDF, Excel, WhatsApp ve e-posta. Ödeme alınmış ayda hasta adı ve not düzeltilebilir; tarih, işlem ve tutar kilitlidir.
- **Cari ekstre:** tarih sıralı borç ve ödeme hareketleri ile yürüyen bakiye; PDF ve WhatsApp.
- **Faturalanacaklar:** KDV'li doktorlar için aylık işe göre ya da **tahsilata göre (ödenen tutar kadar, KDV dahil)** fatura taslağı; taslak görüntüleme, silme, toplu hazırlama.
- **Nakit akışı ve raporlar:** 12 aylık tahsilat, hedef, alacak yaşlandırması, 30 günlük tahmin; dönem ve KDV raporları.
- **Bildirim merkezi:** WhatsApp bağlantısı, başarısız gönderim, gecikmiş borç, yedek ve kur uyarıları; son hareketler.
- **Ayarlar:** laboratuvar bilgileri; gönderim ve doktor portalı; hatırlatma ve uyarılar (ödeme hatırlatıcısı, gecikme sınırı, aylık hedef, bildirim sesi); fatura hazırlama (elle / ay sonunda toplu / tahsilat alınınca); e-posta (test düğmeli); döviz kurları; yedekleme (ikinci klasör için Gözat, güvenli geri yükleme, dosyadan geri yükleme); sistem bilgisi ve kullanım sayacı; veritabanını sıfırlama; kullanıcılar.

KDV (%10) yalnızca ilgili ayın yeni işlerine uygulanır; devreden borca yeniden eklenmez.

Klavye: **⌘/Ctrl K** her yerde arama, **/** sayfa içi arama, **Alt N** yeni kayıt, **Alt T** tahsilat al, **Alt K** ay kapanışı, **⌘/Ctrl Enter** kaydet, **⇧⌘/Ctrl Shift Enter** kaydet ve yenisini aç, **?** kısayol yardımı.

## Kurulum

Python 3.13 veya 3.14 kullanın. WhatsApp bağımlılığı için `libmagic` gerekir (`brew install libmagic`; Debian/Ubuntu'da `sudo apt-get install libmagic1`). Windows kurulumu için [docs/WINDOWS.md](docs/WINDOWS.md).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
pre-commit install
cp .env.example .env
```

`.env` içindeki `SECRET_KEY` ve `ENCRYPTION_KEY` için ayrı, kalıcı ve rastgele değerler üretin (her biri için ayrı çalıştırın):

```bash
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Yeni kurulum:

```bash
flask --app run:app db upgrade
flask --app run:app db-tools seed
FLASK_DEBUG=true python run.py
```

Seed yalnızca hayali örnek kayıtlar oluşturur ve ilk yönetici şifresini bir kez gösterir. Uygulama [127.0.0.1:5001](http://127.0.0.1:5001) adresinde açılır.

## Güncelleme

Her güncellemeden sonra, uygulama kapalıyken, terminalde sanal ortam etkinken (`source .venv/bin/activate`):

```bash
flask --app run:app db-tools backup
flask --app run:app db upgrade
```

Güncel veritabanı sürümü `20261019_02`'dir; Ayarlar > Sistem'de görünür ve geride kalmışsa orada uyarı çıkar.

Şifre sıfırlama ve elle kur güncelleme:

```bash
flask --app run:app db-tools reset-password --username admin
flask --app run:app refresh-exchange-rate
```

## Veri, yedek ve çalıştırma

Gerçek doktor bilgileri, veritabanı, WhatsApp oturumu ve yedekler `data/` içindedir ve Git'e eklenmez. Kaynak koda gerçek kişi bilgisi yazılmaz; `pre-commit` kancaları kişisel veriyi ve veritabanı dosyalarını engeller. SMTP şifresi uygulama içinde şifrelenir.

- Doğrulanmış yedekler her gece 02:00'de `data/backups/` içine alınır, son 30 yedek saklanır. Uygulama o saatte kapalıysa açıldığında telafi edilir. Uygulama kapalıyken de yedek için macOS'ta `bash scripts/install_backup_schedule.sh`, Windows'ta `scripts/windows/register-tasks.ps1`.
- Ayarlar > Yedekleme'de seçilen ikinci klasöre (iCloud Drive, harici disk) her yedek ayrıca kopyalanır.
- Geri yükleme her zaman önce mevcut veritabanının güvenlik yedeğini alır; eski sürüm bir yedek geri yüklenirse yapısı otomatik güncellenir.
- WhatsApp oturumu ve zamanlayıcı nedeniyle tek işlem çalışır. Windows'ta Waitress (`serve.py`), Linux/macOS'ta `gunicorn --workers 1 --bind 0.0.0.0:8000 'run:app'`. Üretimde `SESSION_COOKIE_SECURE=true` ve `FORCE_HSTS=true`.
- Demo veya kopya veritabanıyla çalışırken `SCHEDULER_ENABLED=false` kullanın; aksi halde telafi yedekleri gerçek `data/backups/` klasörüne yazılır.

## Doğrulama

```bash
ruff check app/ tests/ migrations/ scripts/ run.py serve.py
ruff format --check app/ tests/ migrations/ scripts/ run.py serve.py
mypy app
pytest -n auto -m "not e2e" --cov=app --cov-fail-under=80
playwright install chromium
pytest -m e2e --browser chromium
```

Birim ve entegrasyon testleri paralel çalışır (yaklaşık 1 dakika); CI'da kapsam sınırı %80'dir. Tarayıcı testleri giriş, iş emri ve tahsilat akışlarını, Türkçe aramayı ve erişilebilirliği (axe) doğrular. Test yazma ve çalıştırma kuralı [CLAUDE.md](CLAUDE.md) "Testing policy" bölümündedir: çalışırken test koşulmaz, sonda yalnız ilgili testler; yeni test yalnız para, KDV, fiş kuralları ve veri kaybı riski için yazılır.

## Yapı

```text
app/models/       Veritabanı modelleri ve örnek kayıtlar
app/routes/       Flask rotaları ve oturumla çalışan JSON uçları
app/services/     Hesap, tahsilat, PDF, Excel, kur, gönderim, yedek, kullanım sayacı
app/templates/    Jinja2 ekranları
app/static/       Tek stil dosyası (v6.css, başında bölüm dizini), JavaScript, yerel bağımlılıklar
migrations/       Alembic şema geçişleri
tests/            Birim, entegrasyon ve Playwright testleri
scripts/          Kişisel veri kontrolü, yedekleme ve Windows betikleri
docs/             Sürüm notları, geçiş listesi, QA raporu, sıradaki işler
```
