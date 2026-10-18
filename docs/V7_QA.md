# V7 doğrulama kaydı

18 Ekim 2026 · macOS geliştirme bilgisayarı · Python 3.13 · Chromium · v7.0.0

## Kalite kapıları

| Kontrol | Sonuç |
|---|---|
| `ruff check app/ tests/ migrations/ scripts/ run.py serve.py` | Geçti |
| `ruff format --check app/ tests/ migrations/ scripts/ run.py serve.py` | Geçti |
| `mypy app` | 64 kaynak dosyada hata yok |
| `pytest -m "not e2e" --cov=app --cov-fail-under=90` | 602 test geçti; kapsam **%92,66** |
| `pytest -m e2e --browser chromium` | 23 test geçti |
| Commit kancaları | Ruff, biçim ve KVKK/SQLite korumaları çalıştırılır |

Başlangıç ölçümü: 580 birim/entegrasyon testi, %90,19 kapsam ve 15 Chromium testi yeşildi. Başlangıçta Chromium macOS sandbox altında açılamadı; hayali test verileriyle sandbox dışında çalıştırıldı. Testler silinmedi ve kapsam eşiği düşürülmedi. Bilerek değişen beklentiler: yeni `page-head` başlıkları, iş emri tablosunun varsayılan olması (günlük defter testi açıkça `gorunum=defter` kullanır), yıllık dökümün Bilgiler sekmesine taşınması, eksik bilgiye fatura ünvanının katılması ve varlık sürümünün mevcut sürümden okunması. Genel gezinmedeki Tahsilat al bağlantısı nedeniyle doktor tahsilat testi ana içerikle sınırlandı.

## Görsel ve erişilebilirlik

- **36 ekran/durum × 2 genişlik × 2 tema = 144 birleşim.** 1440 px masaüstü ve 390 px telefon, açık ve koyu tema.
- Her görünümde HTTP 200, axe `wcag2a`/`wcag2aa`, sayfa yatay taşması ve JavaScript hataları kontrol edildi. **0 axe ihlali, 0 sayfa taşması, 0 JavaScript hatası.** [Makine tarafından okunabilir sonuçlar](arsiv/v7-ui-checks.json).
- Doktor sekmeleri (beşi), tablolar, ay kapanışı, tahsilat, nakit akışı, rapor alt sekmeleri, WhatsApp/mesaj araçları, ayar alt bölümleri, katalog, doktor/katalog/iş emri/eski dönem/devreden ödeme formları, iki aktarım, bildirimler, e-Fatura hazırlığı ve gerçek **hayali doktor oturumundaki** portal kontrol edildi.
- Koyu masaüstü ve telefon görünümleri toplu temas sayfalarından incelendi; genel bakış, doktor alanı, portal ve dönem ödeme formu ayrıca tam boy açıldı. Takvim/pasif sayfalama kontrastı, para birimi etiketi ve eski ödeme formunun mobil taşması düzeltildi.
- Genel bakışta iş emri kartı ile grafikler arasındaki büyük boşluk kaldırıldı; güncel hayali veriyle mesafe yaklaşık **43 px**. Son fişler ayrı üç sütunlu sıradır. Geometri regresyon testi grafiklerin karttan en fazla 80 px sonra başladığını doğrular.
- Menü/grup daraltma tercihi, doktor sekmesi URL'si, sütun tercihi, satır seçimi, son açılanlar ve Alt+Enter gerçek klavye/tarayıcı akışıyla testlidir. Sistem “Hareketi azalt” tercihi testlerde açıktır; hareket davranışını koruyan önceki hover testi de yeşildir.

36 teslim ekran görüntüsü `docs/images/v7-*.png` altındadır. Tüm kayıtlar kurgusaldır. Demo: `DATABASE_URL=sqlite:////tmp/makro-v7-demo/demo.db`, scheduler ve WhatsApp otomatik bağlantısı kapalı; yedek ve oturum yolları da `/tmp` altındadır. Waitress yalnız `127.0.0.1` üzerinde denenmiştir.

## Veri koruma ve migration

- **Canlı veritabanı açılmadı veya yükseltilmedi.** Önceden alınmış gerçek yedek yalnız okunarak `/tmp` altına kopyalandı; denemeler bu kopyada yapıldı. Kopya kontrol bitince silindi; kişisel kayıtlar kaynaklara, testlere veya görsellere alınmadı.
- İleri → geri → ileri migration: 237 doktorun bütün bakiyeleri eşit; `luca_*` → `einvoice_*` değerleri aynı; `PRAGMA integrity_check` başarılı.
- Boş veritabanında `flask db upgrade` + `flask db-tools seed` çalıştı. Tarihsel başlangıç migration'ı güncel metadata oluşturduğundan, yeni migration'lar mevcut sütun/tablolara uyumlu hale getirildi. Otomatik test sıfırdan kurulumu ve geri/ileri turunu korur.
- Toplu bakiye sorgusu referans hesapla; eski ödeme alanı, gerçek ödeme satırları, fazla ödeme ve açılış borcunda karşılaştırılır. Tek SQL sorgusu olduğu doğrulanır.
- Excel aktarımı, onaydan önce yazmama ve arada değişmiş kaydı ezmeme testleriyle korunur. Bildirim okuma durumu kullanıcılar arasında ayrıdır.
- Aynı saniyedeki iki yedek farklı dosyadır. Sabit zamanla isim çakışması taklit edildiğinde var olan yedeğin değişmediği testlidir. Eski saniyeli yedek adları da okunabilir.
- e-Fatura numara sayacı migration'dan gelen eski numaraları yeniden kullanmaz. Hazırlıkta devreden borç eklenmez; KDV/eksik bilgi ve işlenmiş belge kontrolleri testlidir. Gerçek sağlayıcı yoktur.

## Windows ve canlı kabul sınırı

PowerShell, Görev Zamanlayıcı, Windows dosya/yol davranışı, Neonize yerel Windows kütüphanesi, gerçek WhatsApp eşleştirmesi/gönderimi ve Windows PDF yazdırması **Windows üzerinde denenmedi**. Betikler, tek süreçli sunucu giriş noktası ve mevcut platformda PDF/servis testleri, Windows cihaz kabulünün yerine geçmez. Gece görevinin mevcut kaydı kullanıcı oturumu açıkken çalışır; bu işletim koşulu [Windows rehberinde](WINDOWS.md) açıkça belirtilmiştir.

Sahibin gerçek Excel'i, gerçek veritabanına migration uygulanması, imzalı UBL-TR XML/GİB şema doğrulaması ve entegratör test faturası yapılmadı. Gerçek kurulumda sahibi önce yedek almalı, sonra `db upgrade` çalıştırmalı ve Windows kabul adımlarını tamamlamalıdır.
