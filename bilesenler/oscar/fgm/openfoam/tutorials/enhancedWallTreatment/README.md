# Enhanced wall treatment — ısıtılmış kanal

Üç case aynı 1 m uzunluğundaki kanalın 10 mm yüksekliğinde yarısını çözer.
Giriş 20 m/s, 300 K; duvar 350 K, üst yüzey simetri düzlemidir.
Çıkış basıncı 101325 Pa'dır. Reaksiyon, damlacık ve radyasyon kapalıdır.

| Case | Çözücü | Ağ |
|---|---|---|
| fine | simpleSprayFGMFOAM | 80 × 80, duvara doğru sıklaşan |
| coarse | simpleSprayFGMFOAM | 80 × 6, düzgün |
| coarseReference | rhoSimpleFoam | coarse ile aynı |

Üçünde de `fgmEWTKEpsilon` ve yeni nut/alphat duvar koşulları kullanılır.
Referans case, duvar modeli yerine farklı bir model seçmez; **FGM termo
entegrasyonunu** standart ideal gaz thermo ile karşılaştırır.
Sentetik tablo Cp=1000 J/(kg K), mu=1e-5 Pa s, kappa=0.1 W/(m K),
Pr=0.1 olan ideal N2 gazıdır. Bu özellikler gerçek azot taşınım verisi değildir.
Tablo 250–450 K aralığındadır; tek basınç toleransı %5 korunur.

OpenFOAM v2412 ortamı yüklendikten sonra proje `openfoam` dizininde:
```bash
bash Allwmake
bash tutorials/enhancedWallTreatment/Allrun
```

Her case ayrı da çalıştırılabilir: `bash <case>/Allrun`.
Sıfırdan başlayan bu komut aynı case'in logunu ve sonuçlarını yeniler (fine: 2400, diğerleri: 1200 iterasyon).
Case üreticisi `tools/make_ewt_tutorial.py` mevcut klasörlerin üzerine yazmaz.

Proje Python ortamında:
```bash
python openfoam/tests/check_ewt.py
```
Komut `openfoam/tests/ewt_results.json` ve `ewt_channel.png` üretir.
Başarılı kontrol için çözümlerin bitmesi, pozitif türbülans alanları, ince ağda
maksimum y+<3 ve kaba ağda minimum y+>30, kütle dengesi, %1 altında enerji
dengesizliği ve FGM/referans sıcaklık-hız farklarının küçük olması aranır.
Enerji kontrolünde kinetik enerji ve girişten eksenel ısı iletimi de hesaba
katılır. Çıkış alanı ve duvar ısı akısı ayrıca grafiğe aktarılır.

Bağımsız duvar yasası testi, OpenFOAM gerektirmeyen bir C++ derleyicisiyle:
```bash
g++ -std=c++17 openfoam/tests/ewtLawsTest.C -o /tmp/fgmEwtLawsTest
/tmp/fgmEwtLawsTest
```

İnce/kaba ağ sonuçlarının eşit olması garanti edilmez. Kanal girişi ve termal
gelişim bölgesi çözülür; bu örnek tam gelişmiş akış korelasyonu veya Fluent
eşdeğerliği validasyonu olarak yorumlanmamalıdır. Model, denklemler ve
kısıtlamalar: [kütüphane açıklaması](../../src/fgmEnhancedWallTreatment/README.md).

## v2412 ile elde edilen sonuçlar

| Ölçüm | fine | coarse |
|---|---:|---:|
| Duvar y+ aralığı | 0.291–0.446 | 82.21–96.40 |
| Gazın aldığı duvar ısısı | 5.104 W | 4.358 W |
| Bağıl enerji dengesizliği | %0.176 | 3.8e-8 % |

Kaba FGM ile aynı ağdaki standart thermo referansı arasındaki maksimum fark
**9.62e-5 K** ve **2.02e-4 m/s** oldu. Üç çözümün korunum/alan kontrolleri ve
bağımsız duvar yasası limit testi geçti. İnce çözüm, 1200 sonucundan yeniden
başlatılarak 2400 iterasyona tamamlandı; verilen Allrun doğrudan 0'dan 2400'e gider.

İnce ve kaba ağın toplam duvar ısısı yaklaşık **%14.6 farklıdır**. Dolayısıyla
bu sonuç ağ bağımsızlığı veya Fluent ile sayısal eşitlik kanıtı değildir.
Özellikle giriş bölgesindeki ısı transferi ağdan etkilenmektedir. Sonuç raporu
ve grafik `openfoam/tests/ewt_results.json` ve `ewt_channel.png` içindedir.
