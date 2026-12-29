---
name: aj-k-sayisal-guvenilirl-sik-akil-yurutme-h
description: "Sayısal güvenilirlik (her analizin ilk adımı): Sık akıl yürütme hataları. Fiziksel kök neden aranmadan önce CFD kaydının oturmuş, kütle ve yakıt dengesi kapanmış ve karşılaştırılabilir olduğunu denetler; geçmezse nedeni sayısal (oturmamis / kapanma) olarak adlandırır."
---

# Sayısal güvenilirlik (her analizin ilk adımı) — Sık akıl yürütme hataları

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-sayisal-guvenilirl-belirti-tanimi-ve`, `aj-k-sayisal-guvenilirl-kanit-tablosu-hang`, `aj-k-sayisal-guvenilirl-fiziksel-sayisal-m`, `aj-k-sayisal-guvenilirl-ne-yapilir-tasarim`, `aj-k-sayisal-guvenilirl-kisa-ornek-ogretic`.

- "OTDF 0.32, delikleri değiştireyim" — önce `yakıt_kapanması`.
- Kalıntı düşük diye oturmuş saymak; izlenen büyüklük (giriş basıncı, debi) hâlâ oynuyor olabilir.
- Tek anlık kayıttan "alev kalıcı tutunuyor" demek; kalıcılık iki kayıt arasındaki değişimle görülür.
- Kapanmayan kayıttaki φ'yi "birincil bölge zengin" diye yorumlamak.
- Soğuk koşuda h16/h09 aramak; soğuk koşuda yalnız h13 ve debi toplamı kapıdır.
- Güvenilmez kayıtta bile **kullanılabilir** olanları atmak: soğuk akış büyüklükleri (paylar, C_d, kayıp, swirl)
  kütle dengesi kapanıyorsa kullanılabilir; bunu açıkça ayır.
