# Yerel kontrol sonuçları

OpenFOAM v2106, Windows, seri koşu. Dört ağ için `checkMesh -allTopology -allGeometry`: Mesh OK.

| Vaka | Hücre | Kısa koşu | Sonuç |
|---|---:|---|---|
| 01_pipeFlow | 12111 | 30 iterasyon | Başarılı |
| 02_teePipe | 15668 | 30 iterasyon | Başarılı |
| 03_sandiaD | 8640 | 20 adım, dt=1e-6 s, bitiş 2e-5 s | Başarılı |
| 04_canCombustor | 13807 | 20 adım, dt=1e-6 s, bitiş 2e-5 s | Başarılı |

GUI proje modeli yükleme, VTK sonuç okuma ve U/p/T/Zmean/C alanlarında sonlu değer kontrolleri geçti.

Bu kontroller başlangıç çalışabilirliğini sınar. 500 iterasyonluk veya 0.01 s tam koşu tamamlanmadı; yakınsama ve deneysel doğrulama iddiası yoktur.

Ayrıntılı alan aralıkları ve kullanılan test logları: `validation.json`.
