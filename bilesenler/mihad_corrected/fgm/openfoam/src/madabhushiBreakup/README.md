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
* Jet çevresinde hücre boyu delik çapından küçük olmalı, aşağıdaki tabloya bakın.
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

Bulutta, Windows ikilileriyle (MinGW 9.3, wine, seri) yapıldı. Gerçek Windows'ta ve paralelde denenmedi.

**Bağıntılar:** `tests/madabhushi/relations.cpp` yayımlanan değerlerle karşılaştırır
(`g++ -O2 relations.cpp && ./a.out`; GUI testleri de koşar).

**Küçük koşu:** enjekte edilen kütle = sistemdeki + buharlaşan (7 haneye kadar), durdur/devam, hatalı ayarda durma,
MiHAD arayüzünün yazdığı `simpleSprayFGMFOAM` vakası (ilk sürümle `sprayFGMFoam` da).

**Deney:** Sekar vd. ölçümü (değerler bildirideki grafiklerden okundu). Jet-A, delik 0.457 mm, 5.066 bar, 300 K, We 1500,
momentum oranı J 10 ve 20, orta düzlemde 30 ve 60 delik çapı geride. Hesapta n-dodekan (aynı We ve J), `sprayFGMFoam`,
k-epsilon, `stochasticDispersionRAS`, 1.1 ms koşu, 0.65 ms'den sonra 19 kaydın ortalaması. MiHAD arayüzü sprey
dağılım modelini `none` yazar; bu ayarla doğrulama koşusu yapılmadı.

| 0.3 mm hücre, varsayılan katsayılar | J10 x/d 30 | J10 x/d 60 | J20 x/d 30 | J20 x/d 60 |
|---|---|---|---|---|
| Hesap, tüm düzlemin SMD'si [µm] | 19.2 | 19.2 | 17.9 | 17.9 |
| Ölçüm, orta hat noktalarının ortalaması [µm] | 22.7 | 22.8 | 21.7 | 23.0 |
| Orta hatta nokta nokta SMD farkı (ort. mutlak) | % 41 | % 39 | % 41 | % 46 |
| Orta hatta damla hızı farkı (ort. mutlak) | % 15 | % 9 | % 16 | % 7 |

* Sıvının yoğun olduğu yükseklikte boy tutuyor (J10 x/d 30, 7-8 mm: 27 µm, ölçüm 22-23 µm). Duvara yakın yarıda damlalar yaklaşık
  yarı boyda (7-12 µm, ölçüm 17-25 µm).
* Yanal yayılma dar: J10 x/d 30'da sıvının % 95'i ±2 mm içinde; ölçülen sprey yaklaşık ±7 mm. Bildirideki Fluent sonucu da
  dardır.
* Reitz-Diwakar (`Cbag 6 Cb 0.785 Cstrip 0.5 Cs 10`) aynı akışta sıvıyı 14.7 mm yüksekliğe taşır; ölçülen sprey yaklaşık
  10.5 mm'de biter. Madabhushi'de sıvının ortası 7.3 mm, % 95'i 10.2 mm altındadır.
* `ligamentFactor 1` (0.9 mm ağ) spreyin üst kenarında 34-37 µm verir (ölçüm 23-25 µm); 0.4 daha iyidir, bildirideki gibi.

| Ağ (J10, x/d 30) | Tüm düzlem SMD [µm] | Sıvının orta yüksekliği [mm] |
|---|---|---|
| 0.9 mm | 16.9 | 6.0 |
| 0.6 mm | 19.9 | 6.9 |
| 0.3 mm | 19.2 | 7.3 |

Durma koşulu, J10 koşularına bakılarak seçildi: We yalnız başta alınıp hiç durdurulmazsa düzlem SMD'si yaklaşık 10 µm, her
bağıntıda yerel We kullanılırsa 32-38 µm çıkar. J20 bu seçimden sonra, hiçbir ayar değiştirilmeden koşuldu.
