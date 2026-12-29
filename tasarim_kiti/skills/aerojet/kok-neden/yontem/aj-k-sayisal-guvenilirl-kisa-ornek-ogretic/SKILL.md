---
name: aj-k-sayisal-guvenilirl-kisa-ornek-ogretic
description: "Sayısal güvenilirlik (her analizin ilk adımı): Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir). Fiziksel kök neden aranmadan önce CFD kaydının oturmuş, kütle ve yakıt dengesi kapanmış ve karşılaştırılabilir olduğunu denetler; geçmezse nedeni sayısal (oturmamis / kapanma) olarak adlandırır."
---

# Sayısal güvenilirlik (her analizin ilk adımı) — Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir)

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-sayisal-guvenilirl-belirti-tanimi-ve`, `aj-k-sayisal-guvenilirl-kanit-tablosu-hang`, `aj-k-sayisal-guvenilirl-fiziksel-sayisal-m`, `aj-k-sayisal-guvenilirl-ne-yapilir-tasarim`, `aj-k-sayisal-guvenilirl-sik-akil-yurutme-h`.

> Soru: "Ö-08'de OTDF 0.33; seyreltme deliklerini büyüteyim mi?"
> `tani_ozeti("Ö-08")` → h13 `oturmuş` evet, `kütle_farkı_%` 0.02; h16 `çıkan/verilen` 1.52, `kapanıyor` hayır;
> h09 `güvenilir` hayır.
> Yorum: kütle kapanıyor, yakıt kapanmıyor → sorun Z denkleminde. PF, EI_CO, verim ve φ kullanılamaz.
> Kök neden: `kapanma`. Öneri: geometriyi değiştirme; sonraki kayıtlarda `çıkan/verilen` eğilimine bak
> (azalıyorsa koşuyu sürdür, azalmıyorsa Z taşınım şemasını denetle).
> Doğrulama: `yakıt_kapanması` 0.9–1.1; ondan sonra OTDF'ye bakılır.
> Kullanılabilir kalanlar: h01 payları ve h02 kaybı (kütle dengesi kapalı).
