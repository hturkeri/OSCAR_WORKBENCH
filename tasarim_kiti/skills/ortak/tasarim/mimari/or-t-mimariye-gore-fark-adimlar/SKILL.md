---
name: or-t-mimariye-gore-fark-adimlar
description: "Mimariye göre farklar: Adımlar. Yanma odası düz akışlı annular değilse (ters akışlı annular turboşaft, can, can-annular, mikro turbojet, endüstriyel) boyutlandırma adımlarının nasıl değiştiğini ve hangi araçların geçerli olmadığını öğrenmek için kullan."
---

# Mimariye göre farklar — Adımlar

Mimari: ortak · Grup: tasarim / mimari. Aynı konunun diğer parçaları: `or-t-mimariye-gore-fark-amac`, `or-t-mimariye-gore-fark-arac-kapsami-bugun`, `or-t-mimariye-gore-fark-mimari-basina-fark`, `or-t-mimariye-gore-fark-sik-yapilan-hatala`, `or-t-mimariye-gore-fark-fiziksel-yon-hatir`, `or-t-mimariye-gore-fark-ornek-girdiler-yer`.

1. Mimarinin ve akış yönünün kullanıcı tarafından açıkça söylendiğinden emin ol; söylenmediyse sor.
2. Yukarıdaki kapsam tablosundan hangi araçların geçerli olduğunu belirle ve kullanıcıya bildir.
3. PLF, PF sabiti, D_ref tanımı ve Holdeman sabitini mimariye göre seç; seçimi ve **doğrulanmalı** etiketini yaz.
4. Uçtan uca araç yoksa adım adım araçlarla ilerle (termodinamik → referans alanı → θ → hava dağılımı → Cd →
   swirler → PF) ve eksik kalan sayıları "araç yok" diye listele.
5. Eksik araçları yeni araç önerisi olarak ver: işlev adı, girdiler, çıktılar, eklenecek test.
