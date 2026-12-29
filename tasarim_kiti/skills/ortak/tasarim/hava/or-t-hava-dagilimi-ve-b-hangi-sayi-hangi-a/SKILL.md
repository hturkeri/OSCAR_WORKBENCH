---
name: or-t-hava-dagilimi-ve-b-hangi-sayi-hangi-a
description: "Hava dağılımı ve bölgeler: Hangi sayı hangi araçtan. Toplam havayı birincil, ikincil, seyreltme bölgelerine ve soğutmaya paylaştırmak, bölge eşdeğerlik oranı hedeflerini ve kubbe/swirler payını seçmek gerektiğinde kullan."
---

# Hava dağılımı ve bölgeler — Hangi sayı hangi araçtan

Mimari: ortak · Grup: tasarim / hava. Aynı konunun diğer parçaları: `or-t-hava-dagilimi-ve-b-amac`, `or-t-hava-dagilimi-ve-b-girdiler-si`, `or-t-hava-dagilimi-ve-b-adimlar`, `or-t-hava-dagilimi-ve-b-denetimler-tipik-d`, `or-t-hava-dagilimi-ve-b-fiziksel-yon-hatir`, `or-t-hava-dagilimi-ve-b-ornek-girdiler-yer`.

| Sayı | Araç |
|---|---|
| f_pz, f_dome_swirler, f_primary_jets, f_sz, f_dz, f_cool | `hava_dagilimi` → `sizing.air_split` |
| Tasarım dışı noktalarda φ_pz | `python -m combustor run` (`tasarim.json: performans`) |
| Mevcut geometride gerçek dağılım (delik alanlarından) | `python -m combustor analyze` / `aerojet_ister_analiz` → `aero/network.py` |
| Tek nokta için bölge φ değeri | **yeni araç önerisi:** `bolge_phi(FAR_nokta, f_kumulatif)` |
| Bölge debileri (kesir × toplam debi) | **yeni araç önerisi:** `bolge_debileri(m_hava_kg_s, kesirler)` |
| Bölge sıcaklıkları | `alev_sicakligi` (bölge FAR'ı araçtan gelmeli; yukarıdaki öneri) |

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
