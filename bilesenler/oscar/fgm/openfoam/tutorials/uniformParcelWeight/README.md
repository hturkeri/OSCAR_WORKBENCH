# v2412 konik nozül ve eşit parsel ağırlığı

Bu örnek, Aachen vakasının kapalı haznesine 1,25 ms boyunca sabit debide n-heptan püskürtür. Enjektör ayarlarının tamamı [sprayCloudProperties](constant/sprayCloudProperties) içindeki `subModels/injectionModels/model1` sözlüğündedir.

| Ayar | Bu vakadaki anlamı |
| --- | --- |
| `massTotal 4.8e-3` | Bu özel modda kütlesel debi 0,0048 kg/s olur. |
| `duration 1.25e-3` | Tam püskürtmede beklenen toplam kütle 0,0048 × 0,00125 = **6 × 10⁻⁶ kg**. |
| `flowType constantVelocity` | Çıkış hızı 100 m/s, iç ve dış yarı açılar 0° ve 10° olur. |
| `injectionMethod disc` | Çıkış noktaları 0,19 mm çaplı disk üzerinde örneklenir. |

## Çalıştırma

1. [Aachen hazırlık adımlarını](../aachenBombFGM/README.md) izleyerek o vakanın `constant/fgmTable` dosyasını üret.
2. WSL/Linux içinde OpenCFD v2412 ortamını yükle. Deponun `openfoam` dizininde aşağıdakileri çalıştır.

```bash
bash Allwmake
bash tutorials/uniformParcelWeight/Allrun
```

Betik hazırlanan Aachen başlangıç alanlarını ve tabloyu yeni bir geçici vaka dizinine kopyalar. Bu örneğin enjektör sözlüğünü yerleştirip ağı ve çözücüyü çalıştırır. Yazdırılan dizindeki `log.sprayFGMFoam` içinde enjeksiyon bittikten sonraki `mass introduced` değerini beklenen toplamla karşılaştır. Bu sayaç enjekte edilen kütledir. Buharlaşma nedeniyle bulutta kalan sıvı kütlesi daha düşük olabilir.
