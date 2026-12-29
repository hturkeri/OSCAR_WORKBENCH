---
name: aj-k-sayisal-guvenilirl-belirti-tanimi-ve
description: "Sayısal güvenilirlik (her analizin ilk adımı): Belirti tanımı ve eşikler. Fiziksel kök neden aranmadan önce CFD kaydının oturmuş, kütle ve yakıt dengesi kapanmış ve karşılaştırılabilir olduğunu denetler; geçmezse nedeni sayısal (oturmamis / kapanma) olarak adlandırır."
---

# Sayısal güvenilirlik (her analizin ilk adımı) — Belirti tanımı ve eşikler

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-sayisal-guvenilirl-kanit-tablosu-hang`, `aj-k-sayisal-guvenilirl-fiziksel-sayisal-m`, `aj-k-sayisal-guvenilirl-ne-yapilir-tasarim`, `aj-k-sayisal-guvenilirl-sik-akil-yurutme-h`, `aj-k-sayisal-guvenilirl-kisa-ornek-ogretic`.

Güvenilmez bir sayıya göre tasarım değiştirmek bir turu boşa harcar ve yanlış nedensellik öğretir. Bu skill
`kok-neden-yontemi` içindeki "güvenilirlik kapısı"nın ayrıntısıdır.

Eşikler proje seçimidir; `kurallar` ve h13/h09 hesap tanımlarından gelir.

| Denetim | Araç → alan | Geçer |
|---|---|---|
| Çözüm oturmuş mu | `tani_ozeti` → `h13.oturmuş` | evet |
| Giriş basıncı oynaması (son 200 iterasyon) | `h13.basınç_oynaması_%` | ≤ 2 |
| Kütle dengesi (giriş + yakıt − çıkış) | `h13.kütle_farkı_%` | mutlak değer ≤ 0.5 |
| Yakıt dengesi (yalnız reaktif) | `h16.kapanıyor`, `h16.çıkan/verilen` | evet; 1'e yakın |
| Çıkış büyüklükleri kullanılabilir mi | `h09.güvenilir`, `h09.yakıt_kapanması` | evet; 0.9–1.1 |
| Açıklık debileri toplamı | `ozet(kayit, "h01")` → `giriş_g_s`, `açıklık_toplamı_g_s` | birbirine eşit |
| Hava kaynağı kapanması | `ozet(kayit, "h14")` | toplam %100 |
| Periyodiklik | `cfd_kesitler` → `<alan>.periyodik_fark` | küçük |
| Sprey kaybı | `ozet(kayit, "h08")` → `parsel_kaybı_%`, `buharlaşan_%` | kayıp küçük |
| İki kayıt aynı çözücüden mi | `karsilastir` → `uyarilar` | boş |
| Ağ kalitesi | `kurallar` → `hedef.non_ortho`, `hedef.skewness`; `ozet(kayit, "h13")` y+ | sınırlar içinde |
