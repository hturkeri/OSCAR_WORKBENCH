---
name: ts-a-donus-kanali
description: "Dönüş kanalının CFD'de modellenmesi, ağ ve çıkış profili denetimi."
---

# Turboşaft CFD: dönüş kanalı

Mimari: turbosaft · Grup: analiz / cfd.

- Dönüş kanalı sektör modelinin içinde olmalı; çıkış düzlemi türbin girişi olmalıdır (dönüş öncesi değil).
- Dönüşte ayrılma: iç duvar boyunca eksenel hız konturu ve geri akış; ağda iç duvar BL'si ve eğrilik çözünürlüğü.
- RTDF dönüş kanalından sonra ölçülür; dönüş radyal profili değiştirir.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.