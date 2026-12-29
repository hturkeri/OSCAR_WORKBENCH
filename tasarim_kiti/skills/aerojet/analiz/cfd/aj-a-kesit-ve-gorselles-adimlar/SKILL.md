---
name: aj-a-kesit-ve-gorselles-adimlar
description: "Kesitler ve görselleştirme: Adımlar. CFD sonucundan çıkıştan girişe eksenel kesitler, meridyen kesitleri, iki periyodik yüzün karşılaştırması, kesit ve liner resimleri ya da CAD kesiti üretmek ve bunları sayılarla yorumlamak gerektiğinde kullan."
---

# Kesitler ve görselleştirme — Adımlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-kesit-ve-gorselles-amac`, `aj-a-kesit-ve-gorselles-hangi-arac-ne-uret`, `aj-a-kesit-ve-gorselles-kabul-olcutleri`, `aj-a-kesit-ve-gorselles-sonucun-guvenilmez`, `aj-a-kesit-ve-gorselles-sik-hatalar`, `aj-a-kesit-ve-gorselles-ornek-ornek-sayila`.

1. **Çıkıştan girişe yürü.** `cfd_kesitler(kayit, alanlar="T,Ux,Zmean")`. Kesit dizisini çıkıştan başlayarak oku: sorun
   çıkışta görülür, nedeni yukarı akıştadır.
   - `T`: sıcak şerit hangi kesitte ortaya çıkıyor, hangi kesitte kayboluyor?
   - `Ux`: geri akış alanı yüzdesi hangi kesitlerde sıfırdan büyük (CRZ'nin başı ve sonu)?
   - `Zmean`: yakıt nerede karışıyor; maks/ort oranı aşağı akışta 1'e yaklaşıyor mu?
2. **Periyodiklik.** Aynı çıktıda `periyodik_fark`. İki periyodik yüz aynı alanı göstermeli. Fark büyükse: periyodik eşleme
   yanlış, çözüm oturmamış ya da akış sektör sınırında salınıyor (bkz. `yakinsama-ve-guvenilirlik`).
3. **Meridyenler.** Farklı açılardaki x–r kesitleri: swirler ekseni düzlemi ile iki swirler arası düzlem aynı mı? Jetler
   hangi açıda, sıcak şerit hangi açıda?
4. **Orta düzlem resmi.** `ciz(kayit, "kesit")`. Bakılacaklar: geri dolaşım üstte ve altta benzer mi, birincil jetler eksene
   ulaşıyor mu, swirler kanalına sıcak gaz giriyor mu, zengin bölge ve alev nerede.
5. **Geometriyle eşle.** `cad_kesit(tur, onceki)` ile delik ve swirler yerlerini kesitteki olaylarla eşleştir; sac kopukluğu,
   kanat–cidar teması gibi geometri hatalarını da gösterir.
6. **Ek alan gerekiyorsa** `cfd_kesitler` çağrısını başka alanlarla yinele (ör. `alanlar="p,Umag"`), `n` değerini artır.
7. **Sun.** Her resim için: yolu, ne gösterdiği (bir cümle), dayandığı sayılar (kesit x'i ve değer).

### Araçlar
`cfd_kesitler`, `ciz`, `cad_kesit`, `gorseller`, `ozet`, `ui_screenshot`.
