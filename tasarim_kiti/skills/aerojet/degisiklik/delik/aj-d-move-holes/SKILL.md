---
name: aj-d-move-holes
description: "move-holes ile x/θ kaydırma; periyodik adım ve yarım adım kuralı."
---

# AeroJET delik sırası kaydırma

Mimari: aerojet · Grup: degisiklik / delik.

- `move-holes <model> --out <yeni> --row OL3:dx=2` ya da `dtheta_adim=0.5` (yarım adım).
- Adımın tam katı kadar θ kaydırma geometriyi değiştirmez; etkili en büyük kaydırma yarım adımdır.
- Yön ve kapsam belirsizse sor ("öne" akış yönünde mi kubbeye doğru mu, hangi sıralar).

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.