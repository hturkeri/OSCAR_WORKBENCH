---
name: or-t-performans-ve-emis-ornek-girdiler-yer
description: "Performans ve emisyon: Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula). Boyutlandırılmış ya da mevcut bir yanma odasının yanma verimini, theta yüklemesini, fakir sönme payını, tutuşmasını, çıkış sıcaklık dağılımını (PF/OTDF) ve NOx/CO eğilimlerini b"
---

# Performans ve emisyon — Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula)

Mimari: ortak · Grup: tasarim / performans. Aynı konunun diğer parçaları: `or-t-performans-ve-emis-amac`, `or-t-performans-ve-emis-girdiler-si`, `or-t-performans-ve-emis-tanimlar`, `or-t-performans-ve-emis-adimlar`, `or-t-performans-ve-emis-hangi-sayi-hangi-a`, `or-t-performans-ve-emis-sorun-donus-adimi`, `or-t-performans-ve-emis-denetimler`, `or-t-performans-ve-emis-korelasyon-gecerli`, `or-t-performans-ve-emis-sik-yapilan-hatala`, `or-t-performans-ve-emis-fiziksel-yon-hatir`.

| Çağrı | Çıktı |
|---|---|
| `pattern_factor(L_bolu_D=2.5, dPL_bolu_qref=14)` | PF = 0,33513 |
| `pattern_factor(L_bolu_D=3.5, dPL_bolu_qref=14)` | PF = 0,25289 |

Yorum: liner boyu uzadıkça PF düşer; 0,25 hedefi için bu örnekte L/D = 3,5 bile sınırın hemen üstündedir, liner
basınç düşümü ya da boy bir miktar daha artırılmalıdır. Diğer performans sayıları için bu örnekte araç çağrısı
yapılmamıştır; `python -m combustor run requirements/ornek_annular_turbofan.json -o runs/ornek` çıktısından okuyun.

### Kaynak ailesi
Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 5 (verim, kararlılık, tutuşma), 7 (çıkış sıcaklık dağılımı),
9 (emisyon); Lefebvre (1984); Ballal & Lefebvre (1980); Mellor (1990). Sabitler: `correlations.json`
(`nox_*`, `co_lefebvre`, `uhc_lefebvre`, `lbo`, `pattern_factor`).

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
