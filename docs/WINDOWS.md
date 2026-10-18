# Windows'ta kurulum · v7

Hedef: 1 Ocak 2027, laboratuvarın Windows bilgisayarı. Sunucu tek Python sürecidir: Waitress iş parçacıkları, WhatsApp ve APScheduler aynı süreçte çalışır. [Waitress kullanım kılavuzu](https://docs.pylonsproject.org/projects/waitress/en/stable/usage.html).

## Yeni bilgisayar

1. Git ve Python **3.13 x64** kurun; Python Launcher (`py`) seçili olsun. Projeyi yerel bir klasöre klonlayın (örnek: `C:\Makro Ortodonti`). Çalışan SQLite dosyasını OneDrive/ağ sürücüsüne koymayın; yalnız yedekler eşitlenebilir.
2. Windows saat diliminin İstanbul (UTC+3) olduğunu doğrulayın; 02:00 görevleri bilgisayarın yerel saatini kullanır. PowerShell'i proje klasöründe açın:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\windows\install.ps1
   ```

   Betik venv ve bağımlılıkları kurar. `.env` yoksa şablondan oluşturur, iki bağımsız güçlü anahtar üretir; mevcut `.env` dosyasını değiştirmez. `.env` dosyasını veritabanı yedeğinden ayrı ve güvenli saklayın. ENCRYPTION_KEY kaybolursa kayıtlı SMTP şifresi çözülemez.
3. Bakım işlemleri sırasında arka plan görevlerini kapatın:

   ```powershell
   $env:SCHEDULER_ENABLED='false'
   $env:WHATSAPP_AUTO_CONNECT='false'
   .\.venv\Scripts\python.exe -m flask --app run:app db upgrade
   .\.venv\Scripts\python.exe -m flask --app run:app db-tools seed
   ```

   Üretilen yönetici şifresini kaydedin. Mevcut kurulumda seed yerine mevcut `.env` ve doğrulanmış yedeği taşıyın; aşağıdaki geri dönüş adımlarını izleyin. Başkasının gerçek verilerini kaynak koduna eklemeyin.
4. Yeni PowerShell açın ve başlatın:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\windows\start.ps1
   ```

   Tarayıcıda `http://127.0.0.1:5001` açın. Varsayılan yalnız bu bilgisayara açıktır. İkinci sunucu açmayın; yeniden yükleyici ve birden fazla worker kullanmayın. Türkçe karakterli bir örnek PDF indirin; yazı tipleri proje içindeki DejaVu dosyalarından gelir.
5. Kullanıcının oturumunda otomatik başlatma ve gece 02:00 yedeği:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\windows\register-tasks.ps1
   ```

   Görev Zamanlayıcı'da `MakroOrtodonti-Start` ve `MakroOrtodonti-Backup` oluşur. Görevleri sağ tık → Çalıştır ile doğrulayın. Bu görevler **kullanıcı oturumu açıkken** çalışır; bilgisayar kapalı/uykudaysa kaçan görev açılışta çalışır. Her gece yedek için bilgisayarı açık ve oturumu açık bırakın. Uygulama ve Windows görevi aynı saniyede yedek alırsa mikro saniyeli ayrı dosya adları kullanılır; var olan yedek atomik dosya ayırmayla korunur. Yedek bakım süreci WhatsApp ve scheduler başlatmaz. Sunucudaki günlük yedek de korunur; SQLite backup API çalışan veritabanından tutarlı kopya alır.
6. Ayarlar → Yedekleme'den ikinci klasörü belirleyin; bir yedeği başka bilgisayarda geri yükleyerek kontrol edin. WhatsApp QR bağlantısını laboratuvar telefonuyla kurun. Geçiş Excel'ini önce önizleyin; gerçek aktarım öncesi yedek alın.

## Güncelleme

**7.3 geçişi:** Yeni migration `20261018_05`, fiyat/kur anlık görüntülerini, fiş sayacını ve iptal geçmişini ekler. Önce yedek alın. İptal fişi bulunan veritabanı eski sürüme downgrade edilemez; geri dönüşte eski kod ile güncelleme öncesi yedeği ayrı bir kopyada kullanın. Ayrıntılar: [V7_3.md](V7_3.md).

Önce sunucuyu Ctrl+C ile kapatın, Görev Zamanlayıcı başlangıç görevini geçici devre dışı bırakın. Bakım kabuğunda:

```powershell
$env:SCHEDULER_ENABLED='false'
$env:WHATSAPP_AUTO_CONNECT='false'
.\.venv\Scripts\python.exe -m flask --app run:app db-tools backup
git pull
.\scripts\windows\install.ps1
.\.venv\Scripts\python.exe -m flask --app run:app db upgrade
```

Her komut başarılı olmadan sonrakine geçmeyin. Yeni PowerShell'de `start.ps1` çalıştırın; doktor bakiyelerini, PDF'i ve WhatsApp bağlantısını kontrol edin. Başlangıç görevini yeniden etkinleştirin. Gerçek veritabanındaki `db upgrade` işlemini sahibi yapar.

## Yedekten geri dönüş

1. Sunucuyu ve iki zamanlanmış görevi durdurun. `.env` anahtarlarını koruyun. Geri dönüşten önce mevcut veritabanını da yedekleyin.
2. Bakım kabuğunda `SCHEDULER_ENABLED=false` ve `WHATSAPP_AUTO_CONNECT=false` ayarlayın.
3. `python -m flask --app run:app db-tools restore 'C:\Yedekler\makroortodonti_YYYYMMDD_HHMMSS.db'` komutunu **venv Python'u ile** çalıştırın. Komut bütünlük kontrolü yapar; dosyayı elle çalışan veritabanı üzerine kopyalamayın.
4. Geri yüklenen sürüme uygun kodla `db upgrade` çalıştırın. Başarısız güncellemeyi geri alıyorsanız önceki sürümün kodunu ve o sürümün yedeğini birlikte kullanın. Yeni şemayı eski koda zorlamayın.
5. Yeniden başlatın, doktor bakiyelerini karşılaştırın ve görevleri etkinleştirin.

## Sorun giderme ve test durumu

- Port kullanımda / dosya kilitli: ikinci `start.ps1` başlatmayın. Görev Zamanlayıcı ve Görev Yöneticisi'ndeki eski sunucuyu kontrol edin. Kilit, süreç kapanınca serbest kalır; çalışan SQLite yan dosyalarını silmeyin.
- WhatsApp: güvenlik duvarı ve interneti kontrol edin. Neonize'nin Windows x64 yerel kütüphanesi yüklenemiyorsa hata kaydını inceleyin; oturum veritabanını silmeden yedekleyin. Gerçek telefonla eşleştirme **Windows'ta denenmedi**.
- PDF: `app/static/fonts/DejaVuSans.ttf` ve `DejaVuSans-Bold.ttf` klonda bulunmalı. Türkçe PDF üretimi macOS'ta testlidir; Windows'ta yazdırma/font yükleme **denenmedi**.
- PowerShell betiklerinin çalıştırılması, boşluk/Türkçe içeren Windows yolları, dosya kilitleri, Görev Zamanlayıcı oturum/uyku davranışı ve Windows Waitress sunucusu **Windows üzerinde denenmedi**. Betikler ve platform dalları otomatik testlerle ayrıca kontrol edilir; bu, hedef bilgisayar kabul testinin yerini tutmaz.
- Tarayıcıda sayfa açılmıyorsa başlangıç penceresindeki hatayı okuyun; iki güvenlik anahtarının en az 32 karakter olduğundan emin olun. Anahtarları gelişigüzel yenilemeyin.

Canlıya geçmeden önce sahibi bu adımları laboratuvarın Windows bilgisayarında tamamlamalıdır. İlk gerçek otomatik gönderim Şubat 2027 başında izlenmelidir.
