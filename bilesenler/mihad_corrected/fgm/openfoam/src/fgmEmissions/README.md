# NO ve CO emisyonu (`fgmEmissions`)

Hazır bir FGM çözümünde NO ve CO için taşınım denklemi çözer ve çıkışlardaki emisyonu raporlar. Alev değişmez: akışa,
sıcaklığa ve yakıta geri besleme yoktur. Ayrı kütüphanedir (`libfgmEmissions`); çözücülerin ve FGM tablosunun yeniden
üretilmesi gerekmez.

## Kullanım

MiHAD penceresinde **Models > Emissions** (`docs/KULLANIM.md` 5k). Elle, `system/controlDict` içindeki `functions` bölümüne:

```
fgmEmissions
{
    type            fgmEmissions;
    libs            ("libfgmEmissions.dll");       // Linux: libfgmEmissions.so
    executeControl  onEnd;                         // zamana bağlı çözücüde timeStep
    writeControl    writeTime;
    NO              yes;
    CO              yes;
    routes { thermal yes; prompt yes; n2o yes; nnh yes; reburn yes; promptRate GRI211; }   // ya da GRI30
    inlets { giris { NO 0; HCN 0; CO 0; } }        // isteğe bağlı, kütle oranı
}
```

Bitmiş bir sonuç için çözücüyü başlatmadan: `fgmEmissionFoam -latestTime`. Paralelde `-parallel`.

- Kararlı çözücü: denklemler her kayıtta ve koşunun sonunda yakınsayana kadar çözülür (denenen vakalarda 21-24 iterasyon).
- Zamana bağlı çözücü: her zaman adımında bir adım ilerler. NO sıfırdan (ya da son kayıttan) başlar; çıkıştaki değer gazın
  odada kalma süresi geçmeden anlamlı değildir. Başlangıç alanı için önce kararlı sonuç kullanın.
- Çıktı: `YNO_emis`, `YHCN_emis`, `YCO_emis` ve `postProcessing/fgmEmissions/<zaman>/fgmEmissions.dat`
  (EINOx NO2 cinsinden, EICO, kuru gazda %15 O2'ye çevrilmiş ppm).
- Tabloda O, OH, H, O2, N2, H2O ve CO bulunmalıdır. CH yoksa CH2'den hesaplanır (DLR-A'da EINOx farkı %0,3).

## NO

Isıl (Zeldovich, Hanson ve Salimian 1984), N2O ve NNH yolları, ani (CH + N2) NO, HCN'nin oksidasyonu ve NO'nun
hidrokarbon radikalleriyle geri yakılması. Hız sabitleri `noxKinetics.H` içinde kaynaklarıyla yazılıdır. Radikaller FGM
tablosundan gelir. Hızlar Z üzerinde beta dağılımıyla ortalanır.

CH çok ince bir tabakada bulunur. Tablodan ortalama ilerleme değişkeninde okunursa ani NO birkaç kat fazla çıkar. Bu
yüzden ani NO ve geri yakma, üretilen ilerleme değişkenine bağlanır: birim C başına verim, aynı karışımın laminer alev
tabakasından (öz değer problemi) hesaplanır ve `omega_C` ile çarpılır.

Ani NO hızının varsayılanı GRI-Mech 2.11'dir. GRI-Mech 3.0 hızı Sandia D, E ve F alevlerinde NO'yu yaklaşık 2 kat fazla verir
(Cao ve Pope, Combust. Flame 143 (2005) 450). Daha yeni ölçümler 3.0'a yakındır; seçim bir uzlaşmadır, `promptRate GRI30` ile değişir.

## CO

Ön karışımlı alevlerden üretilen tablo, zengin tarafta CO'yu 1,5-3 kat fazla verir. Taşınan CO tablodan okunmaz: ilerleme
değişkeniyle birlikte üretilir (`dY_CO/dC * omega_C`) ve CO + OH = CO2 + H hızıyla (GRI-Mech 3.0) denge değerine gider.
Böylece tablo değişmeden karışma etkisi hesaba girer, soğuyan gazda CO'nun donması da görülür.

## Doğrulama

Eksen üzerindeki en büyük değer (kütle oranı) ve yeri. Ölçümler: TNF Workshop, Sandia/TU Darmstadt.
CO ölçümü LIF, hesap MiHAD Corrected, C1 = 1,50.

| Alev, tablo | NO ölçüm [ppm] | NO hesap | CO ölçüm [%] | CO taşınan | CO tablo |
|---|---|---|---|---|---|
| Sandia D, ön karışımlı, ışınımlı | 60,0 (x/D 50) | 56,9 (46) | 4,5 (40) | 5,3 (29) | 13,4 (28) |
| Sandia D, ön karışımlı, ışınımsız | 60,0 | 61,8 (48) | 4,5 | 5,4 (29) | 13,5 |
| Sandia D, difüzyon, ışınımlı | 60,0 | 75,9 (47) | 4,5 | 4,0 (29) | 7,4 |
| DLR-A, ön karışımlı, ışınımsız | 62,3 (65) | 39,6 (65) | 2,9 (45) | 3,0 (31) | 9,6 (29) |

`promptRate GRI30` ile: Sandia D (ışınımlı, ön karışımlı) 84,1 ppm, DLR-A 54,2 ppm. Hiçbir hız iki alevi birden tutturmaz.
Ani NO hızı Sandia D yayınlarına göre seçildiği için Sandia D'nin NO sonucu bağımsız bir sınama sayılmaz; DLR-A bağımsızdır.

- Laminer alevler (`tests/emissions/verify.py`, Cantera ve GRI-Mech 3.0, 8 alev, 1-10 atm): NO tepesi -%20 ile +%16 arasında.
- Aynı vaka Linux'ta seri, 3 parça paralel ve Windows ikilisiyle (wine) aynı sonucu verir.
- NIST metanol spreyi: rapordaki yakıt debisi damla debisine eşittir. Bu alevde NO ölçümü yoktur.
- Zamana bağlı `sprayFGMFoam` içinde 20 adım çalıştırıldı; sonuç ölçümle karşılaştırılmadı.

## Sınırlar

- Doğrulama 1 atm metan alevleriyledir. Basınçlı gaz yağı alevinde NO ve CO ölçümüyle karşılaştırma yapılmadı.
- CO tepesi alevde ölçülenden önce oluşur (Sandia D x/D 29, ölçüm 40) ve alevin aşağısında düşük kalır: DLR-A x/D 60'ta
  %0,8, ölçüm %1,9. Fakir dış kenarda ise fazladır (DLR-A x/D 40, r/D 4: %0,85, ölçüm %0,14).
- Isıl NO sıcaklığa çok duyarlıdır; ışınım kapalıyken fazla çıkar. Sıcaklık dalgalanması yalnız Z ve entalpi üzerinden girer.
- NO2 ayrı çözülmez; EINOx bütün NO'nun NO2'ye döndüğü varsayımıyla yazılır (standart tanım).
- Yakıttaki azot, is ve is üzerindeki tepkimeler yoktur. Katı bölgeli (CHT) çözücülerde arayüz ayarı kapalıdır.
- Gerçek Windows'ta, MS-MPI ile paralelde ve Aerojet vakasında denenmedi.
