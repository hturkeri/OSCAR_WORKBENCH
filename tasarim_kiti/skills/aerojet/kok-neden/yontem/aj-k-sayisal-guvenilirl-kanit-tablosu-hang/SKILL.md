---
name: aj-k-sayisal-guvenilirl-kanit-tablosu-hang
description: "Sayısal güvenilirlik (her analizin ilk adımı): Kanıt tablosu: hangi bulgu hangi nedeni destekler. Fiziksel kök neden aranmadan önce CFD kaydının oturmuş, kütle ve yakıt dengesi kapanmış ve karşılaştırılabilir olduğunu denetler; geçmezse nedeni sayısal (oturmamis / kapanma) olarak adlandırır."
---

# Sayısal güvenilirlik (her analizin ilk adımı) — Kanıt tablosu: hangi bulgu hangi nedeni destekler

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-sayisal-guvenilirl-belirti-tanimi-ve`, `aj-k-sayisal-guvenilirl-fiziksel-sayisal-m`, `aj-k-sayisal-guvenilirl-ne-yapilir-tasarim`, `aj-k-sayisal-guvenilirl-sik-akil-yurutme-h`, `aj-k-sayisal-guvenilirl-kisa-ornek-ogretic`.

| Bulgu | Desteklediği neden | Etiket |
|---|---|---|
| `oturmuş` hayır, `iterasyon` az, oynama büyük | Koşu erken kesilmiş | `oturmamis` |
| `oturmuş` hayır, iterasyon çok, ardışık kayıtlar gidip geliyor | Akış gerçekten salınımlı; tek anlık kayıt yetmez, zaman ortalaması gerekir | `oturmamis` |
| Kütle kapanıyor, yakıt kapanmıyor | Sorun yalnız karışım kesri (Z) denkleminde: taşınım şeması ya da sprey kaynağı | `kapanma` |
| `çıkan/verilen` > 1 ve kayıttan kayda azalıyor | Başlangıçta biriken yakıt boşalıyor; koşu sürdürülmeli | `kapanma` |
| `çıkan/verilen` > 1 ve azalmıyor | Z denklemi yakıt üretiyor (proje bulgusu: Z taşınımında `bounded` şeması) | `kapanma` |
| `çıkan/verilen` < 1, `buharlaşan_%` düşük ya da parsel kaybı var | Yakıt buharlaşmadan duvara/çıkışa gidiyor; hem sayısal hem fiziksel olabilir | `kapanma` (+ `sprey` önerisi) |
| Kütle de kapanmıyor | Yakınsama ya da ağ sorunu | `oturmamis` |
| `periyodik_fark` büyük | Periyodik sınır/ağ eşleşmesi ya da oturmamışlık | `oturmamis` |
| `karsilastir.uyarilar` dolu | Fark çözücü sürümünden gelebilir | — (yorum yapma) |
