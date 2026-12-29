---
name: aj-k-karisim-ve-jet-nuf-belirti-tanimi
description: "Jet nüfuzu, delik akış katsayısı (C_d) ve karışım: Belirti tanımı. Delik jetleri yeterince ya da aşırı nüfuz ettiğinde, bir sıradan beklenenden az hava geçtiğinde (düşük C_d) ya da karışım zayıf kaldığında nedenini momentum akısı oranı, delik çapı/sayısı, anülüs akışı ve liner basınç düşümü kanıtlar"
---

# Jet nüfuzu, delik akış katsayısı (C_d) ve karışım — Belirti tanımı

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-karisim-ve-jet-nuf-kanit-tablosu`, `aj-k-karisim-ve-jet-nuf-fiziksel-mekanizma`, `aj-k-karisim-ve-jet-nuf-aday-tasarim-degis`, `aj-k-karisim-ve-jet-nuf-sik-akil-yurutme-h`, `aj-k-karisim-ve-jet-nuf-kisa-ornek-ogretic`.

Önce `sayisal-guvenilirlik`. Bu skill çoğunlukla başka bir belirtinin (OTDF, CO, liner sıcak noktası, PZ φ)
*alt nedeni* için açılır.

| Büyüklük | Tanım | Araç → alan | Sağlıklı aralık (proje) |
|---|---|---|---|
| Nüfuz / kanal yüksekliği | ölçülen nüfuz / kanal yüksekliği | `tani_ozeti` → `delik_siralari[].nüfuz/kanal` | ~0.35–0.55 |
| Momentum akısı oranı J | (ρU²)_jet / (ρU²)_ana akış | `ozet(kayit,"h10")` | sıraya göre |
| Holdeman C | (S/H)·√J | `ozet(kayit,"h10")` | karşılıklı sıralar ≈ 1.25; tek taraf ≈ 2.5; kaydırılmış karşılıklı ≈ 5 |
| Delik akış katsayısı | ṁ / (A·√(2ρΔp)) | `delik_siralari[].Cd` | ~0.55–0.75 |
| Sıra payı | sıra debisi / giriş debisi | `delik_siralari[].pay_%` | tasarım dağılımı |
| Karışmamışlık | kesitte std(Z)/ort(Z) | `h07.kesit_karışmamışlığı_x100` | düşük |
