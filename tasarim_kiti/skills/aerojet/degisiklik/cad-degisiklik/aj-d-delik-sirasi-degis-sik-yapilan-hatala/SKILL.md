---
name: aj-d-delik-sirasi-degis-sik-yapilan-hatala
description: "Delik sırası değişikliği: Sık yapılan hatalar. Liner delik sıralarının (OL*/IL* birincil, ikincil, seyreltme, soğutma) çapını, adedini, eksenel (x) ve çevresel (θ) konumunu MitCad'de ya da çevrimdışı araçlarla güvenle değiştirir, çakışma ve cidar kesimini denetler."
---

# Delik sırası değişikliği — Sık yapılan hatalar

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-delik-sirasi-degis-amac`, `aj-d-delik-sirasi-degis-hangi-yol`, `aj-d-delik-sirasi-degis-adimlar-canli-mitc`, `aj-d-delik-sirasi-degis-adimlar-cevrimdisi`, `aj-d-delik-sirasi-degis-denetimler`, `aj-d-delik-sirasi-degis-ornek-ornektir`.

- Tek turda çok sayıda sırayı değiştirip hangi değişikliğin neyi bozduğunu kaybetmek.
- Çap büyütüp adedi sabit bırakarak köprüyü 1 d altına düşürmek.
- Aynı x'teki OL ve IL sıralarını karıştırmak (dış ve iç duvar ayrı denetlenir).
- `dtheta_adim` yerine `dtheta`'ya 0.5 yazmak (0.5 derece olur, yarım adım değil).
- Var olan revizyon adını vermek (araç reddeder) ya da canlı modelde değiştirip orijinal yola kaydetmek.
- Ters akışlı modelde `delik_kaydir` kullanmak (desteklenmez).
