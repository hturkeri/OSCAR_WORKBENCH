---
name: kural
description: Bir Aerojet turunun STEP dosyasını zorunlu tasarım kurallarına göre ölçer (kubbe 1 mm, birincil delik uzaklığı, 45° köşe duvarı, göbek r 4,6 mm). CAD değişince ya da "kurallara uyuyor mu" diye sorulunca kullan.
argument-hint: "<tur no>"
---
# /kural

`py -3.11 komut\kural_denetle.py $ARGUMENTS` (yaklaşık 10 saniye). Tur numarası yoksa en son çizilen turu al.

- Çıkış kodu 0: ölçülen kuralların hepsi uygun. 2: uymayan ya da ölçülemeyen var; bu tur ağa gitmez.
- Beşinci kuralı (tek parça swirler, bilezik yok) betik ölçmez. Kesit resmine bakarak denetle ve gözle bakıldığını söyle.
- Kuralı, ölçülen değeri ve sınırı yan yana yaz. Uymuyorsa hangi ölçünün ne kadar değişmesi gerektiğini söyle.
- Sınırlar `komut\kurallar.json` içindedir; kullanıcı istemeden değiştirme.
