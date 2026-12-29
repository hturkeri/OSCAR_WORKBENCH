---
name: tf-t-efuzyon-tbc
description: "Yüksek T3'te soğutma havası soğutma gücünü kaybeder; efüzyon, TBC ve film yarıklarının seçimi."
---

# Turbofan liner soğutması: efüzyon ve TBC

Mimari: turbofan · Grup: tasarim / sogutma.

- T3 arttıkça soğutma havası ile metal limiti arasındaki fark daralır; aynı metal sıcaklığı için daha çok hava gerekir.
- Efüzyon (çok sayıda eğik küçük delik) film yarığına göre daha düzgün koruma ve daha az hava ile çalışır; ağda
  çözmek pahalıdır, CFD'de homojen efüzyon sınır koşulu ile modellenir.
- TBC metal sıcaklığını düşürür, seramik yüzey daha sıcak olur; ömür TBC dökülmesine bağlıdır.
- Soğutma havasını artırmak seyreltme/birincil payını azaltır: PF ve NOx/CO etkisini `sweep` ile göster.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.