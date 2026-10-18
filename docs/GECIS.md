# 1 Ocak 2027 · Canlıya geçiş kontrol listesi

Kâğıt defter bu sabahtan itibaren bırakılır; uygulama tek kayıt olur. Sırayla yapın, bir adım hata verirse durun.

## Aralık sonunda (31 Aralık'a kadar)

1. **Uygulama güncel mi?** Ayarlar > Sistem'de sürüm 8.1.0 ve "Veritabanı sürümü" yanında uyarı olmamalı. Uyarı varsa uygulamayı kapatıp çalıştırın:
   ```
   flask --app run:app db-tools backup
   flask --app run:app db upgrade
   ```
2. **Doktorların KDV ayarı:** KDV uygulanacak her doktorun kartında "KDV uygulanır" işaretli olsun. Aktarım KDV'yi o anki ayara göre hesaplar; sonradan değiştirmek ödeme alınmış ayları değiştirmez.
3. **Excel'i hazırlayın** (Doktorlar > Aktarım > Geçiş aktarımı > "Örnek şablon" ile aynı yapı):
   - *İş emirleri sayfası:* Tarih, Doktor, Hasta, İşlem, Tutar (+ isteğe bağlı Ekstra, Ekstra tutar, Not). Başlıklar "Hekim", "Aparey", "Fiyat" gibi de yazılabilir.
   - *Devreden borçlar sayfası:* Doktor, Devreden borç. **Her doktor tek satır.**
   - **Tutarlar KDV hariç** yazılır; KDV'li doktorlarda %10'u uygulama ekler.
   - **Çifte borç olmasın:** Devreden borç, Excel'deki iş emirlerinin tarihinden **önceki** borçtur. Örnek: Aralık işlerini satır satır aktarıyorsanız, devreden borç 30 Kasım'daki borçtur. Aralık işleri devreden borcun içindeyse Aralık'ı ayrıca aktarmayın.
   - Doktor adları sistemdekiyle aynı kişi olmalı; "Dr.", "Dt.", büyük/küçük harf ve boşluk farkı sorun değil.
   - Tutar hücresine yazı yazmayın ("?" , "sonra"); bu satırlar hata olarak gösterilir ve aktarılmaz.

## 1 Ocak sabahı

4. **Yedek alın:** Ayarlar > Yedekleme > "Şimdi yedekle". İkinci yedek klasörü (Gözat ile seçilir) tanımlıysa kopya oraya da gider.
5. **Deneme verilerini temizleyin:** Ayarlar > Veritabanını sıfırla.
   - "Açılış borçlarını sıfırla" işaretli kalsın.
   - Doktorlar sistemde doğruysa "Doktorları da sil" **işaretlemeyin**.
   - Onay kutusuna `SIFIRLA` yazın. Sıfırlamadan önce otomatik yedek alınır.
6. **Aktarım önizlemesi:** Doktorlar > Aktarım > Geçiş aktarımı > dosyayı seçin > Önizle. Onaylamadan hiçbir şey yazılmaz.
   - *Hatalı satır* sayısı 0 olana kadar Excel'i düzeltip yeniden yükleyin (tarih okunamadı, tutar okunamadı, doktor yok, doktor iki kez, birden fazla doktora uyuyor).
   - *Yeni doktor oluşturulacak* listesi çıkıyorsa adları kontrol edin; aynı doktor ikinci kez açılmasın.
   - *Çifte borç kontrolü* uyarısı çıkarsa 3. maddedeki kuralı kontrol edin.
   - Önizlemedeki toplamı Excel'deki toplamla karşılaştırın: devreden borç + iş emirleri (+ KDV'li doktorlarda %10).
7. **Onayla ve aktar.** Aynı dosya yanlışlıkla iki kez aktarılırsa ikinci seferde iş emirleri "zaten var" sayılır.
8. **Kontrol:** 3–5 doktorun kartında açık bakiye ve cari ekstreyi Excel'le karşılaştırın. Tahsilat al ekranındaki toplam açık bakiye Excel toplamıyla aynı olmalı.
9. **Yeniden yedek alın** (aktarılmış hâl).

## İlk günler

10. Günlük iş emirlerini girin. Ödeme alındığında Tahsilat al ekranından doktoru seçin: ödeme **önce devreden borca**, sonra en eski aya düşer. Formun altındaki "Ödenecek işlemler" neyin ödendiğini gösterir.
11. Ödenen kadar fatura kesilecekse fiş sayfasındaki "Ödenen kadar fatura taslağı" ya da Faturalanacaklar > "Tahsilata göre fatura" kullanılır. e-Fatura entegratörü bağlanana kadar bunlar yalnız taslaktır.
12. **1 Şubat:** Ocak hesap özetleri sabah otomatik hazırlanır. Ay kapanışı ekranında kontrol edip WhatsApp ile gönderin (otomatik gönderim açıksa 09:30'da gider).

## Prova sonucu (18 Ekim 2026, hayali veriyle)

Sıfırla → Excel önizleme → aktar → bakiye → ilk tahsilat → 1 Şubat özeti ve PDF uçtan uca denendi. Önizleme şu satırları doğru yakaladı: bozuk tarih, yazıyla tutar, sistemde olmayan doktor, iki doktora uyan ad, devreden borçta iki kez geçen doktor, tekrar eden satır. Bakiye, toplu bakiye ve cari ekstre her doktorda eşitti. Excel'in sayı biçimli tarihleri ve "Dr./Dt." önekleri doğru okundu. Gerçek Excel dosyasıyla deneme yapılmadı; 1 Ocak'tan önce gerçek dosyanın bir kopyasıyla önizleme (aktarmadan) yapılması önerilir.
