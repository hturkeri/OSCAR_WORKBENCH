# FGM olmadan Enhanced Wall Treatment — v2106

GUI: Physics > Viscous > k-epsilon > Standard veya Realizable > Enhanced Wall Treatment (two-layer). Species/FGM kapalıyken de etkin.

İki katmanlı Wolfstein/Chen–Patel kapanışı ve Kader duvar yasası mevcut ortak kaynak kodundan kullanılır. Bu, Fluent teorisindeki yaklaşımın açık kaynak uygulamasıdır; Fluent ile birebir sonuç eşitliği iddiası yoktur. Basınç gradyanı, duvar pürüzlülüğü ve yüksek Mach düzeltmeleri bu kapsamda değildir.

## Dosya sözleşmesi

- `makeIncompressibleEWT.C`: standart incompressible RAS kayıtları; FGM/thermo gerektirmeyen simpleFoam/pimpleFoam desteği.
- `makeEWT.C`: mevcut fluidThermo kayıtları; FGM ve normal termofizik desteği.
- `Make/options`: incompressible transport/turbulence başlık ve link bağımlılıkları.
- GUI yazıcısı `controlDict/libs` içine kütüphaneyi, turbulenceProperties içine seçilen EWT modelini ekler.
- Duvarlarda k/epsilon zeroGradient, nut fgmEWTNutWallFunction; enerji varsa alphat fgmEWTAlphatWallFunction.
- RNG k-epsilon, SST ve SA için bu EWT seçilmez. Kütüphane adındaki fgm öneki geriye uyumluluk için korunur.

## Windows v2106 gerçek solver kontrolleri

FGM kapalı; 0.2 m uzunluğunda yarım kanal; 10 m/s giriş; 300 K akışkan, ısıtmalı vakalarda 350 K duvar. Tüm vakalar 300 iterasyon tamamladı. Ağ kontrolleri geçti, k/epsilon pozitif, nut/alphat negatif olmayan ve tüm sonuç alanları sonlu.

| Vaka | Solver | Hücre | Duvar y+ min–max |
|---|---|---:|---:|
| standard-cold-coarse | simpleFoam | 320 | 24.883–30.747 |
| standard-cold-fine | simpleFoam | 1600 | 0.224–0.470 |
| standard-heated-coarse | rhoSimpleFoam | 320 | 24.883–30.747 |
| standard-heated-fine | rhoSimpleFoam | 1600 | 0.224–0.470 |
| realizable-cold-coarse | simpleFoam | 320 | 24.895–30.773 |
| realizable-cold-fine | simpleFoam | 1600 | 0.223–0.473 |
| realizable-heated-coarse | rhoSimpleFoam | 320 | 24.895–30.773 |
| realizable-heated-fine | rhoSimpleFoam | 1600 | 0.223–0.473 |

Bu koşular derleme, kayıt, sınır koşulları ve çalışma doğrulamasıdır; deneysel/Fluent karşılaştırması veya ağ bağımsızlığı çalışması değildir.

Tekrarlama: repo kökünden FoamStudio Python ortamıyla `python openfoam/tests/run_nonfgm_ewt.py`. Sonuçlar `output/ewt-nonfgm-validated/results.json` altında; test mevcut sonuçların üzerine yazmaz.

Kaynak: [Ansys Fluent EWT Theory Guide](https://www.afs.enea.it/project/neptunius/docs/fluent/html/th/node101.htm).
