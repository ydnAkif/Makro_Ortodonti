# Yapılacaklar · V6

Son güncelleme: 17 Ekim 2026. [V6 notları ve ekranlar](docs/V6.md).

## V6'da tamamlandı

- [x] Tahsilat fişi: numaralı fiş, bölünmüş ödemenin tek fişte izlenmesi, yazdırma/PDF, fiş düzeyinde geri alma; eski hareketler migration ile fişlere bağlandı.
- [x] Doktor cari ekstresi: tarih sıralı borç/alacak ve yürüyen bakiye, dönem seçimi, PDF ve WhatsApp gönderimi.
- [x] Nakit akışı: 12 aylık tahsilat, aylık hedef, alacak yaşlandırması, geçmiş tahsil oranlarından 30 günlük tahmin.
- [x] Kaçan işleri telafi: aylık özet, otomatik gönderim (ilk 7 gün), günlük hatırlatıcı ve yedek; ikinci yedek klasörü.
- [x] Yeni görsel dil (v6.css, tek stil dosyası), yeni kabuk ve genel bakış, koyu tema, PDF paleti.
- [x] V5 incelemesindeki yedi hata: Türkçe dosya adlı PDF'ler, KDV değişiminde kaybolan tahsilat, yarım silinen ödemeler, personelin özet silmesi, portal yönlendirme döngüsü, günlük görünüm hesapları, aralık dışı parametreler.

## Sonraki işler

- [ ] Seçilen e-Fatura sağlayıcısının resmi API belgeleriyle bağlantıyı kur; test ortamında doğrula.
- [ ] Tutarları Türkçe biçimde (`₺1.234,56`) göster. Bugün ekranlarda `₺1,234.56` kullanılıyor, PDF'ler zaten Türkçe biçimde. Değişiklik testlerdeki metin karşılaştırmalarını da etkiler, bu yüzden ayrı bir iş olarak yapılmalı.
- [ ] Aparey/ekstra kayıtlarını veri kaybettirmeyen bir migration ile yapılandırılmış JSON alanına taşımanın gerekliliğini değerlendir.

Yeni ayar, gösterge veya ekran yalnızca somut kullanım ihtiyacıyla eklenir. %90 CI kapsam eşiği korunur.
