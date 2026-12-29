---
name: aj-a-cikis-profili-otdf-ornek-ornek-sayila
description: "Çıkış profili: OTDF, RTDF: Örnek (ÖRNEK: sayılar uydurmadır). Yanma odası çıkışındaki sıcaklık dağılımını (T4, T_maks, OTDF/pattern factor, RTDF/profil katsayısı) ölçmek, isterle karşılaştırmak ve sıcak noktanın nereden geldiğini bulmak gerektiğinde kullan."
---

# Çıkış profili: OTDF, RTDF — Örnek (ÖRNEK: sayılar uydurmadır)

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cikis-profili-otdf-amac`, `aj-a-cikis-profili-otdf-tanimlar-referans`, `aj-a-cikis-profili-otdf-adimlar`, `aj-a-cikis-profili-otdf-kabul-olcutleri`, `aj-a-cikis-profili-otdf-sonucun-guvenilmez`, `aj-a-cikis-profili-otdf-sik-hatalar`, `aj-a-cikis-profili-otdf-fizik-hatirlatmasi`.

`ozet("Tur 20 ortalama", "h09")` → T4 1180 K, T_maks 1495 K, PF 0,44, profil katsayısı 0,12, yakıt kapanması 1,02,
güvenilir: true.
`sicak_paket("Tur 20 ortalama")` → zengin_paket 1,25; seyreltme dilimlerinde r* 0,48; jet_arasi 0,41; çıkış r* 0,52.
Yanıt: "Kayıt güvenilir. OTDF 0,44, hedefin (0,25) üstünde; RTDF 0,12. Sıcak paket kanal ortasından ve seyreltme jetlerinin
arasındaki açıdan geçiyor, ortalamadan %25 fazla yakıt taşıyor. Göstergeler jetlerin merkeze ulaşmadığını ve jetler arası
boşluğu işaret ediyor. Kanıt: h10 seyreltme nüfuzu/kanal 0,30. Resimler: …/T_eksenel.png. Tasarım değişikliği için kök
neden analizine aktarıyorum."
