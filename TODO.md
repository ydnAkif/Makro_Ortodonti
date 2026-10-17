# Yapılacaklar · V5

Son güncelleme: 17 Ekim 2026. Masaüstü kullanımına odaklanılır. [Ekranlar ve kullanım](docs/V5.md).

## Tamamlandı

- [x] Genel bakışı son işler, tahsilat bekleyenler ve dört hesap göstergesiyle sadeleştir.
- [x] Doktor kartlarını ve görünüm tercihini koru; hafif animasyonları geri getir.
- [x] Doktor hesabında geniş iş listesi, tutarlı dönem filtreleri ve açılır ayrıntılar sun.
- [x] Devreden borç düzenleme ve tam/kısmi tahsilatı doktor hesabından erişilebilir yap.
- [x] Ayarları dört bölüme indir; gereksiz API token ve toplu veri sıfırlama panellerini kaldır.
- [x] KVKK işlem düğmelerini doktor detayından kaldır; tekrarlanan sayfalamayı tek bileşende tut.
- [x] Genel arama/sayfa açma, liste arama, yeni kayıt ve form kaydetme kısayollarını ekle.
- [x] Aparey/ekstra seçimlerini klavyeyle kullanılabilir yap; form düğmelerini erişilebilir tut.
- [x] İstenmeyen hızlı iş emri girişini ve doğrulanmamış Luca adaptörünü kaldır; Excel aktarımını sağlayıcıdan bağımsız tut.
- [x] Dış API hizmeti/token üretimini kaldır; dış sağlayıcıya e-Fatura bağlantısının kapsamını açıkla.
- [x] README ve V5 kullanım notlarını kurgusal masaüstü ekran görüntüleriyle güncelle.

17 Ekim doğrulaması: masaüstü ekranları, klavye ve borç/tahsilat akışları kontrol edildi. Birim/entegrasyon ve tarayıcı kontrolleri geçti; toplam kapsam **%91,74**, mevcut %90 eşiği korundu. Ruff ve mypy temiz.

## Sonraki işler

- [ ] Kullanıcının geliştireceği e-Fatura modülü için seçilen sağlayıcının resmi API belgeleriyle bağlantıyı kur; test ortamında doğrula.
- [ ] Aparey/ekstra kayıtlarını veri kaybettirmeyen bir migration ile yapılandırılmış JSON alanına taşımanın gerekliliğini değerlendir.

Yeni ayar, gösterge veya hızlı giriş ekranı yalnızca somut kullanım ihtiyacıyla eklenir. Mevcut %90 CI kapsam eşiği korunur; V5 için yeni bir test yığını oluşturulmaz.
