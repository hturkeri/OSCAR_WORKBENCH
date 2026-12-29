---
name: tf-a-yuksek-basinc
description: "Yüksek basınçlı odada CFD kurulumunda dikkat: FGM tablosu basıncı, ışınım, efüzyon modellemesi."
---

# Turbofan CFD özellikleri

Mimari: turbofan · Grup: analiz / cfd.

- FGM tablosu çalışma basıncı ve T3 için üretilmiş olmalı; başka basınçta tablo kullanılamaz.
- Yüksek basınçta gaz ışınımı (is, CO2/H2O) liner ısı yükünde büyük paydır: CHT'de ışınım modeli zorunlu.
- Efüzyon delikleri çözülmez, homojen sınır koşulu ile modellenir; debiler 1D'den verilir.
- Sıra: soğuk akış → reaksiyonlu → CHT. Ağ bağımsızlığı en az üç seviye.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.