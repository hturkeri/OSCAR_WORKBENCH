---
name: aj-a-kesit-ve-gorselles-hangi-arac-ne-uret
description: "Kesitler ve görselleştirme: Hangi araç ne üretir. CFD sonucundan çıkıştan girişe eksenel kesitler, meridyen kesitleri, iki periyodik yüzün karşılaştırması, kesit ve liner resimleri ya da CAD kesiti üretmek ve bunları sayılarla yorumlamak gerektiğinde kullan."
---

# Kesitler ve görselleştirme — Hangi araç ne üretir

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-kesit-ve-gorselles-amac`, `aj-a-kesit-ve-gorselles-adimlar`, `aj-a-kesit-ve-gorselles-kabul-olcutleri`, `aj-a-kesit-ve-gorselles-sonucun-guvenilmez`, `aj-a-kesit-ve-gorselles-sik-hatalar`, `aj-a-kesit-ve-gorselles-ornek-ornek-sayila`.

| Araç | Üretilen | Dönen sayılar |
|---|---|---|
| `cfd_kesitler(kayit ya da vaka, alanlar, n, aci)` | Çıkıştan girişe n eksenel kesit; iki periyodik yüz ve farkları; aradaki meridyen kesitleri | Her kesitte x, ort, min, maks (Ux için geri akış alanı %); periyodik fark; çıkış T4/OTDF |
| `ciz(kayit, "kesit")` | Hız, sıcaklık, φ orta düzlem kesiti | S, geri akış, alev kararı, PZ φ, T4, PF, güvenilir |
| `ciz(kayit, "liner")`, `"liner_3b"`, `"tbc"`, `"liner_fark"` | Liner metal sıcaklığı resimleri | En yüksek/ortalama sıcaklık, yer, fark |
| `cad_kesit(tur, onceki)` | STEP'ten orta düzlem CAD kesiti (önceki turla üst üste) | Resim yolu |
| `gorseller(kayit)` | Hazır resimlerin listesi | Yollar |
| `ui_screenshot` | MiHAD CFD penceresinin o anki görüntüsü (kalıntı grafiği, kontur) | Resim |

`cfd_kesitler` geometriden bağımsızdır: motor eksenini periyodik yamalardan, kesit yerlerini giriş ve çıkış yamalarından
bulur. Geometri değiştiğinde de çalışır.
