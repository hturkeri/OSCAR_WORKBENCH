---
name: or-t-termodinamik-far-a-ornek-girdiler-yer
description: "Termodinamik: FAR ve alev sıcaklığı: Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula). Stokiyometrik yakıt/hava oranı, T4'ten toplam FAR, eşdeğerlik oranı ve adyabatik (ayrışmalı ya da ayrışmasız) alev sıcaklığı gerektiğinde kullan."
---

# Termodinamik: FAR ve alev sıcaklığı — Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula)

Mimari: ortak · Grup: tasarim / termo. Aynı konunun diğer parçaları: `or-t-termodinamik-far-a-amac`, `or-t-termodinamik-far-a-girdiler-si`, `or-t-termodinamik-far-a-adimlar`, `or-t-termodinamik-far-a-hangi-sayi-hangi-a`, `or-t-termodinamik-far-a-denetimler`, `or-t-termodinamik-far-a-fiziksel-yon-hatir`.

Girdi: T3 = 700 K, T4 = 1500 K, P3 = 1,2·10⁶ Pa, Jet-A, verim 1.
| Çağrı | Çıktı |
|---|---|
| `stokiyometrik_far()` | FAR_st = 0,068141 |
| `far_hesapla(T4_K=1500, T3_K=700)` | FAR = 0,023195; φ_toplam = 0,3404 |
| `alev_sicakligi(FAR=0.023195, T3_K=700, P3_Pa=1.2e6)` | ayrışmasız 1500,0 K; denge 1497,5 K |
| `alev_sicakligi(FAR=0.068141, T3_K=700, P3_Pa=1.2e6)` | ayrışmasız 2677,5 K; denge 2521,0 K |

Yorum: fakir toplam karışımda iki sıcaklık neredeyse aynıdır; stokiyometride ayrışmalı değer belirgin düşüktür
(iki değer tabloda yan yana gösterilir; farkın sayısını model çıkarma yaparak üretmez. **Yeni araç önerisi:**
`alev_sicakligi` çıktısına `ayrisma_farki_K` alanı eklemek).

### Kaynak ailesi
Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 2; NASA 7 katsayılı polinomlar; element potansiyeli denge yöntemi.
Ayrıntı: `docs/yontemler.md` bölüm 1.
