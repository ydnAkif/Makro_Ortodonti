# V8.2 için hazır komutlar

V8.1 tamamlandı (CSS birleştirmesi, hata avı, geçiş provası; bkz. [V8.md](V8.md), [V8_1_QA.md](V8_1_QA.md), [GECIS.md](GECIS.md)). Aşağıdakiler sırasıyla yapılacak. Her biri ayrı bir oturuma yapıştırılabilir.

**Ortak kurallar:**
- Önce `CLAUDE.md` ve `docs/V8.md` okunur.
- Gerçek `data/` veritabanına dokunulmaz; demo DB kullanılır, `SCHEDULER_ENABLED=false`.
- Çalışırken test koşulmaz; sonda yalnız ilgili testler `pytest -n auto` ile. Arayüz değiştiyse sonda e2e de koşulur (CI onu da çalıştırıyor).
- Yeni test yalnız para, KDV, fiş kuralları ya da veri kaybı riski için yazılır.
- Cevaplar Türkçe; commit yalnız istenince.

## 1. Gerçek Excel ile önizleme (Aralık'ta, 1 Ocak'tan önce)

```
Sahibinin gerçek go-live Excel'inin bir KOPYASI verildi: <DOSYA YOLU>. Uygulamanın gerçek veritabanının bir yedek kopyası üzerinde (data/ dosyasına değil; db-tools backup ile alınmış yedeğin kopyasını DATABASE_URL ile kullan, SCHEDULER_ENABLED=false) Doktorlar > Geçiş aktarımı ÖNİZLEMESİNİ çalıştır; aktarma. Sütun başlıklarının tanındığını, hatalı satırları, eşleşmeyen veya iki doktora uyan adları, çifte borç uyarısını, KDV'li doktor sayısını ve toplamları raporla. Excel'de düzeltilmesi gerekenleri sahibine madde madde yaz; kodda tanınmayan bir başlık ya da biçim varsa migration_import_service'e ekle (HEADER_ALIASES / parse_*), hayali veriyle dene. Gerçek doktor adlarını hiçbir dosyaya, teste ya da commit'e yazma. Sonucu docs/GECIS.md'nin sonuna "Gerçek dosya önizlemesi" olarak, kişisel veri içermeden ekle.
```

## 2. Windows kabulü (sahibiyle, lab bilgisayarında)

```
docs/WINDOWS.md'deki kabul maddelerini hedef Windows bilgisayarda sahibiyle yürüt:
- Waitress ile başlangıç ve oturum açılınca otomatik başlama (scripts/windows/)
- 02:00 bağımsız yedek görevi ve uygulama kapalıyken telafi
- İkinci yedek klasörü (Ayarlar > Yedekleme > Gözat; Windows'ta sürücü harfleri listelenmeli)
- Ayarlar > Dosyadan geri yükle ve listeden geri yükleme (önce güvenlik yedeği alınmalı)
- Neonize/WhatsApp QR bağlantısı ve kendi numarasına test mesajı
- Hesap özeti, fiş ve ekstre PDF'lerinde Türkçe karakterler (DejaVu)
- E-posta testi (Ayarlar > E-posta > Test e-postası gönder)
- Kullanım sayacının çalıştığı (Ayarlar > Sistem > Kullanım sayacı)
Her maddenin sonucunu WINDOWS.md'ye işle; Windows'a özgü hataları (yol, kilit, yazı tipi, servis) düzelt. macOS'ta yapılamayan doğrulamaları "denendi / denenmedi" diye açıkça yaz.
```

## 3. Personel rolüyle tur ve gerçek gönderimler

```
V8.1 hata avı yalnız yönetici rolüyle ve gerçek WhatsApp/SMTP olmadan yapıldı (docs/V8_1_QA.md). Demo veritabanında personel (staff) kullanıcısıyla bütün ekranları gez: görmemesi gereken düğmeler (silme, fiş iptali, ayarlar, sıfırlama, fatura taslağı) gizli mi, rotalar 403 veriyor mu; görmesi gerekenler çalışıyor mu. Ardından sahibinin onayıyla, kendi test numarasına ve test e-posta adresine: hesap özeti WhatsApp gönderimi, fiş gönderimi, ekstre gönderimi, toplu gönderim kuyruğu, ödeme hatırlatıcısı ve e-posta. Bulguları docs/V8_1_QA.md'ye "V8.2 eki" olarak ekle, hataları düzelt.
```

## 4. e-Fatura entegratörü (entegratör seçildikten sonra)

```
Sahibi e-Fatura entegratörünü seçti: <ENTEGRATÖR ADI>. CLAUDE.md "e-Fatura decisions" kurallarına uy:
- Sağlayıcıdan bağımsız çekirdek (einvoice_service) + tek ince adaptör; adaptör entegratörün test ortamında gerçek bir fatura kesmeden sürüme girmez.
- Mükellef sorgusuyla e-Fatura / e-Arşiv ayrımı; VKN uzunluğundan tahmin yok.
- Hem aylık (Makbuz) hem tahsilata göre (Receipt, ödenen tutar KDV dahil) taslaklar gönderilebilmeli; Ayarlar > Fatura hazırlama'daki "Ay sonunda toplu" ve "Tahsilat alınınca" modları taslak yerine gerçek gönderim yapabilmeli (ayrı bir açık/kapalı onayıyla).
- ETTN, numara ve durum saklama; hata ve yeniden deneme; iptal edilen fişin faturası için iptal/iade akışı entegratörün kurallarına göre.
- Gizli anahtarlar .env'de; dinamik IP ile çalışmalı (statik IP beyaz listesi olmayan sağlayıcı).
Önce sahibine ve muhasebecisine sorulacak açık noktaları listele, onay gelmeden canlıya bağlama.
```

## 5. Kullanım sayacına göre sadeleştirme (Şubat 2027)

```
Ayarlar > Kullanım sayacı'nda en az 6 haftalık gerçek kullanım verisi birikti. Raporu (son 90 gün) oku; hiç kullanılmayan ya da çok az kullanılan ekran ve işlemleri listele. Her biri için: ne işe yarıyor, kaldırılırsa ne kaybolur, başka yerden yapılabiliyor mu. Sahibine kısa bir "kaldır / kalsın / gizle" önerisi tablosu hazırla; onay gelmeden hiçbir şey silme. Onaylananları kaldır: rota, şablon, CSS (v6.css'te bileşenin tek bölümünden), JS ve testler birlikte. CLAUDE.md'yi güncelle; e2e dahil bütün testler geçmeli.
```

## 6. Küçük bakım (fırsat oldukça)

```
Şunları sırayla, her birini ayrı küçük değişiklik olarak yap:
- Nakit akışı sayfasındaki aylık hedef formu artık Ayarlar > Hatırlatma ve uyarılar'da da var; tek yerde kalsın (Ayarlar), nakit akışında "Ayarlar'dan değiştir" bağlantısı olsun; kullanılmayan rota ve testini kaldır.
- Python 3.12+ sqlite3 varsayılan tarih adaptörü uyarılarını (DeprecationWarning) gider.
- Kullanılmayan CSS sınıflarını tara (dinamik sınıflar: heat-l{n}, is-{durum}, wa-status-{durum} hariç) ve sil.
Her adımda ilgili testler ve sonda e2e.
```
