# V8.1 hata avı (18 Ekim 2026)

Demo veritabanında (hayali doktorlar, açılış borcu, KDV'li/KDV'siz, kısmi ödeme, iptal fişi, fatura taslağı), yönetici olarak, 1440 px masaüstünde yapıldı. Gerçek veritabanına dokunulmadı.

## Yöntem

1. **Otomatik tarama:** giriş yapılıp her sayfadaki her bağlantı izlendi (yaklaşık 200 farklı sayfa/sorgu: bütün sekmeler, sıralamalar, görünümler, filtreler, raporlar). Aranan: HTTP hatası, tarayıcı/JS hatası, ekranda "None", "undefined", "NaN", ham şablon işareti, Python nesne metni.
2. **İndirmeler:** 13 PDF/Excel bağlantısı gerçek dosya mı (`%PDF-` / xlsx imzası) kontrol edildi.
3. **İşlem düğmeleri gerçek tarayıcıda tıklandı:** her işlemde açılan onay penceresinin türü ve sonuç mesajı kaydedildi.
4. **CSS birleştirmesi:** 33 sayfa × açık/koyu tema ve açılır pencereler, eski ve yeni CSS ile ekran görüntüsü alınarak piksel piksel karşılaştırıldı.

## Bulunan ve düzeltilenler

| Ekran | Sorun | Düzeltme |
|---|---|---|
| Her sayfa geçişi | Konsolda "Transition was aborted" JS hatası (sayfa geçiş animasyonu hızlı yönlendirmede iptal oluyor, yakalanmıyordu); "azaltılmış hareket" açıkken de animasyon devredeydi | Geçiş yalnız hareket tercihinde açık; iptal sessizce yakalanıyor. Tekrar taramada 0 JS hatası |
| İş emirleri (varsayılan tablo görünümü) | Silme düğmesi yoktu; silmek için defter görünümüne geçmek gerekiyordu | Satır işlemlerine "sil" eklendi (onay + 30 sn geri al) |
| İş emirleri silme/düzenleme sonrası | Yalnız gün/ay görünümüne dönülüyordu; yıl/tümü görünümünden gelen "bugün"e düşüyordu, defter/tablo seçimi ve sıralama kayboluyordu | `return_url`: kullanıcı tam olarak geldiği görünüme döner (doğrulandı: yıl + tutara göre sıralı tablo, defter yıl görünümü) |

Önceki v8 düzeltmeleri (aynı gün): sil → WhatsApp onayı (onay türleri artık işlemden belirleniyor; 25 onayın hepsi doğru), ödeme açılış borcuna düşünce görünmemesi, Ayarlar şablonundaki bozuk başlık bloğu.

## Sorunsuz çalışanlar (bu turda denenen)

İş emri ekleme (doktor ve katalogdan işlem seçimi, fiyatın gelmesi), düzenleme, kopyalama, silme ve geri alma · tahsilat alma ve fiş · fiş iptali (Silme onayı) · hesap özeti e-posta/WhatsApp (bağlantı yokken anlaşılır mesaj, doğru onay türü) · doktor ekleme ve pasife alma · hızlı not · Ayarlar'ın bütün bölümlerini kaydetme · test e-postası (SMTP yokken mesaj) · şimdi yedekle · güvenli geri yükleme ve dosyadan geri yükleme · klasör seçici · bildirim denetleme ve okundu işaretleme (rozet azalıyor) · katalogdan silme · ⌘K arama · Alt+N / Alt+T kısayolları · Faturalanacaklar toplu taslak · sıfırlamada yanlış onay kelimesi · bütün PDF ve Excel indirmeleri.

## Denenmeyenler

- Personel (staff) rolüyle ayrı tur.
- Gerçek WhatsApp bağlantısı ve gönderimi, gerçek SMTP.
- Excel aktarımları (doktor, doktor bilgisi, geçiş): ayrı provada ele alınacak (V8_1_PROMPTS #4).
- Windows'ta deneme.
