# Süreli ateşleme entegrasyon kontrolleri

OpenCFD v2412 + proje `env.sh` yüklüyken, `openfoam` dizininden:

```bash
python3 tests/ignition/run.py \
    --source tutorials/methanolSpray \
    --output ../output/ignition-tests
```

Kaynak metanol case'inin `constant/fgmTable` dosyası önceden hazırlanmalıdır.
Test yalnız yeni çıktı klasörü kabul eder. Testler gerçek solver'ı çalıştırır;
başarı ölçütü yalnız normal çıkış değil, yazılan skaler alanların kontrolüdür.

- Box/sphere/cylinder/cellZone için beklenen hücre sayısı, aktif hedef alanları,
  FGM residual'ları, başlangıç ve bitiş maskeleri, serbest kalan C'nin değişmesi.
- Eksik sözlük ve `enabled false` için aynı çözüm; eski steady-spray regresyonu.
- Sıcaklık ters sorgusu ve `cNorm=0.5` fiziksel C dönüşümü.
- Aktif pencere içinden ve sonrasından restart.
- İki MPI rank'ı; tüm ateşleme hücreleri tek rank'ta, diğerinin seçimi boş.
- Geçersiz bölge, boş seçim, varyans, progress, süre, sıcaklık, zone ve erken
  durdurmaya yol açacak SIMPLE residualControl için beklenen hata.

Her koşunun logları ve alanları çıktı klasöründe, toplu sonuç `verification.json`
içinde tutulur. Bu kısa testler deneysel alev doğrulaması değildir.

Yalnız başarısız case'i düzelterek yeniden çalıştırdıktan sonra, tamamlanan
matrisi simülasyonları tekrar çözmeden denetlemek için:

```bash
python3 tests/ignition/audit.py ../output/ignition-tests
```

Steady regresyon `deltaT=1`, iki SIMPLE iterasyonu kullanır; hibrit fiziksel
zaman adımı bu kontrolün steady spray kaynaklarına uygulanmaz.

## Doğrulanan sonuçlar — 28 Ekim 2026

WSL / OpenCFD v2412 altında `bash Allwmake` başarıyla tamamlandı; ortak
FGMEqns.H kullanan CHT çözücüleri de derlendi. İki test matrisinde 19'ar
kontrol geçti: düşük debide parsel oluşmayan sınır durum ve tutorial'ın
güncel debisiyle gerçek parsellerin bulunduğu koşular. Güncel koşulda her
geometri için son adımda 6 parsel ve sıfırdan farklı buharlaşma vardı.

- Box/cylinder/cellZone: 16 hücre; sphere: 32 hücre.
- Aktif zamanlar: `2e-5`, `3e-5` s; `4e-5` s'de kısıt kalktı.
- `Zmean=0.1`, `cNorm=1`: `C=0.245021919792`, `T=1990.92228924 K`.
- `cNorm=0.5`: `C=0.122510959896`, `T=1189.91138546 K`.
- Aktif bölgenin C ve entalpi tablo artıkları sıfır; süre sonrası C serbestçe değişti.
- İki MPI rank'ında, bir rank'ın ateşleme seçimi boşken alan kontrolleri geçti.

Yerel rapor: `output/ignition-tests-with-spray/verification.json` (proje köküne
göre). İlk steady regresyon denemesinde test hazırlayıcısının hibrit deltaT'si
basınç toleransı hatasına yol açtı; hazırlayıcı düzeltildi, yalnız bu koşu
yeniden çalıştırıldı ve `audit.py` ile tüm yazılmış sonuçlar tekrar denetlendi.
Windows çalıştırılabilir dosyaları bu doğrulamada yeniden üretilmedi.
