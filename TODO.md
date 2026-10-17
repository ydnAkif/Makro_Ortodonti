# Yapılacaklar

Son güncelleme: 17 Ekim 2026.

## Tamamlanan temizlik

- [x] İstenmeyen hızlı iş emri, tek tık KDV değiştirme ve hızlı tahsilat uç noktalarını kaldır.
- [x] Doktor kartlarını varsayılan olarak koru; isteğe bağlı tablo görünümünü ve canlı aramada görünüm tercihini destekle.
- [x] Ana ekrandaki numaralı akışı ve tekrarlanan işlem düğmelerini kaldır.
- [x] Hesap özeti tablosunu sadeleştir; net/KDV, devreden borç ve tahsilat bilgisini koru.
- [x] Liste başlıklarını, menü adlarını ve ortak stilleri tutarlı hâle getir; sayfaya özel stil yığınını kaldır.
- [x] Hesap özeti sayfalamasını görünür yap ve özet tutarlarını tüm filtrelenmiş sonuçlardan hesapla.
- [x] Aylık gönderimi yalnızca ay görünümünde sun; diğer dönemlerde yanlış aya gönderim riskini kaldır.
- [x] Doğrulanmamış Luca adaptörünü, API ayarlarını ve silinen rotalara giden bağlantıları kaldır.
- [x] Sağlayıcıdan bağımsız fatura Excel listesini ayrı serviste tut; resmi fatura düzenlenmediğini açıkla.
- [x] Kullanılmayan ana ekran sorgularını ve mobil hızlı eylem menüsünü kaldır; doktorların kart/tablo tercihini koru.
- [x] README'yi mevcut işleyişe göre kısalt; eski sürümlere ait tekrarları ve geçersiz özellik iddialarını kaldır.

- [x] Ayarları Genel, Gönderim, Kullanıcılar, Yedekleme ve Gelişmiş bölümlerine ayır; alan etiketlerini ve bölüm bağlantılarını düzelt.
- [x] Doktor kartından veri indirme/maskeleme düğmelerini kaldır; tekrarlanan sayfalamayı tek bileşene indir.
- [x] Portal açılışındaki çoklu kayıt hatasını ve anonimleştirme yönlendirmesini düzelt; dışa aktarım, SMTP, yedekten dönüş ve kullanıcı yönetimini test et.

17 Ekim doğrulaması: 544 birim/entegrasyon testi ve 13 tarayıcı testi geçti. Toplam kapsam %91,74; %90 CI eşiği değiştirilmedi. `ruff check`, `ruff format --check` ve `mypy app` temiz.

## Sonraki işler

- [ ] E-fatura gerekiyorsa önce sağlayıcıyı ve resmi API belgelerini belirle; test ortamında doğrulama olmadan canlı fatura oluşturma özelliği ekleme.
- [ ] İş emri aparey/ekstra alanlarını geriye uyumlu, veri kaybettirmeyen bir migration ile yapılandırılmış JSON depolamaya taşımanın gerekliliğini değerlendir.

Yeni özellikler açık bir ihtiyaç olduğunda eklenir. Hızlı giriş, yeni gösterge kartları veya yeni ekran adları varsayılan olarak kapsamda değildir. CI kapsam eşiği %90 olarak korunur; test sonuçlarının kaynağı CI çıktısıdır.
