# Madabhushi parçalanma modeli (`madabhushiBreakup`)

Çapraz hava akımına püskürtülen dolu sıvı jetinin parçalanması. Denklemler Lambert, Esch, Braun ve Elasrag'ın
[ILASS-Europe 2019 bildirisinden](https://ilass19.sciencesconf.org/247265/Paper_Lambert_ILASS2019_v10.pdf) alındı
(Fluent'teki modelin geliştiricileri). Kod sıfırdan yazıldı. Model ayrı bir kütüphanededir
(`libmadabhushiBreakup`); çözücülerin yeniden derlenmesi gerekmez.

## Ayar

MiHAD penceresinde **Discrete Phase Model > Physical Models > Breakup > Madabhushi** bütün dosyaları yazar. Elle kurulum:

`system/controlDict` içindeki tek `libs` listesine `"libmadabhushiBreakup.dll"` (Linux: `.so`) ekleyin.
`constant/sprayCloudProperties`:

```
subModels
{
    particleForces  { madabhushiDrag { CdColumn 1.48; CdDisc 1.2; } }   // sphereDrag yerine
    breakupModel    none;
    atomizationModel none;
    ...
}
cloudFunctions
{
    madabhushi
    {
        type            madabhushiBreakup;
        C0              3.44;   // sütun kopma süresi
        B0              2.44;   // dalgayla kopan damlanın boyu
        B1              10;     // dalgayla kopma süresi, 0 = kapalı
        ligamentFactor  0.4;    // sütundan sonraki ilk damlaların boy çarpanı, özgün modelde 1
    }
}
```

İsteğe bağlı: `nChild` (5), `Cn` (5), `A1` (0.188), `shedFraction` (0.05).

Koşullar:

* Enjeksiyon damla çapı **memenin delik çapı** olmalı (uniform). Model jeti bu çapta kabul eder.
* Parsel izleme zamana bağlı (Unsteady Particle Tracking) olmalı. Sabit rejim çözücüsünde hibrit mod yeterlidir.
* Jet çevresinde hücre boyu sonucu çok etkiler, aşağıdaki tabloya bakın.
* Model yuvarlak sıvı jeti içindir. İçi boş koni (simpleks) enjektörde denenmedi.

## Denklemler

1. **Sütun:** jet `t_cb = C0 (D0/u_g) sqrt(rho_l/rho_g)` süresince bütün kalır, sürükleme katsayısı 1.48'dir. Bu sırada
   yüzey dalgaları (Wave) `2 B0 Lambda` çaplı damlalar koparır.
2. **Damla:** sütun bitince ve sonraki her parçalanmada `t* = (D/u_bağıl) sqrt(rho_l/rho_g)` ile
   `1.6 t*` boyunca damla diske yassılır (sürükleme 1.2'ye gider), ardından Pilch-Erdman süresi `t_b`'ye kadar beş paket
   bırakır. We < 40 iken bırakma bu aralığın ikinci yarısındadır.
3. **Yeni damla:** `SMD = 1.5 Oh^0.2 We^-0.25 D`; boylar root-normal dağılımdan çekilir. Paketler uçuş yönüne dik
   `5 D/(t_b - t_def)` hızıyla, momentum dengesi bozulmadan halka biçiminde yayılır.
4. Yerel We, kritik değerin (`12 (1 + 1.077 Oh^1.6)`) altına inince yüzey gerilimi damlayı tutar: yeni parçalanma
   başlamaz, süren parçalanma durur.

Bizim seçimlerimiz (bildiride açık değil): disk evresinde sürükleme alanı, bildirinin Oh için verdiği genişleme
oranıyla büyütülür (`madabhushiDrag` içinde `discArea no;` ile kapanır); süre ve boy bağıntıları parçalanmanın
başındaki We ile, durma koşulu yerel We ile hesaplanır; dağılım iki standart sapmada kesilir; sütun süresi yerel gaz hızıyla
toplanır.

## Doğrulama

@@SONUC@@
