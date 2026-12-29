---
name: tf-t-aero-theta
description: "Yüksek P3'te boyutu aerodinamik ölçüt, irtifa/rölantide θ ölçütü belirler; ikisi birlikte denetlenir."
---

# Turbofan boyutlandırma: aerodinamik ve θ ölçütü

Mimari: turbofan · Grup: tasarim / boyut.

- `run` hem aerodinamik A_ref'i (ΔP/q_ref, ΔP/P3) hem θ yükleme ölçütünü her noktada hesaplar ve büyük olanı seçer.
- Kalkışta P3 yüksek, kimyasal hızlar yüksektir: boyutu çoğunlukla aerodinamik ölçüt belirler.
- Yüksek irtifa düşük güç noktasında P3 ve T3 düşer, θ düşer: verim ve LBO için boyutu θ belirleyebilir.
- Sonucu yorumlarken hangi noktanın ve hangi ölçütün belirleyici olduğunu `tasarim.json` içinden oku.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.