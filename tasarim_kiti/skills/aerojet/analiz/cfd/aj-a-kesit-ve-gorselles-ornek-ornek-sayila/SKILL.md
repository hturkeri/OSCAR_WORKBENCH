---
name: aj-a-kesit-ve-gorselles-ornek-ornek-sayila
description: "Kesitler ve görselleştirme: Örnek (ÖRNEK: sayılar uydurmadır). CFD sonucundan çıkıştan girişe eksenel kesitler, meridyen kesitleri, iki periyodik yüzün karşılaştırması, kesit ve liner resimleri ya da CAD kesiti üretmek ve bunları sayılarla yorumlamak gerektiğinde kullan."
---

# Kesitler ve görselleştirme — Örnek (ÖRNEK: sayılar uydurmadır)

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-kesit-ve-gorselles-amac`, `aj-a-kesit-ve-gorselles-hangi-arac-ne-uret`, `aj-a-kesit-ve-gorselles-adimlar`, `aj-a-kesit-ve-gorselles-kabul-olcutleri`, `aj-a-kesit-ve-gorselles-sonucun-guvenilmez`, `aj-a-kesit-ve-gorselles-sik-hatalar`.

`cfd_kesitler(vaka="MCFD-23", alanlar="T,Ux", n=8)` → T eksenel (çıkıştan girişe): [110 mm: ort 1180, maks 1490],
[95: 1230, 1720], [80: 1300, 1980], [65: 1420, 2150], … ; Ux geri akış alanı: x = 20 mm'de %18, x = 35 mm'de %4,
x = 50 mm'de %0; periyodik fark T: 6 K.
Yanıt: "Periyodik yüzler arasındaki sıcaklık farkı 6 K, periyodiklik sağlanıyor. Geri akış x = 35–50 mm arasında
kapanıyor. En yüksek sıcaklık çıkışa doğru 2150 K'den 1490 K'e düşüyor, ama çıkışta ortalamanın 310 K üstünde kalıyor:
sıcak şerit seyreltmeden sonra da sürüyor. Resimler: …/T_eksenel.png, …/T_periyodik.png, …/T_meridyen.png."
