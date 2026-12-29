---
name: tf-t-isterler
description: "Turbofan çekirdeği için ister dosyasında hangi alanların zorunlu olduğunu ve hangi noktaların kritik olduğunu söyler."
---

# Turbofan yanma odası isterleri

Mimari: turbofan · Grup: tasarim / isterler.

- Zorunlu: kalkış (tasarım) noktası P3, T3, hava debisi, T4 ya da FAR; ΔP3-4/P3 ve difüzör kaybı; zarf (kompresör çıkışı,
  türbin girişi yarıçapları, boy); malzeme ve metal sıcaklık limiti; PF/OTDF ve RTDF hedefi.
- Tasarım dışı noktalar en az: tırmanış, seyir, yaklaşma, rölanti, yüksek irtifa düşük güç (θ ve LBO için kritik),
  yeniden ateşleme zarfı. LTO çevrimi noktaları (kalkış, tırmanış, yaklaşma, rölanti) emisyon isterini tanımlar.
- Emisyon isteri Dp/Foo (g/kN) biçimindedir; EI (g/kg) ve ppm ayrı büyüklüklerdir, dönüşüm ayrı hesaptır.
- Örnek ister: `requirements/ornek_annular_turbofan.json`. Önce `validate`, sonra `run`.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.