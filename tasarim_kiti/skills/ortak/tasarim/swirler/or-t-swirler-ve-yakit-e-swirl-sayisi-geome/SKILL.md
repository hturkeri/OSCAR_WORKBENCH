---
name: or-t-swirler-ve-yakit-e-swirl-sayisi-geome
description: "Swirler ve yakıt enjeksiyonu: Swirl sayısı: geometrik ve CFD tanımı <!-- kit-ek-2026-12 -->. Swirler boyutu ve swirl sayısını, enjektör sayısını ve yakıt enjektörü türünü (basınçlı, hava üflemeli, buharlaştırıcı, savurmalı) seçmek ve boyutlandırmak gerektiğinde kullan."
---

# Swirler ve yakıt enjeksiyonu — Swirl sayısı: geometrik ve CFD tanımı <!-- kit-ek-2026-12 -->

Mimari: ortak · Grup: tasarim / swirler. Aynı konunun diğer parçaları: `or-t-swirler-ve-yakit-e-amac`, `or-t-swirler-ve-yakit-e-girdiler-si`, `or-t-swirler-ve-yakit-e-adimlar`, `or-t-swirler-ve-yakit-e-hangi-sayi-hangi-a`, `or-t-swirler-ve-yakit-e-denetimler-tipik-d`, `or-t-swirler-ve-yakit-e-sik-yapilan-hatala`, `or-t-swirler-ve-yakit-e-fiziksel-yon-hatir`, `or-t-swirler-ve-yakit-e-ornek-girdiler-yer`.

- Geometrik S, kanatların akışı tam çevirdiği idealleştirmeyle bulunur (araçtan al). CFD'de S = G_θ / (R·G_x),
  G_θ = ∫ρ·u_x·u_θ·r dA, G_x = ∫(ρ·u_x² + (p − p_ref)) dA. Basınç teriminin dahil olup olmadığını ve R olarak hangi
  yarıçapın alındığını yaz.
- İki değer farklı tanımlardır; biri "yanlış" değildir. Kıyas için swirler çıkış düzleminde, aynı R ve aynı tanımla
  integral alınır. Aşağı akıştaki düzlemde jet genişlemesi, geri akış ve liner jetleri integrale girer; S düşer.
- Fark nedenleri: akışın kanat açısını tam izlememesi (sapma, ayrılma, kanat sayısı), kanat kalınlığı blokajı,
  düzlem konumu, basınç terimi, R seçimi.
- CRZ için S ≳ 0,6 tipik eşiktir (doğrulanmalı); karar eksenel hız konturu ve geri akış debisiyle doğrudan verilir.
