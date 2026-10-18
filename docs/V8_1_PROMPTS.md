# V8.1 için hazır komutlar

> **Durum (18 Ekim 2026):** 1 (hata avı), 2 (CSS birleştirmesi) ve 4 (geçiş provası) v8.1.0'da yapıldı; bkz. V8.md, V8_1_QA.md, GECIS.md. Kalanlar: 3 (Şubat'ta kullanım sayacına göre sadeleştirme), 5 (Windows kabulü), 6 (e-Fatura entegratörü).

Her biri ayrı bir oturuma yapıştırılabilir. Hepsinin ortak kuralları: önce `CLAUDE.md` ve `docs/V8.md` okunur; gerçek `data/` veritabanına dokunulmaz (demo DB, `SCHEDULER_ENABLED=false`); çalışırken test koşulmaz, sonda yalnız ilgili testler `pytest -n auto` ile; cevaplar Türkçe; commit yalnız istenince.

## 1. Bütün ekranları tıklayarak hata avı (en öncelikli)

```
Makro Ortodonti v8.0'da kullanıcı "sil'e basınca WhatsApp onayı çıkıyor" gibi hatalar buluyor; testler bunları yakalamamış. Demo veritabanında (hayali veriyle: 10 doktor, açılış borcu olan/olmayan, KDV'li/KDV'siz, 3 aylık iş emri, kısmi ödemeler, iptal edilmiş fiş) uygulamayı yönetici ve personel olarak baştan sona tıklayarak gez: her sayfadaki her düğme, form, onay penceresi, sekme, filtre, PDF ve dışa aktarım. Her ekran için beklenen davranışla gerçekleşeni karşılaştır; yanlış metin, yanlış onay türü, boş/çöken sayfa, yanlış tutar, kaybolan form verisi, çalışmayan bağlantı ara. Bulduklarını docs/V8_1_QA.md içinde ekran ekran listele, açık olanları düzelt, düzeltemediklerini nedeniyle yaz. Mobil genişlik denemesi yapma.
```

## 2. CSS birleştirmesi sonrası kontrol

```
v6.css sadeleştirmesi ayrı bir dalda yapıldı (git branch listesinde "v6-css" benzeri dal). Bu dalı main ile birleştirmeden önce v8.0'da eklenen kuralların (.debtor-*, .open-work-period, ayarlar yeni bölümleri, klasör seçici, fatura taslak sayfası) korunduğunu kontrol et; çakışmaları çöz. Demo DB'de açık/koyu temada genel bakış, tahsilat al (liste + doktor formu), ayarlar (bütün bölümler), faturalanacaklar ve taslak sayfasını 1440 px'te önce/sonra ekran görüntüsüyle karşılaştır. Görsel fark olmamalı.
```

## 3. Kullanım sayacına göre sadeleştirme (Şubat 2027'de)

```
Ayarlar > Kullanım sayacı'nda en az 6 haftalık gerçek kullanım verisi birikti. Raporu (son 90 gün) oku; hiç kullanılmayan veya çok az kullanılan ekran/işlemleri listele. Her biri için: ne işe yarıyor, kaldırılırsa ne kaybolur, başka yerden yapılabiliyor mu. Sahibine kısa bir "kaldır / kalsın / gizle" önerisi tablosu hazırla; onay gelmeden hiçbir şey silme. Onaylananları kaldır (rota, şablon, CSS, JS, testleri birlikte), CLAUDE.md'yi güncelle.
```

## 4. Excel'den canlı geçiş provası

```
1 Ocak 2027 geçişi için Ayarlar > Veritabanını sıfırla ve Doktorlar > Geçiş aktarımı (migration_import_service) uçtan uca prova edilecek. Sahibinin Excel'ine benzeyen hayali bir dosya hazırla (açılış borçları, aralık ayı iş emirleri, eksik/yanlış sütunlar, tekrar eden satırlar, Türkçe karakterli adlar). Demo DB'de: sıfırla → aktar → bakiyeleri kontrol et → ilk tahsilatı al (önce açılış borcu kapanmalı) → 1 Şubat ay kapanışı ve hesap özeti PDF'i. Bulunan sorunları düzelt; sahibine adım adım "1 Ocak sabahı yapılacaklar" kontrol listesini docs/GECIS.md olarak yaz.
```

## 5. Windows kabulü

```
docs/WINDOWS.md'deki kabul maddelerini hedef Windows bilgisayarda (sahibiyle birlikte) yürüt: Waitress başlangıcı, 02:00 yedek görevi, ikinci yedek klasörü (Gözat ile seçim), Dosyadan geri yükle, Neonize/WhatsApp bağlantısı ve test mesajı, PDF'lerde Türkçe karakterler (DejaVu), e-posta testi. Her maddenin sonucunu WINDOWS.md'ye işle; Windows'a özgü hataları düzelt.
```

## 6. e-Fatura entegratörü (entegratör seçildikten sonra)

```
Sahibi e-Fatura entegratörünü seçti: <ENTEGRATÖR ADI>. CLAUDE.md "e-Fatura decisions" kurallarına uy: sağlayıcıdan bağımsız çekirdek (einvoice_service) + tek ince adaptör; adaptör entegratörün test ortamında gerçek bir fatura kesmeden sürüme girmez. Mükellef sorgusuyla e-Fatura/e-Arşiv ayrımı, ETTN/durum saklama, Ayarlar > Fatura hazırlama'daki "Ay sonunda toplu" modunun taslak yerine gerçek gönderim yapması, hata ve yeniden deneme. Gizli anahtarlar .env'de, şifreli.
```
