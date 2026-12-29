---
name: aj-k-cikis-profili-otdf-belirti-tanimi
description: "Çıkış profili: OTDF, RTDF, sıcak paket: Belirti tanımı. Çıkış sıcaklık profili isterleri (OTDF/pattern factor, RTDF, sıcak nokta) sağlanmadığında sıcak paketi geriye izleyerek nedenini (seyreltme nüfuzu, jet arası boşluk, dış/iç dengesizlik, duvar boyunca sıcak gaz, geç yanma) bulur ve tek değişkenl"
---

# Çıkış profili: OTDF, RTDF, sıcak paket — Belirti tanımı

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-cikis-profili-otdf-kanit-tablosu`, `aj-k-cikis-profili-otdf-fiziksel-mekanizma`, `aj-k-cikis-profili-otdf-aday-tasarim-degis`, `aj-k-cikis-profili-otdf-sik-akil-yurutme-h`, `aj-k-cikis-profili-otdf-kisa-ornek-ogretic`.

Önce `sayisal-guvenilirlik`: `h09.güvenilir` hayır ise bu skill uygulanmaz (etiket `kapanma`).
Soğuk koşuda OTDF anlamsızdır.

| Büyüklük | Tanım | Araç → alan | Hedef (proje) |
|---|---|---|---|
| OTDF (pattern factor, PF) | (T_maks − T4) / (T4 − T3) | `tani_ozeti` → `h09.PF`; `sicak_paket` → `OTDF` | ≤ 0.25 |
| RTDF (profil katsayısı) | (en sıcak yarıçap bandı ortalaması − T4) / (T4 − T3) | `h09.profil_katsayısı` | sağlıklı örneklerde ~0.03–0.09; ister türbinden gelir |
| Sıcak nokta yeri | çıkışta yarıçap (r*) ve açı | `sicak_paket` → `gostergeler`, `paket_izi` | — |

OTDF tek noktaya (en sıcak yüz), RTDF çevresel ortalamaya bakar: OTDF kötü/RTDF iyi → yerel sıcak paket;
ikisi de kötü → radyal yığılma (çoğunlukla dış/iç dengesizliği).
