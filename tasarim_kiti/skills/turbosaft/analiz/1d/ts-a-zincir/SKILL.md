---
name: ts-a-zincir
description: "validate → run → reverse-flow → audit sırası ve sonuçların birleştirilmesi."
---

# Turboşaft 1D analiz zinciri

Mimari: turbosaft · Grup: analiz / 1d.

- `run` düz annular liner varsayar; dönüş kanalı etkisini `reverse-flow` ile ayrıca hesapla ve iki sonucu birlikte
  raporla (toplam ΔP, toplam sıcak yüzey, eksenel boy).
- Rölanti ve soğuk gün marşı noktalarında LBO payı ve θ'yı ayrı oku.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.