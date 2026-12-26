# Moss-Brookes is modeli (`fgmSoot`)

FGM çözücülerinin yanında isin kütle oranını (`Ysoot`) ve parçacık sayısını (`nSoot`, 1e15 parçacık/kg gaz)
taşıyan iki denklemli yarı ampirik model (Brookes ve Moss, Combust. Flame 116, 1999). Ayrı kütüphanedir
(`libfgmSoot`): çözücüler ve yanma tablosu değişmez, `controlDict` onu fonksiyon nesnesi olarak yükler.

## Ayar

MiHAD penceresinde **Models > Soot > Moss-Brookes** (`docs/KULLANIM.md` 5j). Elle, `system/controlDict`:

```
functions
{
    soot
    {
        type                    fgmSoot;
        libs                    (fgmSoot);
        // Hepsi isteğe bağlı; yazılanlar varsayılandır
        pdf                     beta;      // beta | threeDelta: tablonun Z PDF'i ile aynı seçin
        inceptionRate           54;        // [1/s]
        inceptionTemperature    21100;     // [K]
        inceptionMass           144;       // [kg/kmol]
        coagulation             1;
        growthRate              11700;     // [kg m/kmol/s]
        growthTemperature       12100;     // [K]
        growthExponent          1;         // C2H2 derişiminin üssü m; 3-4 atm için growthRate 30.7, m 0.4
        oxidationRateOH         105.8125;  // [kg m/kmol/K^0.5/s]
        collisionEfficiencyOH   0.04;
        oxidationRateO2         0;         // [kg m/kmol/K^0.5/s], Lee ve ark. için 8903.51
        oxidationTemperatureO2  19778;     // [K]
        oxidationScale          0.015;     // bütün oksitlenmenin çarpanı, aşağıya bakın
        sootDensity             1800;      // [kg/m3]
        Sct                     1;         // isin türbülanslı Schmidt sayısı
        relaxation              0.9;       // zamana bağlı koşuda 1
        sweeps                  1;         // iterasyon başına is çözümü
        report                  yes;       // günlüğe toplam kütle, en büyük fv, çıkan is
    }
}
```

Çıktılar: `Ysoot`, `nSoot`, `sootFv` (hacim oranı, m3/m3) ve `sootDiameter` (ortalama çap, m). `Ysoot` ve `nSoot`
alanları yoksa sıfırdan başlar; devam eden koşuda kayıttan okunur. Açıklıklar `inletOutlet` (giren gazda is yok),
duvarlar `zeroGradient` alır. `sootInception`, `sootGrowth` ve `sootOxidation` alanları denetim içindir, istenirse
`writeObjects` ile yazılır.

İsin ışıması için `constant/radiationProperties` içinde `wsggP1Coeffs { soot yes; }` gerekir (`../fgmRadiation`).

## Denklemler

M is kütlesi, N parçacık sayısı (1 m3 gazda), A = π^(1/3) (6M/ρs)^(2/3) N^(1/3) yüzey alanı, derişimler kmol/m3:

```
dN/dt = NA 54 [C2H2] exp(-21100/T)  -  (24 R T / (ρs NA))^(1/2) dp^(1/2) N^2
dM/dt = 144 · 54 [C2H2] exp(-21100/T)
      + growthRate [C2H2]^m exp(-12100/T) A
      - oxidationScale T^(1/2) (105,8125 · 0,04 [OH] + oxidationRateO2 [O2] exp(-19778/T)) A
```

C2H2, OH, O2, sıcaklık ve yoğunluk tablonun varyanssız (`Zseg = 0`) kesitinden okunur; hızlar her tablo
düğümünde karışım oranı PDF'iyle ortalanır. Parçacık yüzeyi (A) ile gaz arasındaki korelasyon hesaba katılmaz.

`oxidationScale` bu eksikliğin karşılığıdır. İs alevin zengin yanında, OH ise fakir yanındadır; ikisi gerçekte
aynı anda aynı yerde bulunmaz, ortalama değerler ise üst üste biner. Brookes (doktora tezi, Cranfield 1996) aynı
kapamayla tam oksitlenmenin tepe isi iki mertebeden fazla düşük verdiğini gösterdi ve 1 atm metan alevi için 0,015
çarpanını buldu. Varsayılan bu değerdir.

Büyüme sabitinin C2H2 üssü (m) basınca duyarlılığı belirler. Tezdeki iki sabit takımı aynı laminer metan alevine
uydurulmuştur: `growthRate 11700`, `growthExponent 1` (varsayılan) ve `growthRate 30.7`, `growthExponent 0.4`.

## Doğrulama

Deney: S. J. Brookes, doktora tezi, Cranfield Üniversitesi, 1996. 4,07 mm memeden 10,3 g/min metan, 155 mm cam boru içinde
708 g/min hava, 290 K, 1 ve 3 atm. Hesap: `simpleSprayFGMFOAM`, 5° dilim, 14.080 hücre, standart k-ε (C1 = 1,5), GRI 3.0
difüzyon alevi tablosu, WSGG gaz + is ışınımı. 1 atm alevi memeye tutunmadığı için ilk 10 mm'de ateşleme bölgesi açık tutuldu.
Ölçülen is değerleri tezdeki grafiklerden okundu (yaklaşık ±%3).

Eksendeki is hacim oranı, ppm:

| Yükseklik | Ölçüm | 11700, m = 1 | 30,7, m = 0,4 |
|---|---|---|---|
| 1 atm, 300 mm | 0,067 | 0,091 | 0,137 |
| 1 atm, 350 mm | 0,122 | 0,155 | 0,239 |
| 1 atm, 425 mm | 0,163 | 0,196 | 0,326 |
| 3 atm, 150 mm | 0,49-0,56 | 1,9 | 0,38 |
| 3 atm, 200 mm | 1,30 | 4,2 | 0,96 |
| 3 atm, 250 mm | 1,34 (en büyük) | 6,3 | 1,81 |
| 3 atm, 300 mm | 1,09 | 6,9 (en büyük) | 2,37 |
| 3 atm, 350 mm | 0,53 | 6,2 | 2,37 (en büyük 2,44) |

- 1 atm'de varsayılan sabitler eksende %20-36 fazla verir. İs bölgesi ölçülenden dardır: 425 mm'de eksenden 25 mm
  uzakta 0,060 ppm, ölçüm 0,127 ppm. 0,015 çarpanı bu alevde ayarlandığı için bu bir bağımsız doğrulama değil, modelin
  tezdeki sonucu verdiğinin göstergesidir.
- 3 atm'de varsayılan sabitler tepe isi 5 kat fazla verir (tezde de yaklaşık 3 kat). m = 0,4 ile fark 1,8 kata iner ve tepe
  250 mm yerine yaklaşık 330 mm'de oluşur. m = 0,4 seçimi de tezde bu aleve bakılarak yapılmıştır.
- Eksen sıcaklığı 1 atm'de 150-425 mm arasında ölçümden en çok 90 K, 3 atm'de (m = 0,4) 100-250 mm arasında en çok 150 K
  farklıdır.
- Tam oksitlenme (`oxidationScale 1`) 1 atm'de tepe isi 0,0015 ppm'e, ölçümün yaklaşık yüzde birine indirir.
- 27.846 hücreli ağda 1 atm tepe isi 0,190 ppm (14.080 hücrede 0,196 ppm).
- Işınım kapalıyken 1 atm alevinin eksen sıcaklığı 350 mm'de 140 K fazla, tepe is 0,57 ppm olur. İs hesabında ışınımı açık tutun.

Kod denetimi: hız terimleri, tablodan ve `pdf_table.beta_weights`ten bağımsız bir betikle yeniden hesaplandı, en büyük
bağıl fark 7e-5. Çözülen alanda net is üretimi ile çıkıştan giden is arasındaki fark %1'in altındadır. Windows kitaplığı
(MinGW 9.3, wine) ile Linux derlemesi arasında is değerlerinde en çok 3e-8 bağıl fark vardır; iki işlemcili koşu tek işlemciliyle
2e-4 içinde aynıdır; durdurup devam etme denendi.
Denenmedi: gerçek Windows, sprey alevi, gazyağı, `sprayFGMFoam` ve `reactingFGMFoam`, Aerojet vakası.

## Sınırlar

- Sabitler metan alevlerine uydurulmuştur. Gazyağı gibi başka yakıtlarda sonucu tasarımları karşılaştırmak için kullanın.
- Gaz is için karbon kaybetmez. Yakıt karbonunun yüzde birkaçından fazlası ise dönüşüyorsa sonuç fazladır.
- Aromatik ara ürünler (C6H6) kullanılmaz; tabloda C2H2, OH ve O2 yeterlidir.
- Tablo açılışta ikinci kez okunur; büyük tabloda başlangıç uzar.
- Katı bölgeli (CHT) vakalarda kullanılamaz.
