---
name: aj-k-birincil-bolge-ve-belirti-tanimi
description: "Birincil bölge (PZ) karışım oranı ve hava dağılımı: Belirti tanımı. Swirler payı, birincil bölge karışım oranı (φ) ya da bölgelere hava dağılımı hedefte olmadığında nedenini (swirler etkin alanı, birincil jetlerin geri dönen payı, dış/iç dengesizliği, kubbe akışı) bulur ve alan ya da kanat açısı düz"
---

# Birincil bölge (PZ) karışım oranı ve hava dağılımı — Belirti tanımı

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-birincil-bolge-ve-altin-kural-yon`, `aj-k-birincil-bolge-ve-kanit-tablosu`, `aj-k-birincil-bolge-ve-fiziksel-mekanizma`, `aj-k-birincil-bolge-ve-aday-tasarim-degis`, `aj-k-birincil-bolge-ve-sik-akil-yurutme-h`, `aj-k-birincil-bolge-ve-kisa-ornek-ogretic`.

| Büyüklük | Araç → alan | Hedef (proje) |
|---|---|---|
| Swirler payı | `tani_ozeti` → `h01.swirler_payı_%`; `hava_dagilimi` → `gruplar` | %22–27 (`kurallar` → `hedef`) |
| Bölge payları | `h01.birincil_payı_%`, `ikincil_payı_%`, `seyreltme_payı_%`, `son_payı_%` | tasarım dağılımı |
| PZ φ (karışım oranı) | `hava_dagilimi` → `bolgeler[PZ].fi`; `h07.fi_x0-30_kütle_ort`; 1D `aerojet_ister_analiz` → `phi_pz` | sağlıklı ~0.9–1.2 (tam güç) |
| PZ gazının kaynağı | `hava_dagilimi` → `bolgeler[PZ].kaynak_%` | — |
| Sıranın PZ'ye geri dönen payı | `hava_dagilimi` → `gruplar[..]` son sütun | — |
| Swirl sayısı | `h03.S_x-2`, `h03.S_geometrik`; `hava_dagilimi` → `swirl.kesitler` | ~0.6–0.85 |

`hava_dagilimi` sütunları: `gruplar: [ad, tip, adet, x_mm, d_eşdeğer_mm, debi_g_s, pay_%, PZ'ye_geri_dönen_%]`
(ad: D = dış sıra, I = iç sıra, Y = yarık, S = soğutma). Geometri değişse de çalışır; ölçülmemiş yeni vaka için
`vaka="MCFD-.."` verilir.
