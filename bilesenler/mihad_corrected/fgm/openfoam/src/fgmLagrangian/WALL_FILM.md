# Sprey duvar filmi (`fgmWallFilm`)

Duvara çarpan damlalar duvarda film bırakır. Film gaz kesmesi ve yerçekimiyle akar, buharlaşır ve buhar FGM karışımına girer.
Kod: `fgmWallFilm.{H,C}` (film), `FgmWallFilmModel.{H,C}` (damla çarpması), `fgmSprayCloud::evolveFilm` (gaza aktarım).
Film kapalıyken (`surfaceFilmModel none`) sonuç eski sürümle bayt bayt aynıdır.

## Kullanım

```foam
subModels
{
    surfaceFilmModel fgmWallFilm;
    fgmWallFilmCoeffs
    {
        patches                     // yalnız duvar yamaları
        {
            liner  { wallTemperature adiabatic; }   // adiabatic | patch | sıcaklık [K]
        }
        splash              yes;
        filmDamping         yes;    // no: film kalınlığı sıçramayı etkilemez (Mundo, K = 57.7)
        maxSplashFraction   0.75;
        parcelsPerSplash    4;
        evaporation         yes;
        wavySurface         yes;    // dalgalı yüzeyin gaz kesmesini artırması
        timeScale           1;      // film zamanı / gaz zamanı, yalnız kararlı taşıyıcıda > 1
        minThickness        1e-6;   // [m] daha ince birikinti yüzün bir kısmını ıslatır
        criticalTemperatureFactor 1.1;  // duvar > 1.1 Tdoyma: damla seker ya da sıçrar
    }
}
```

Zamana bağlı parçacık izleme gerekir (kararlı çözücüde `allowSteadyCarrierTransient true`, FoamStudio kendisi yazar).
Seçilmeyen duvarlarda `patchInteractionModel` geçerlidir. Alanlar: `wallFilmMass`, `wallFilmThickness`, `wallFilmVelocity`,
`wallFilmTemperature`, `wallFilmEvaporation` (duvar değerleri; yeniden başlatma bunlardan okunur).

## Denklemler

- **Çarpma:** E² = We / (min(h/d, 1) + Re^-0.5). E > 57.7 ise pay 1.8e-4 (E² - 57.7²), en çok `maxSplashFraction`, sıçrar;
  kalanı filme girer. Boyut ve hız O'Rourke-Amsden dağılımlarına, yön Naber-Reitz duvar jetine göredir. Hız katsayıları özgün
  makaleden doğrulanamadı.
- **Kütle ve momentum:** yüz başına tek katman, ağ kenarlarından üst akım taşınımı, parabolik hız dağılımı. Paralel ve periyodik
  sınırlardan geçer. Açıklıkta film alanı terk eder, film seçilmemiş duvarda durur.
- **Gaz kesmesi:** pürüzlü duvar yasası, ks = 2 (0.735 + 0.00926 τ) h (τ Pa; KIT, Friedrich).
- **Isı ve buhar:** düz duvar yasası (Jayatilleke), Spalding buharlaşması, Ackermann düzeltmesi, parabolik sıcaklık dağılımı,
  yüzey sıcaklığı doyma sıcaklığıyla sınırlı.

## Doğrulama

Bütün koşular bulutta, Linux v2106 derlemesiyle yapıldı.

**Tutarlılık.** Kapalı kutuda heptan spreyi: kütle açığı enjekte edilenin 1e-12'sinden küçük. Yalnız film varken enerji açığı 5e-5 J
(4.4 J içinde); sıçrama varken 4 mJ, adım yarılanınca 2.4 mJ (damla izleyicinin zaman adımı hatası). Dik duvardan süzülen film
4 işlemcide seriyle aynı (fark 5e-10 m/s'nin altında). Ortadan devam ettirme çalışıyor.
900 K gazda kaynayan film (duvar 385 K) enerji açığı 2e-4 J; 600 K duvarda damlalar sekiyor ya da sıçrayıp tamamen buharlaşıyor.

**Boruda su filmi** (G. R. Schneiter, Purdue JPC-419, NASA 1966, Tablo I). Boru 38.1 mm, aşağı akış, hava 14.6 m/s.

| 4Γ/μ | ölçülen kalınlık, üç uzaklık (µm) | hesap (µm) |
|---|---|---|
| 35 | 66, 97, 104 | 81, 83, 83 |
| 186 | -, 150, 155 | 156, 159, 158 |
| 1300 | 429, 345, 323 | 323, 328, 304 |

Buharlaşma, aynı raporun Sh = 0.0205 Re^0.8 Sc^0.33 [1 + 0.588 (x/D)^-0.75] bağıntısıyla karşılaştırıldı (Re 22900, Sc 0.61,
heptan filmi, buhar yayınımı suya benzetildi): x/D > 1 için ortalama %10 fazla, giriş yakınında %24 az. Buharlaşmada düz duvar
yasası bu ölçüme göre seçildi: pürüzlü yasa hızı 2.4 kat veriyordu.

**Yatay kanalda su filmi** (Leng ve ark. 2018, Exp. Therm. Fluid Sci. 94:134; değerler şekilden okundu).

| hava (m/s) | film Re 26: ölçüm / hesap (µm) | film Re 128: ölçüm / hesap (µm) |
|---|---|---|
| 17.8 | 63 / 211 | 167 / 414 |
| 30.5 | 34 / 125 | 95 / 258 |
| 52.2 | 20 / 77 | 45 / 159 |

Hız ve debiyle değişim doğru yönde, kalınlık 2.5-4 kat fazla. Bu ölçümden çıkan yüzey sürtünme katsayısı (0.133 Re^-0.106,
yaklaşık 0.08-0.09) Schneiter'in borusuna uygulanırsa Re 35 filmi yaklaşık 30 µm olurdu; orada ölçülen 66-104 µm'dir. İki ölçüm
birbiriyle uyuşmadığından model Leng'e göre ayarlanmadı.

**Duvara çarpan tolüen spreyi** (H. Luo, Hiroşima Üniversitesi tezi 2018). Delik 0.135 mm, 3 mg, 45°, 22 mm, N2 300 K.
Damla boyutu ölçülen SMD'den verildi (34.5 µm; 1 MPa için ölçüm yok, 0.5 MPa değerleri 22.3 ve 17.8 µm kullanıldı), parçalanma
kapalı, koni yarı açısı 7.5° varsayımdır. `filmDamping no`, 7. ms'de duvarda kalan yakıt:

| püskürtme / gaz basıncı (MPa) | ölçüm (mg) | en çok %75 sıçrama | en çok %95 sıçrama |
|---|---|---|---|
| 10 / 0.1 | 0.28 | 0.77 | 0.16 |
| 10 / 1.0 | 0.26 | 1.64 | 1.21 |
| 30 / 1.0 | 0.43 | 1.44 | 0.90 |

Duvarda kalan yakıt fazla, ıslak alan küçük çıkıyor (en çok 150 mm², ölçüm 350-580 mm²). `filmDamping yes` ile 1 MPa'da yaklaşık
2.6 mg kalır. Yüksek basınçlı spreyde film miktarını mutlak değer olarak kullanmayın; `filmDamping no` ve daha büyük
`maxSplashFraction` ölçüme yaklaştırır.

## Sınırlar

Tek bileşenli sıvı. Film keskin kenardan ya da dalga tepesinden kopup damlaya dönmez. Temas açısı, ışınım soğurma ve damla
çarpma basıncı yok. Metalle eşlenmiş (CHT) duvarda film soğuması metale aktarılmaz. Alevli bir vakada ve gerçek Windows'ta
henüz koşulmadı.
