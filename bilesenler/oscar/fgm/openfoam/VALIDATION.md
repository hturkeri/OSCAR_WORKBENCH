# reactingFGMFoam doğrulama kaydı

Rapor: 22 Ekim 2026. Hedef ortam: WSL Ubuntu 24.04, OpenCFD OpenFOAM v2412,
double precision, 32-bit labels. Sonuçlar mevcut `tests/*.json` ve çalışma
loglarından alınmıştır; deneysel Sandia D doğrulaması değildir.

## Tamamlanan kontroller

| Kontrol | Sonuç |
|---|---|
| Solver + FGMTable + FGMCombustion + FGMThermo derlemesi | Geçti |
| Python sayısal regresyonları | 21 test geçti |
| C++ tablo sorgusu / bağımsız SciPy karşılaştırması | 174 sorgu, 4 koordinat ve 70 alan geçti |
| Sandia D başlangıç ağı | 2880 hücre, checkMesh: Mesh OK |
| Seri kısa başlangıç entegrasyonu | 20 µs tamamlandı |
| İki MPI işlemcisi + reconstructPar | 20 µs tamamlandı |
| Hız rampasının sonrasını kapsayan seri entegrasyon | 3 ms tamamlandı |
| Yazılan T ve rho / bağımsız tablo sorgusu | Geçti |
| Fiziksel C ve ha → normalize koordinat kontrolü | Geçti |

## Tablo ve girişler

Saf metan–kuru hava koordinatı kullanılmıştır. Sandia jet karışımı için
`Z=0.15637226482558783`, pilot bileşimi için `Z=0.042726023454730824` PDF ekseninde
tam düğümdür. Doğrulama tablosu 7 laminer Z noktası, 21 c noktası ve 5 eta
noktasından; PDF ise 18 Zmean, 5 Zseg, 21 c, 5 eta düğümünden oluşur.
Bu kaba çözünürlük başlangıç testine yöneliktir.

Jet hedefi 294 K için tablo 293.9991 K; pilot hedefi 1880 K için 1874.0154 K;
coflow hedefi 291 K için 291 K verir. Pilot sıcaklığını zorlamak için fiziksel
C/ha değiştirilmemiştir. Ayrıntılar `tutorials/SandiaD/inlet_report.json` içindedir.

## 3 ms başlangıç testinin son durumu

| Ölçüt | Değer |
|---|---:|
| İç hücre sıcaklık aralığı | 291–1872.3048 K |
| Referans basınçtan en büyük bağıl sapma | %0.1466 |
| En büyük mutlak entalpi sorgu kalıntısı | 4.1578 J/kg |
| En büyük fiziksel C sorgu kalıntısı | 0.00045918 |
| En büyük tür kütle kesri toplam hatası | 1.35×10⁻¹² |

Tablo sınırlandırması bazı hücrelerde/yüzlerde devreye girmiştir. Yukarıdaki
kalıntılar saklanmış, C ve ha alanları sessizce değiştirilmemiştir. Z/c/eta ağı,
tablo entalpi kapsamı, CFD ağı ve zaman adımı duyarlılığı fiziksel doğrulama
öncesinde incelenmelidir. Son durum değerleri, bütün zaman geçmişinin maksimumu değildir.

## Seri / paralel karşılaştırması

Aynı 20 µs sonunda en büyük hücre farkları:

| Alan | En büyük mutlak fark |
|---|---:|
| T | 2.631×10⁻⁶ K |
| p | 7.57×10⁻⁴ Pa |
| ha | 2.6402×10⁻³ J/kg |
| C | 1.8602×10⁻¹¹ |
| Zmean | 3.4697×10⁻¹⁰ |

## Kanıt dosyaları

- `log.build`: derleme çıktısı.
- `tutorials/SandiaD/log.checkMesh`: ağ kontrolü.
- `tests/log.smoke`, `tests/smoke_results.json`: kısa seri test.
- `tests/log.startup`, `tests/startup_results.json`: 3 ms seri test.
- `tests/log.parallel`, `tests/parallel_results.json`: iki işlemcili test.
- `tests/serial_parallel_difference.json`: alan karşılaştırmaları.
- `tests/lookup/queries.txt`, `actual.txt`: C++ interpolasyon test verileri.

## Henüz doğrulanmayanlar

İstatistiksel yakınsamış alev, deneysel eksenel/radyal profiller, ağ/tablo/zaman
bağımsızlığı ve NOx doğruluğu doğrulanmadı. Uniform giriş hızları, tahmini giriş
türbülansı, kuru coflow ve kapalı radyasyon tutorial varsayımlarıdır.
OpenFOAM Foundation sürümleri ve v2412 dışındaki ABI'ler test edilmedi.
