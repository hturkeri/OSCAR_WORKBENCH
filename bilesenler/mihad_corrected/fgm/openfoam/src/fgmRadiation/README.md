# WSGG gaz ışınımı (`wsggP1`)

CO2 + H2O ışınımını gri olmayan biçimde çözer: Smith, Shen ve Friedman (1982) modelindeki üç gri gaz ve bir
saydam pencere için ayrı ayrı P1 denklemi kurulur. Emilim katsayısını elle çarpmaya gerek kalmaz.
Model ayrı bir kütüphanededir (`libfgmRadiation`); çözücülerin yeniden derlenmesi gerekmez.

## Ayar

MiHAD penceresinde **Models > Radiation > WSGG** bu dosyaların hepsini yazar (`docs/KULLANIM.md` 5i). Elle kurulum:

`system/controlDict`, üst düzey `libs` listesine ekleyin (dosyada tek `libs` olmalı, ikincisi ilkini siler):

```
libs ("libfgmRadiation.dll");      // Linux: libfgmRadiation.so
```

`constant/radiationProperties`:

```
radiation               on;
radiationModel          wsggP1;
solverFreq              1;
wsggP1Coeffs
{
    minAbsorption       0.001;     // [1/m], her gaz için alt sınır (varsayılan)
    report              yes;       // her iterasyonda net kayıp [W], toplam ve gaz gaz (varsayılan no)
    soot                no;        // yes: fgmSoot modelinin isi de ışır (varsayılan no)
}
absorptionEmissionModel none;      // başka model seçilirse çözücü durur
scatterModel            none;
sootModel               none;
transmissivityModel     none;
```

`0/G`, `constant/boundaryRadiationProperties`, `fvSolution` içindeki `G` çözücüsü ve
`laplacian(gammaRad,G)` şeması hazır `P1` modelindekiyle aynıdır. `G` üzerinde `MarshakRadiation`,
`MarshakRadiationFixedTemperature` ve `zeroGradient` desteklenir; periyodik, wedge ve simetri yüzeyleri
kendi türünü korur. Tür adı değiştirmek gerekmez: `fgm_Y_CO2` ve `fgm_Y_H2O` alanları okunur,
yoksa termofizik modelin CO2 ve H2O türleri kullanılır.

MiHAD arayüzü bu dosyaları her yazışta yeniden üretir; elle yapılan değişiklik kalmaz. Yaymanın 0 olduğu yüzeyde
`G` için `zeroGradient` kullanın.

## Denklemler

Her gaz i için `a_i = max(k_i (pCO2 + pH2O), minAbsorption)` ve

```
div( grad(G_i) / (3 a_i) ) - a_i G_i = -4 a_i w_i(T) sigma T^4
```

Enerji kaynağı `sum(a_i G_i) - 4 sigma T^4 sum(a_i w_i)` olur. Duvarlar `w_i(T_duvar)` payıyla yayar.
`w_i` ve `k_i`, pH2O/pCO2 = 1 ve 2 tabloları arasında doğrusal ara değerdir. `soot yes` ise her gazın ve saydam pencerenin emilimine gri is katkısı
`1302 fv T` (1/m; kırılma indisi 1,57 - 0,56i, Rayleigh sınırı) eklenir. Alt sınır, saf hava
hücresinde P1'in tekil olmasını önler ve saydam pencerede duvardan duvara ışınımı taşır.
Çıktılar: toplam `G`, duvar akısı `qr`, yayma ağırlıklı ortalama emilim `a`.

## Doğrulama

Bulutta, Windows ikilileriyle (MinGW 9.3, wine, seri) yapıldı. "Monte Carlo", aynı sıcaklık ve bileşim alanında
aynı WSGG verisiyle çözülen referanstır (pH2O/pCO2 = 2 tablosu).

| Vaka | Sonuç |
|---|---|
| Eş sıcaklıklı gaz tabakası, 5 durum (700-2000 K, 1 ve 3,65 atm) | P1'in analitik çözümünden en çok %0,3 fark; kesin çözüme göre +%9 ile +%13 (P1 hatası) |
| Saf N2, 1000/500 K duvarlar, yayma 1/1 ve 0,8/0,5 | kesin duvar akısından %0,2 fark |
| Gaz, 2000/500 K duvarlar arasında ışınım dengesinde | iki duvar akısı 3e-7 oranında eşit |
| Sandia D, ışınım payı (ölçüm %5,1) | %6,0; Monte Carlo %4,7; hazır P1 + greyMean %8,5 |
| NIST metanol spreyi, 5° periyodik dilim | gaz kaybı 4,48 kW, Monte Carlo 3,99 kW (+%12); çıkış 621 K (ışınımsız 723 K, ölçüm 517 K) |
| Sandia D, durdurup devam etme | kayıp 13,9038 W'tan 13,9032 W'a geçti |

Denenmedi: paralel koşu, gerçek Windows, sprayFGMFoam ve CHT çözücüleri, Aerojet vakası.
`tests/test_wsgg_katsayilari.py` katsayıları Leckner (1972) ile karşılaştırır.

## Hız

Sandia D (19.520 hücre, tek çekirdek), s/iterasyon: ışınımsız 0,24; hazır P1 + greyMean (PCG) 0,37;
`wsggP1` PCG 0,51; `wsggP1` GAMG 0,27. Sonuç aynı kaldığı için önerilen ayar:

```
G { solver GAMG; smoother GaussSeidel; tolerance 1e-10; relTol 0.1; }
```

## Sınırlar

- P1 yaklaşımının hatası kalır. Sıcak ve küçük bir gaz çekirdeği geniş, saydam bir boşlukta duruyorsa P1 kalın
  gazın kaybını fazla verir: tek gri silindirde optik kalınlık (k r) 0,5 iken duvar çekirdeğe bitişikse +%5,
  duvar yarıçapı 1,5 katında +%18, 5 katında +%41.
- pH2O/pCO2 oranı 1-2 aralığına, sıcaklık 300-2400 K aralığına sınırlanır (yayımlanan uyum 600-2400 K).
- CO, CH4 ve yakıt buharı ışınımı ile türbülans-ışınım etkileşimi yoktur.
- Katsayılar 1 atm verisidir, basınçla yalnız kısmi basınç ölçeklenir. 3,65 atm'de Leckner'e göre
  fark 0,03-1 m ve 700-2400 K aralığında -%20 ile +%4.
- Damlacık ışınımı (`radiation on` bulutta) hâlâ `P1` ister; `wsggP1` ile çözücü açılışta durur.
- fvDOM ile çalışmaz.
