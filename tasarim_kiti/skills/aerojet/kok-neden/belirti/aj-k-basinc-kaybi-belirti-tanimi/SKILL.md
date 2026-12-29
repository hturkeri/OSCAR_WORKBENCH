---
name: aj-k-basinc-kaybi-belirti-tanimi
description: "Basınç kaybı: yüksek ya da düşük: Belirti tanımı. Yanma odası basınç kaybı hedefin üstünde ya da liner basınç düşümü gereğinden düşük çıktığında kaybın nerede oluştuğunu (toplam etkin alan, düşük C_d'li sıra, swirler, yanma kaynaklı kayıp) ayırır ve alan değişikliğini kayıp–nüfuz ödünleşimiyle öneri"
---

# Basınç kaybı: yüksek ya da düşük — Belirti tanımı

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-basinc-kaybi-kanit-tablosu`, `aj-k-basinc-kaybi-fiziksel-mekanizma`, `aj-k-basinc-kaybi-aday-tasarim-degis`, `aj-k-basinc-kaybi-sik-akil-yurutme-h`, `aj-k-basinc-kaybi-kisa-ornek-ogretic`.

Önce `sayisal-guvenilirlik` (özellikle `h13.basınç_oynaması_%`: oynayan basınçla kayıp tartışılmaz).

| Büyüklük | Tanım | Araç → alan | Hedef (proje) |
|---|---|---|---|
| Statik kayıp | 100·(p_giriş − p_çıkış)/p_giriş | `tani_ozeti` → `h02.statik_kayıp_%` | soğuk akışta ≤ 5 (`kurallar` → `hedef.statik_kayip_soguk_%`) |
| Toplam kayıp | toplam basınçla, debi ağırlıklı | `h02.toplam_kayıp_%` | ister (ΔP34/P3) |
| Liner basınç düşümü | alev tüpünün iki yanı arası | `h02.liner_dp_%` | sağlıklı örneklerde ~3–4 |
| 1D | `aerojet_ister_analiz` → `dPL_P3`, `hedef_dPL_P3` | — | hedefe eşit |

Kayıp **iki yönde** arızadır: yüksekse çevrim verimi düşer; düşükse jetler güçsüz kalır.
Soğuk ve reaktif kayıtların kaybı aynı değildir; karşılaştırmayı aynı tipte yap.
