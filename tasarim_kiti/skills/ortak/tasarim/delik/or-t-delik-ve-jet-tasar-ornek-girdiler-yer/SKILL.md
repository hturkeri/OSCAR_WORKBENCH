---
name: or-t-delik-ve-jet-tasar-ornek-girdiler-yer
description: "Delik ve jet tasarımı: Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula). Liner hava giriş deliklerinin boşaltma katsayısını, toplam alanını, sayısını, çapını, jet nüfuzunu ve karışım aralığını belirlemek ya da mevcut delik sıralarını değerlendirmek g"
---

# Delik ve jet tasarımı — Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula)

Mimari: ortak · Grup: tasarim / delik. Aynı konunun diğer parçaları: `or-t-delik-ve-jet-tasar-amac`, `or-t-delik-ve-jet-tasar-girdiler-si`, `or-t-delik-ve-jet-tasar-adimlar`, `or-t-delik-ve-jet-tasar-hangi-sayi-hangi-a`, `or-t-delik-ve-jet-tasar-denetimler-tipik-d`, `or-t-delik-ve-jet-tasar-sektor-periyodikli`, `or-t-delik-ve-jet-tasar-sik-yapilan-hatala`, `or-t-delik-ve-jet-tasar-fiziksel-yon-hatir`.

| Çağrı | Çıktı |
|---|---|
| `delik_cd(dPL_bolu_q_anulus=20, alfa=0.3)` | K = 21; Cd = 0,60575 |
| `delik_cd(dPL_bolu_q_anulus=4, alfa=0.3)` | K = 5; Cd = 0,54058 |
| `delik_cd(dPL_bolu_q_anulus=20, alfa=0.3, dalmis=true)` | K = 21; Cd = 0,79959 |

Yorum: anülüs hızı yükselince (ΔP_L/q_an 20'den 4'e) Cd düşer; dalmış delik aynı koşulda belirgin daha yüksek Cd
verir. Alan, sayı ve nüfuz için bu örnekte araç çağrısı yapılmamıştır; `python -m combustor run` çıktısından alın.

### Kaynak ailesi
Kaddah (1964); Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 4 (Cd, Norster nüfuz bağıntısı);
Holdeman, Prog. Energy Combust. Sci. 19 (1993). Sabitler: `correlations.json` (`kaddah_cd`, `jet_penetration`,
`holdeman_mixing`).

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
