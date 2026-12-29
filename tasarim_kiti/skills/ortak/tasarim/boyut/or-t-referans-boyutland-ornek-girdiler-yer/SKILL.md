---
name: or-t-referans-boyutland-ornek-girdiler-yer
description: "Referans boyutlandırma (A_ref, D_ref, liner alanı, boy): Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula). Yanma odasının referans alanını (basınç kaybı, theta yüklemesi ve referans hız ölçütleriyle), kasa/liner alan paylaşımını ve liner boyunu belir"
---

# Referans boyutlandırma (A_ref, D_ref, liner alanı, boy) — Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula)

Mimari: ortak · Grup: tasarim / boyut. Aynı konunun diğer parçaları: `or-t-referans-boyutland-amac`, `or-t-referans-boyutland-girdiler-si`, `or-t-referans-boyutland-adimlar`, `or-t-referans-boyutland-hangi-sayi-hangi-a`, `or-t-referans-boyutland-denetimler-ve-kabu`, `or-t-referans-boyutland-sik-yapilan-hatala`, `or-t-referans-boyutland-fiziksel-yon-hatir`.

Girdi: ṁ = 5,0 kg/s, T3 = 700 K, P3 = 1,2·10⁶ Pa, toplam kayıp 0,05.
| Çağrı | Çıktı |
|---|---|
| `referans_alani(..., PLF=20)` (annular) | A_ref = 0,026414 m² |
| `referans_alani(..., PLF=37)` (can) | A_ref = 0,035927 m² |
| `theta_parametresi(P3_Pa=1.2e6, A_ref_m2=0.026414, D_ref_m=0.05, T3_K=700, m_hava_kg_s=5.0, phi_pz=1.0)` | θ = 1,9046·10⁸; b = 340,0 |
| `pattern_factor(L_bolu_D=2.5, dPL_bolu_qref=14)` | PF = 0,33513 (A = 0,07) |
| `pattern_factor(L_bolu_D=3.5, dPL_bolu_qref=14)` | PF = 0,25289 |

Yorum: θ alt sınırın üstünde, bu noktada aerodinamik ölçüt yönetir; PF hedefi 0,25 ise L/D = 2,5 yetmez, boy
uzatılmalı ya da liner kaybı artırılmalıdır. D_ref = 0,05 m burada elle verilmiş yer tutucudur; gerçek akışta
`anular_boyutlar` (öneri) ya da `python -m combustor run` verir.

### Kaynak ailesi
Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 4 (boyutlandırma), 5 (θ), 7 (çıkış sıcaklık dağılımı);
Melconian & Modak (1985); Mellor (1990). Sabitler: `combustor/data/correlations.json`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
