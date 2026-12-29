---
name: or-t-hava-dagilimi-ve-b-ornek-girdiler-yer
description: "Hava dağılımı ve bölgeler: Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula). Toplam havayı birincil, ikincil, seyreltme bölgelerine ve soğutmaya paylaştırmak, bölge eşdeğerlik oranı hedeflerini ve kubbe/swirler payını seçmek gerektiğinde kullan."
---

# Hava dağılımı ve bölgeler — Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula)

Mimari: ortak · Grup: tasarim / hava. Aynı konunun diğer parçaları: `or-t-hava-dagilimi-ve-b-amac`, `or-t-hava-dagilimi-ve-b-girdiler-si`, `or-t-hava-dagilimi-ve-b-adimlar`, `or-t-hava-dagilimi-ve-b-hangi-sayi-hangi-a`, `or-t-hava-dagilimi-ve-b-denetimler-tipik-d`, `or-t-hava-dagilimi-ve-b-fiziksel-yon-hatir`.

FAR = 0,023195 (T3 = 700 K, T4 = 1500 K), soğutma kesri 0,25.
| Çağrı | f_pz | swirler/kubbe | birincil jet | f_sz | f_dz |
|---|---|---|---|---|---|
| `hava_dagilimi(FAR=0.023195, phi_birincil=1.0, phi_ikincil=0.8, f_sogutma=0.25)` | 0,3404 | 0,1702 | 0,1702 | 0,0851 | 0,3245 |
| `hava_dagilimi(FAR=0.023195, phi_birincil=0.8, phi_ikincil=0.6, f_sogutma=0.25)` | 0,4255 | 0,2128 | 0,2128 | 0,1418 | 0,1827 |

Yorum: birincil bölge fakirleştirilince seyreltmeye kalan hava belirgin azalır.

### Kaynak ailesi
Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 4 ve 9; Mellor (1990); Melconian & Modak (1985).
