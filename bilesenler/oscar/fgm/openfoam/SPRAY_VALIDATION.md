# simpleSprayFGMFOAM doğrulama kaydı

22 Ekim 2026; WSL Ubuntu 24.04, OpenCFD OpenFOAM v2412, double precision,
32-bit labels. Bu kayıt yazılım bağlantısını ve korunum kontrollerini kapsar;
deneysel sprey alevi doğrulaması veya ağ/tablo bağımsızlığı değildir.

## Kontroller

| Kontrol | Sonuç |
|---|---|
| simpleSprayFGMFOAM ve libfgmLagrangian derlemesi | Geçti |
| Mevcut Python regresyonları | 21 test geçti |
| Metanol counterflow manifold | 5/5 Z çözüldü; stokiyometrik nokta yeniden denemeyle |
| Metanol PDF | 14 Zmean × 5 g × 21 c × 5 eta, termo yardımcı alanları dahil |
| 320 hücreli örnek ağ | checkMesh: Mesh OK |
| Seri, 20 SIMPLE iterasyonu, gerçek metanol buharlaşması | Tamamlandı |
| İki MPI işlemcisi, 20 iterasyon ve reconstructPar | Tamamlandı |
| Kontrollü kütle/Z/C/varyans/mutlak enerji matrisi | Geçti |
| 53 tür × 3 sıcaklık: W, Cp, Ha, Hc / Cantera | 159 kontrol geçti |
| Uyumsuz buhar bileşimi | Beklenen açık hata ile reddedildi |
| Yazılan fiziksel Z/var/C/ha → g/cNorm/eta ve T | Bağımsız SciPy sorgusuyla geçti |

Tür termo kontrolünde NASA polinom birleşim sıcaklığında aynı taraf kullanılır:
OpenFOAM tam Tcommon'da üst polinomu, Cantera alt polinomu seçer. Polinomların
küçük birleşim süreksizliğini yanlış bir aktarım hatası olarak saymamak için
Cantera üst tarafın makine hassasiyetindeki ilk sıcaklığında sorgulanır.
OpenFOAM/Cantera gaz sabiti farkı yükleme sırasında düzeltilmiştir.

## Seri sonuç, 20. iterasyon

- Enjekte edilen debi: **1.0×10⁻⁷ kg/s**.
- Gevşetilmiş buharlaşma kaynağı: **9.9999904633×10⁻⁸ kg/s**.
- Net sınır kütle akısı: **1.0000518620×10⁻⁷ kg/s**.
- Kütle bilançosu farkı: **5.28×10⁻¹² kg/s** (enjeksiyon debisinin yaklaşık %0.0053'ü).
- Hücre sıcaklık aralığı: **597.5696–600.0157 K**.
- Oluşum entalpisi kaynak toplamı: **−0.62711024 W**.
- Maksimum entalpi tablo artığı: **1.75×10⁻¹⁰ J/kg**.
- Maksimum fiziksel C tablo artığı: **3.57×10⁻²⁰**.
- Maksimum tür toplamı hatası: **9.50×10⁻¹³**.

Bunlar son iterasyona aittir. 20 iterasyonla yakınsama iddia edilmez. Kaynak
debisinin 1.0×10⁻⁷ kg/s'ye çok yakın olması, .5 kaynak gevşetmesiyle her adımda
aynı debide tamamen buharlaşan damlacıklara yaklaşılmasıyla tutarlıdır.

İki işlemcili testte kütle bilançosu farkı **4.52×10⁻¹² kg/s** oldu. Seri ve
paralel alanların maksimum sıcaklık farkı **0.00187 K**, maksimum Zmean farkı
**7.13×10⁻⁷**. Rastlantısal parcel örneklemesi ve doğrusal çözüm sırası nedeniyle
alanların birebir aynı olduğu iddia edilmez.

## Kanıt dosyaları

- `log.sprayBuild`: kütüphane ve solver derlemesi.
- `tests/log.spraySources`: kontrollü kaynak matrisi testi.
- `tests/log.spraySourcesExplicit`: açık enerji kaynağı testi.
- `tests/log.sprayInvalidVapor`: beklenen uyumsuz bileşim hatası.
- `tests/log.pythonSprayRegression`: Python regresyonları.
- `tests/spray_results.json`, `tests/spray_parallel_results.json`.
- `tests/spray_serial_parallel_difference.json`.
- `tutorials/methanolSpray/log.simpleSprayFGMFOAM` ve `carrier_checks.txt`.

Python regresyonları çalışırken geçici dosya yolu proje içindeki `.test_tmp`
olarak seçildi; Windows sandbox'ın varsayılan geçici klasöründeki izin sorunu
test kodunda değişiklik gerektirmedi.

Bu soğuk buharlaşma örneği güçlü reaksiyonlu kararlı bir sprey alevini,
farklı sıvı korelasyonlarının doğruluğunu, parçalanma modellerini, radyasyonu
veya çok bileşenli yakıtların farklı hızlarda buharlaşmasını doğrulamaz.
