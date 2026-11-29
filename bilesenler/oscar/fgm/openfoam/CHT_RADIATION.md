# CHT–FGM radyasyon desteği ve doğrulaması

OpenCFD OpenFOAM v2412 üzerinde iki çözücü derlendi ve çalıştırıldı:
`chtMultiRegionSimpleSprayFGMFoam`, `chtMultiRegionReactingFGMFoam`.
Her gaz ve katı bölgesi kendi `constant/<region>/radiationProperties`
sözlüğünden `radiationModel::New(T)` ile model seçer. Dosya yoksa veya
`radiationModel none` ise önceki iletim modeli korunur.

## Enerji ve arayüz

Gazın **mutlak entalpi** denklemine `radiation->Sh(thermo,ha)`, katının
entalpi denklemine `solidRadiation.Sh(thermo,h)` eklenir. Sıcaklık güncellemesinden
sonra radyasyon düzeltilir. Kaynağın yakınsamış değeri `Ru - Rp*T^4` olur.
OpenFOAM'un örtük `Sh` açılımında entalpi referansından gelen terimler birbirini
götürür; oluşum entalpisi için ayrıca düzeltme veya kimyasal `Qdot` eklenmez.
Tablo Cp'si örtük doğrusallaştırmada kullanılır. Radyasyonla değişen ha, normal
FGM inversiyonu üzerinden eta ve termofiziksel özellikleri günceller. Tablo
entalpi aralığı tüm radyasyonlu durumları kapsamalıdır.

`compressible::fgmCoupledTemperature` artık `qr` ve `qrNbr` alanlarını okur
(varsayılanları `none`). P1'de `qr` pozitifse radyasyon ilgili bölgeden dışarı
çıkmaktadır. Ortak yüzey sıcaklığı:

```text
Tw = (Kg*Tcell,g + Ks*Tcell,s + qr,g + qr,s)/(Kg + Ks)
K = kappaEffective*deltaCoeffs
```

FGM tarafında önceki sekant h(T) iletkenliği ve `fgmCoupledEnthalpy`
korunur. Dolayısıyla kontrol edilen akı `alphaEff*grad(ha)` akısıdır.
Gaz P1 / opak katı için arayüz T sözlüklerine şu girdiler eklenir:

```text
// Gaz
qr qr;
qrNbr none;
// Katı
qr none;
qrNbr qr;
```

İki bölge de hacimsel radyasyon çözüyorsa iki tarafta da `qr qr; qrNbr qr;`
kullanılır. Mevcut sınır modeli, iki tarafta ayrı ışınım alanları bulunan ortak
**opak** yüzey içindir; arayüzden doğrudan optik geçiş modellenmez.
Radyasyon alanları aynı MPI dünyasında eşlenir. Monolitik enerji matrisi desteklenmez.

Windows'ta büyük/küçük harf duyarsız dosya sisteminde `g` ve `G` çakıştığı
için bu iki CHT çözücüsünün normalize varyans çıktısı **`Zseg`** olarak yazılır.
Radyasyon `G` adını korur; fiziksel `Zvar` ve tablo eksenleri değişmez.

## Hazır caseler

- `tutorials/chtRadiation`: 8 gaz + 8 katı hücre; durağan ve zamana bağlı
  FGM/reference çiftleri.
- `tutorials/chtRadiationFine`: aynı problemler, 16 + 16 hücre.
- `tutorials/chtRadiationValidation/methanolSprayWall`: gerçek metanol tablosu,
  aktif buharlaşma, gaz P1 ve opak duvar.
- `tutorials/chtRadiationValidation/reactingGasWall`: gerçek reaksiyon tablosu,
  fiziksel C kaynağı, gaz P1 ve opak duvar; 20 bağlantı düzeltmesi.
- `tutorials/chtRadiationSolid/steady_fgm`: hem gazda hem katıda P1;
  bağımsız iki bölgeli sınır değer problemiyle karşılaştırılır.

Benchmark geometrisi iki adet 10 mm tabakadır; dış sıcaklıklar 400/300 K,
gaz/katı iletkenliği 0,1/1 W/(m K), gri soğurma ve yayma katsayısı 100 1/m,
yüzey emissivitesi 1, saçılma yoktur. Gaz optik kalınlığı 1'dir.
Zamana bağlı karşılaştırma t=0,02 s, dt=0,001 s kullanır. İnce ağ çalışması
uzaysal karşılaştırmadır; ayrıca bir zaman adımı yakınsama çalışması değildir.
P1 için `G`, Marshak sınırları, `boundaryRadiationProperties` ve G lineer
çözücü ayarları case üreticisinde hazırdır.

## Ölçülen sonuçlar

| Kontrol | 8+8 hücre | 16+16 hücre |
|---|---:|---:|
| Durağan FGM–standart en büyük T farkı | 1,40e-6 K | 2,02e-6 K |
| Geçici FGM–standart en büyük T farkı | 3,00e-4 K | 1,90e-4 K |
| Durağan bağımsız P1–iletim çözümüne T farkı | 0,1484 K | 0,04254 K |

Bağımsız çözüm, gazda `k*T'' + a*(G-4*sigma*T^4)=0` ve
`gamma*G''=a*(G-4*sigma*T^4)` denklemlerini Marshak sınırları ve katı iletim
direnciyle çözer. `gamma=1/(3*a)`. Arayüz sıcaklığı 314,455598 K'dir.
Sabitlerin yuvarlanma farkının korunumu bozuyor gibi görünmemesi için testte
OpenFOAM v2412 `etc/controlDict` SI sabitleri kullanılır.

Kaba ağ durağan FGM arayüzünde iletim 1026,458 W/m², ışınım 416,999 W/m²,
katıya geçen toplam akı 1443,456 W/m²'dir. Akı dengesi hatası 3,73e-5 W/m²;
P1 hacim kaynağı ile dış yüzey akıları arasındaki hata 5,1e-8 W/m²'nin altındadır
(kaba/ince eşlenik benchmarklar).

Metanol case'inde arayüz radyasyonu 874,849 W/m², katı toplam akısı
1208,155 W/m²; bağıl akı hatası 1,5e-8. Buharlaşma 1e-10 kg/s ve 100 global
iterasyonda 100 bulut ilerletmesi doğrulandı. Reaksiyonlu case'te ışınım
30640,936 W/m², toplam akı 38693,660 W/m²; bağıl hata 1,7e-12 ve ortalama
fiziksel C artışı 0,00286529'dur. Gerçek tablo kontrolleri ayrıca T(ha), tür
toplamı ve entalpi/C inversiyon kalıntılarını denetler.

İki hacmin de radyasyon çözdüğü ek case, bağımsız çözümle 0,149 K maksimum
sıcaklık farkı ve 2,89e-5 W/m² arayüz toplam akı hatası verdi.
Standart CHT çözücüsünün katı denkleminde aynı hacimsel kaynak bulunmadığından
bu ek case standart çözücüye karşı kıyas olarak sunulmaz.

İki işlemcili MPI ve yeniden başlatma kontrolleri geçti; gaz T farkları
sırasıyla durağan 2,29e-6 K, geçici 1,93e-8 K ve restart 3,17e-8 K seviyesinde.
G ve Zseg alanları da karşılaştırıldı. Radyasyon kapalı regresyonları önceki
iletim benchmarklarının toleransları içinde kaldı.

## Yeniden üretim

Proje kökünde Python ortamıyla, henüz oluşturulmamış hedef klasörler için:

```text
python openfoam/tools/make_cht_radiation.py
python openfoam/tools/make_cht_radiation.py --output openfoam/tutorials/chtRadiationFine --cells 16
python openfoam/tools/make_cht_radiation_validation.py
python openfoam/tools/make_cht_solid_radiation.py
```

Gerçek tablo üreticisi önceden hazırlanmış `chtValidation` caselerini kullanır.
OpenFOAM ortamını yükleyip `openfoam/Allwmake` çalıştırın; sonra ilgili case
dizininde `bash Allrun` kullanın. Seri caseler bittikten sonra:

```text
python openfoam/tests/check_cht_radiation.py
python openfoam/tests/check_cht_radiation.py --base openfoam/tutorials/chtRadiationFine --output openfoam/tests/cht_radiation_fine_results.json
python openfoam/tests/check_cht_validation.py --base openfoam/tutorials/chtRadiationValidation --output openfoam/tests/cht_radiation_validation_results.json --radiation
python openfoam/tests/check_cht_solid_radiation.py
python openfoam/tools/prepare_cht_radiation_execution_tests.py
```

Oluşan `tests/chtRadiationParallel_*`, `chtRadiationRestart`,
`chtRadiationContinuous` dizinlerinde Allrun sonrasında
`python openfoam/tests/check_cht_radiation_parallel_restart.py` çalıştırılır.
Grafik: `python openfoam/tests/plot_cht_radiation.py`.

![Radyasyon sıcaklık karşılaştırmaları](tests/cht_radiation_profiles.png)

Bu sonuçlar **sayısal doğrulama ve entegrasyon testleridir**; deneysel alev veya
sprey radyasyon validasyonu değildir. Test edilen model sabit katsayılı gri P1'dir.
Model fabrikası diğer OpenFOAM modellerini seçebilir, ancak fvDOM/viewFactor,
spektral modeller ve tür bağımlı soğurma bu çalışmada doğrulanmadı. Tabloya
soğurma katsayısı eklenmedi; P1 katsayıları radyasyon sözlüğünden gelir.
Bu rapordaki önceki caselerde damlacık radyasyonu kapalıdır. Doğrudan, iki yönlü
damlacık radyasyonu artık ayrıca desteklenir: [PARCEL_RADIATION.md](PARCEL_RADIATION.md).
Gazda yalnız `radiationModel P1` seçmek yetmez; bulut radyasyonu ve gaz/bulut
soğurma modelleri birlikte etkinleştirilmelidir.
