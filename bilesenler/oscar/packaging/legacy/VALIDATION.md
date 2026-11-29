# Kurulum doğrulaması — 22 Ekim 2026

## 1.0.1 arayüz güncellemesi

- Mekanizma dosyası seçimi tam dosya yolu olarak kaydediliyor.
- Otomatik minimum başlangıçta 300 K; 400/350 K girişlerinde 350 K gösteriyor.
- Manuel 280 K değeri giriş değiştiğinde korunuyor; otomatiğe dönüşte yeniden hesaplanıyor.
- Geçici boş giriş alanı ve eski JSON ayarlarıyla yükleme kontrol edildi.
- 23 kaynak testi ve paketlenmiş uygulamanın hesaplama/grafik testi başarılı.
- Yeni dağıtım: `release/FGMStudio-1.0.1-Setup-x64.exe`.

## İlk sürüm doğrulaması

- Windows x64 paketi: `release/FGMStudio-1.0.0-Setup-x64.exe`, yaklaşık 60,4 MiB.
- SHA-256: `release/SHA256SUMS.txt`.
- Kaynak testleri: 23/23 başarılı.
- Dağıtım ve kurulu kopya: PATH yalnızca Windows dizinlerine indirildi;
  PYTHONHOME/PYTHONPATH temizlendi. Paket içi testler başarılı.
- Test kapsamı: Tk açılışı, GRI30 mekanizması ve Cantera DLL'leri,
  iki ayrı süreçte counterflow saf akım uç durumları, beta-PDF üretimi,
  Matplotlib PNG kaydı.
- Gerçek kurulum çıkış kodu: 0. Kurulum günlüğü:
  `Administrative install mode: No`, `Installation process succeeded`.
- Masaüstü kısayolu hedefi kullanıcı hesabındaki FGMStudio.exe olarak doğrulandı;
  GUI penceresi `Laminer Alev / FGM` başlığıyla açıldı ve normal kapatıldı.
- GUI EXE manifesti `requestedExecutionLevel=asInvoker`.
- Test sırasında oluşturulan hesaplama dizinleri otomatik temizlendi.

Kontroller bu Windows makinesinde yapıldı; ayrı temiz bir Windows sanal makinesinde
test yapılmadı. Kurulum EXE'si kod imzalı değildir.

## 1.1.0 — OpenFOAM case hazırlama (24 Ekim 2026)

- Yeni sekme için GUI oluşturma ve solver seçimlerine göre kontrol durumları test edildi.
- `test_openfoam_case`: altı test geçti. Beş solver profili, CHT bölge yolları,
  radyasyon/spray sözlükleri, tablo/basınç/yakıt hataları, önizleme, çakışma,
  yedekleme, ilgisiz dosyaların korunması ve yazma hatasında geri alma kapsanır.
- Gerçek metanol PDF tablosundan üretilen constant dosyalarıyla OpenFOAM v2412
  `simpleSprayFGMFOAM`, radyasyonsuz ve iki yönlü damlacık radyasyonlu iki case'de
  üçer iterasyon çalıştırıldı. Radyasyon testinde G denklem artıkları 1e-8'in
  altında kaldı. Bunlar başlangıç entegrasyon testleridir; yakınsamış akış
  validasyonu veya beş solverın tamamında yeni fiziksel benchmark değildir.
- Paket içi self-test'e case dışa aktarımı, yeni Tk paneli ve spray şablonunun
  bulunması eklendi. Kanıtlar: `build-1.1.0.log`, `case-export-tests.log`,
  `case-export-validation.json`.
- 1.1.0 kurulum dosyası oluşturuldu; bu sürüm için kullanıcı hesabına yeniden
  kurulum testi yapılmadı. Önceki sürümün kurulum testi yukarıda ayrı raporlanır.
