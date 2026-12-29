---
name: or-t-delik-ve-jet-tasar-adimlar
description: "Delik ve jet tasarımı: Adımlar. Liner hava giriş deliklerinin boşaltma katsayısını, toplam alanını, sayısını, çapını, jet nüfuzunu ve karışım aralığını belirlemek ya da mevcut delik sıralarını değerlendirmek gerektiğinde kullan."
---

# Delik ve jet tasarımı — Adımlar

Mimari: ortak · Grup: tasarim / delik. Aynı konunun diğer parçaları: `or-t-delik-ve-jet-tasar-amac`, `or-t-delik-ve-jet-tasar-girdiler-si`, `or-t-delik-ve-jet-tasar-hangi-sayi-hangi-a`, `or-t-delik-ve-jet-tasar-denetimler-tipik-d`, `or-t-delik-ve-jet-tasar-sektor-periyodikli`, `or-t-delik-ve-jet-tasar-sik-yapilan-hatala`, `or-t-delik-ve-jet-tasar-fiziksel-yon-hatir`, `or-t-delik-ve-jet-tasar-ornek-girdiler-yer`.

1. **Boşaltma katsayısı:** `delik_cd(dPL_bolu_q_anulus, alfa, dalmis)`.
   Kaddah bağıntısı: K = 1 + ΔP_L/q_an; Cd = 1,25·(K−1)/√(4K² − K(2−α)²). Dalmış delikte katsayı 1,65.
2. **Geometrik alan:** A = ṁ_sıra / (Cd·√(2·ρ3·ΔP_L)).
3. **Momentum akısı oranı:** J = ρ_jet·U_jet² / (ρ_gaz·U_gaz²).
4. **Delik sayısı:**
   - Birincil sıra: enjektör sayısının tam katı; karşılıklı jetler orta düzleme ulaşacak şekilde
     (kodda hedef Y_max/(H/2) ≈ 1, `primary_penetration_target`).
   - İkincil ve seyreltme: Holdeman aralığı S/H = C/√J; tek taraflı giriş için C ≈ 2,5, karşılıklı hizalı için ≈ 1,25.
     Sayı yine enjektör sayısının katına yuvarlanır (sektör simetrisi).
5. **Çap:** alan ve sayıdan. **Jet çapı** d_j = d·√Cd.
6. **Nüfuz:** Y_max = 1,15·d_j·√J·sin(θ) (Norster). Hedefle karşılaştır.
7. İmalat denetimi: en küçük delik çapı, delikler arası köprü, delik–büküm mesafesi
   (`.claude/skills/yanma-cad-kurallari`).
8. Mevcut bir geometri varsa sentez yerine analiz kullan (aşağıdaki tablo).
