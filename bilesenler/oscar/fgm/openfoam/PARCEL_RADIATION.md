# Gaz–damlacık iki yönlü radyasyon bağlantısı

OpenCFD OpenFOAM v2412 üzerinde `fgmLagrangian` kütüphanesine doğrudan
damlacık radyasyonu ve enerji korunum düzeltmesi eklendi. Bağlantı
`chtMultiRegionSimpleSprayFGMFoam`, `simpleSprayFGMFOAM` ve `sprayFGMFoam`
içinde kullanılabilir. Gaz/katı CHT radyasyonu önceki gibi korunur.
`chtMultiRegionReactingFGMFoam` içinde damlacık bulutu yoktur.

## Fiziksel model ve kaynakların ayrılması

Yerel `ThermoParcel` damlacığın enerji denkleminde şu gücü kullanır:

```text
Qp = epsilon * Aproj * (G - 4*sigma*Tp^4)
Aproj = pi*d^2/4
```

Pozitif Qp damlacığı ısıtır, negatif Qp damlacığı soğutur. Konveksiyon ve
buharlaşma native OpenFOAM modellerinden gelir. Damlacığın yayma gücü gaz
sıcaklığından değil kendi sıcaklığından hesaplanır.

Gaz radyasyonu `binaryAbsorptionEmission` ile iki modelin toplamıdır:

- `model1`: gaz için `constantAbsorptionEmission`;
- `model2`: `cloudAbsorptionEmission`, `cloudNames (sprayCloud)`.

Bulutun hücre içindeki parçacık sayısı, alanı, sıcaklığı ve hücrede kalış
süresinden `ap` ve `Ep` hesaplanır. P1 denklemi:

```text
div(gamma*grad(G)) - (ag + ap)*G = -4*eg*sigma*Tg^4 - 4*Ep
```

Dolayısıyla damlacıklar hem ışınımı soğurur hem de P1 alanına ışınım yayar.
Gazın radyatif enerji kaynağı yalnız gazın soğurma/yayma terimleridir.
Native `Sh` damlacığın konveksiyon ve faz değişimi aktarımını içerir;
damlacığın radyatif gücü ayrıca ikinci kez `Sh` içine eklenmez.

## Gaz ve damlacık zaman seviyelerinin korunumu

Bulut bir fiziksel adımda veya global SIMPLE iterasyonunda **bir kez** ilerler.
Damlacığın gördüğü G, bu ilerleme boyunca sabittir; sonraki PIMPLE/CHT
iterasyonları G'yi değiştirir. Bu farkı yok saymak iki tarafın aktardığı
enerjilerin farklı olmasına yol açar.

Kütüphane ilerlemede kullanılan gerçek, hücre ortalamalı radyatif gücü kaydeder:

```text
Qtrack = ap*Gtrack - 4*Ep
Sdifference = ap*Gcurrent - 4*Ep - Qtrack
```

`Sdifference`, gazın mutlak entalpi denklemine eklenir. Yakınsamış radyasyon
ve gaz iterasyonlarında:

```text
Sgas,radiation + Sdifference + Qtrack = -div(qradiation)
```

Böylece damlacığın zaten aldığı enerji, gazın kaybettiği enerji ve sınırdan
geçen ışınım aynı dengeye girer. Oluşum entalpisi ve buharlaşma kaynaklarının
önceki mutlak entalpi dönüşümü değişmez. Ek bir kimyasal Qdot kullanılmaz.

Yazılan tanılama alanları (W/m³):

| Alan | Anlam |
|---|---|
| `parcelRadiationSource` | Damlacığın ilerlemede aldığı net radyatif güç; pozitif damlacığa |
| `parcelRadiationCorrection` | Gaz entalpisine eklenen zaman seviyesi farkı |

`G` ile büyük/küçük harf duyarsız dosya sistemi çakışmasını önlemek için
radyasyonlu tek bölge sprey çözücülerinde normalize varyans çıktısı `Zseg`
olarak yazılır. CHT çözücülerinde de aynı ad kullanılır. Fiziksel Zvar değişmez.

## Gerekli ayarlar

Bulut sözlüğünde:

```text
solution
{
    active true;
    coupled true;
    cellValueSourceCorrection off;
    calcFrequency 1;
    sourceTerms
    {
        resetOnStartup true;
        schemes
        {
            // Mevcut rho/U/Yi girdilerine ek olarak:
            h semiImplicit 1;
            radiation explicit 1;
        }
    }
    interpolationSchemes
    {
        // Mevcut alanlara ek olarak:
        G cell;
    }
}
constantProperties
{
    // Mevcut sıvı girdilerine ek olarak:
    epsilon0 0.8;
    f0 1;
}
subModels
{
    // Mevcut modeller korunur:
    radiation on;
    heatTransferModel RanzMarshall;
}
```

`constant/<region>/radiationProperties` (tek bölgede `constant/radiationProperties`):

```text
radiation on;
radiationModel P1;
solverFreq 1;
absorptionEmissionModel binaryAbsorptionEmission;
binaryAbsorptionEmissionCoeffs
{
    model1
    {
        absorptionEmissionModel constantAbsorptionEmission;
        constantAbsorptionEmissionCoeffs
        {
            absorptivity [0 -1 0 0 0 0 0] 10;
            emissivity   [0 -1 0 0 0 0 0] 10;
            E            [1 -1 -3 0 0 0 0] 0;
        }
    }
    model2
    {
        absorptionEmissionModel cloudAbsorptionEmission;
        cloudAbsorptionEmissionCoeffs { cloudNames (sprayCloud); }
    }
}
scatterModel none;
sootModel none;
```

Buradaki 10 1/m **doğrulama katsayısıdır**, metanol veya başka bir yakıt için
kalibre edilmiş bir spektral özellik değildir. G başlangıç/sınır koşulları ve
G lineer çözücüsü de tanımlanmalıdır. Marshak duvarları için
`boundaryRadiationProperties` gerekir; hazır CHT case'inde mevcuttur.

Kütüphane P1, tek bulut, yukarıdaki model sırası, G için `cell`, hesaplama
sıklığı 1 ve h/radiation kaynak katsayıları 1 koşullarını denetler. Uyumsuz
girdiler tek yönlü veya eksik bir hesapla devam etmek yerine açıklamalı hatayla
durdurulur. G'nin başka interpolasyonuyla aynı hücre momentleri tam korunumu
sağlamaz. `heatTransferModel none` native kodda radyasyon hesabını da atladığı
için kabul edilmez. Saf radyasyon doğrulamasında aktif RanzMarshall modelinin
`a 0; b 0; BirdCorrection false;` ayarlarıyla Nu sıfırlanır.

## Doğrulama caseleri ve sonuçlar

`tutorials/parcelRadiationValidation` altında 2 hücreli, dış yüzeyleri
adyabatik ve radyasyona yansıtıcı kapalı kutular bulunur. Her hücrede 100 fiziksel
damlacığı temsil eden bir parcel, başlangıç çapı 100 µm, epsilon=0,8 vardır.
Buharlaşma, konveksiyon, parçalanma ve çarpışma kapalıdır. Metanolün native
Cp(T) ve rho(T) özellikleri kullanılır. Gaz sentetik sabit Cp FGM tablosudur.
Süre 0,1 s; kaba/fine zaman adımı 0,002/0,001 s'dir.

| Case | Başlangıç Tg/Tp | Son Tg/Tp [K] | Tablo termodinamiğiyle ODE maksimum T hatası |
|---|---|---|---:|
| heating | 350/300 K | 349,746884 / 300,826809 | 6,00e-5 K |
| cooling | 300/330 K | 300,117446 / 329,569947 | 1,53e-5 K |
| equilibrium | 325/325 K | 325 / 325 | 2,41e-9 K |
| transparent | 350/300 K, epsilon=0 | 350 / 300 | 1,50e-9 K |
| heatingFine | 350/300 K | 349,746892 / 300,826779 | 2,99e-5 K |

Bağımsız ODE, homojen kapalı hacimde
`G=4*sigma*(ag*Tg^4+ap*Tp^4)/(ag+ap)` bağıntısını ve iki fazın enerji
kapasitelerini kullanır. Damlacığın termal genleşmesiyle çap/ap değişimi de
dahil edilir. Gaz için hem analitik ideal gaz Cv'si hem de gerçek parçalı doğrusal
tablo rho(T) türeviyle karşılaştırma yapılır. İdeal gaz referansına en büyük
fark 0,000551 K'dir; bunun büyük kısmı sonlu tablo aralığından gelir.
Tabloyla tutarlı ODE hatası zaman adımı yarıya inince yaklaşık yarıya düşer.

Isınmada damlacıklar 1,73244e-4 J alır; soğumada 9,42285e-5 J verir.
Gaz enerjisi **V*(rho*ha-p)** ile, yani sabit hacim iç enerjisi olarak
hesaplanır. Ayrık damlacık radyasyon integraliyle toplam enerji hatası
4,73e-12 J'nin, bağıl hata 2,73e-8'in altındadır. Değişken Cp(T)'nin tam
entalpi integraliyle hesaplanan fiziksel toplam enerji hatası 1,03e-9 J;
fine ısınma case'inde 5,14e-10 J'dir. Bu kalan hata native parcel integratörünün
alt adım boyunca Cp'yi sabit tutmasından gelir. Kapalı kutu radyasyon güç
dengesi hatası 2,70e-15 W'nin altındadır.

Test damlacıkları t=0 alanında hazırdır. `tools/parcelRadiationSeed` yalnız
bu 2x1x1 ağın native v2412 geometrik parcel kaydını içerir; üretici T, Cp, rho,
çap, sayı, yaş ve geçmiş alanlarını yeniden başlatır. Anlık manualInjection'ın
yerel v2412 ilk adımında gözlenen çift ilerleme etkisi bu radyasyon testine
karıştırılmaz; solver'ın native enjeksiyon algoritması değiştirilmedi.

`tutorials/chtParcelRadiation/methanolSprayWall` gerçek FGM tablosuyla
buharlaşma, konveksiyon, gaz/katı CHT ve doğrudan parcel radyasyonunu birlikte
çalıştırır. Damlacık radyasyonu kapalı kontrol case'i de vardır. Açık case'te:

- Damlacıkların radyatif soğurması: **6,16714e-7 W**.
- Buharlaşma: **1e-10 kg/s**.
- Arayüz toplam ısı akısı bağıl hatası: **7,10e-9**.
- 100 global iterasyonda 100 bulut ilerletmesi.

İki işlemcili MPI karşılaştırmasında gaz T farkı 3,80e-9 K, damlacık T farkı
1,01e-11 K; yeniden başlatmada sırasıyla 1,98e-9 ve 3,00e-11 K altında.
G ve radyasyon kaynak alanları da kontrol edildi. `G cellPoint` ve radyasyon
kaynak katsayısı 0,5 içeren hatalı caseler beklendiği gibi reddedildi.

## Çalıştırma ve kapsam

Önce OpenFOAM ortamında `bash openfoam/Allwmake`. Yeni case klasörlerini
proje Python ortamıyla üretmek için:

```text
python openfoam/tools/make_parcel_radiation_cases.py
python openfoam/tools/make_cht_parcel_radiation.py
```

İkinci üretici mevcut hazırlanmış `chtRadiationValidation/methanolSprayWall`
case'ini temel alır. Her case içinde `bash Allrun` çalıştırıldıktan sonra:

```text
python openfoam/tests/check_parcel_radiation.py
python openfoam/tests/check_cht_parcel_radiation.py
python openfoam/tools/prepare_parcel_radiation_execution_tests.py
```

Oluşan `tests/parcelRadiation*` çalışma klasörlerinde Allrun sonrasında:

```text
python openfoam/tests/check_parcel_radiation_execution.py
python openfoam/tests/plot_parcel_radiation.py
```

![Doğrudan radyatif sıcaklık değişimleri](tests/parcel_radiation_profiles.png)

Bu sonuçlar **sayısal doğrulama** ve entegrasyon testidir; deneysel sprey
radyasyonu validasyonu değildir. Doğrulanan bağlantı gri P1, sabit gaz optik
katsayıları ve tek buluttur. Spektral modeller, fvDOM, saçılmalı damlacık
bulutları ve çoklu bulutlar doğrulanmadı. Damlacık sıcaklığı zamansal olarak
açık ilerler; zaman adımı yakınsaması önemlidir. Native kaynama/sıcaklık
sınırlayıcıları korunur; sıcaklığın sınıra kesildiği adımlarda yukarıdaki
ayrık enerji ispatı tek başına tam termodinamik doğrulama sayılmaz. Kapalı kutu
testleri bu sınırlara ulaşmaz. CHT testi kısa entegrasyon/kaynak doğrulamasıdır.

Radyasyon kapalı regresyonunda mevcut mutlak entalpi kaynak testi, CHT P1
benchmarkı (parcel radyasyonu kapalı) ve Aachen geçici buharlaşma testi geçti.
Aachen testinde gaz/buharlaşma kütle dengesi farkı 5,65e-17 kg, maksimum
FGM entalpi inversiyon kalıntısı 4,75e-8 J/kg olarak ölçüldü.
