---
name: aj-k-sayisal-guvenilirl-fiziksel-sayisal-m
description: "Sayısal güvenilirlik (her analizin ilk adımı): Fiziksel/sayısal mekanizma. Fiziksel kök neden aranmadan önce CFD kaydının oturmuş, kütle ve yakıt dengesi kapanmış ve karşılaştırılabilir olduğunu denetler; geçmezse nedeni sayısal (oturmamis / kapanma) olarak adlandırır."
---

# Sayısal güvenilirlik (her analizin ilk adımı) — Fiziksel/sayısal mekanizma

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-sayisal-guvenilirl-belirti-tanimi-ve`, `aj-k-sayisal-guvenilirl-kanit-tablosu-hang`, `aj-k-sayisal-guvenilirl-ne-yapilir-tasarim`, `aj-k-sayisal-guvenilirl-sik-akil-yurutme-h`, `aj-k-sayisal-guvenilirl-kisa-ornek-ogretic`.

- Kararlı (RANS) çözümde korunum ancak yakınsamada sağlanır; oturmamış alanda delik debileri, basınç ve alev yeri
  iterasyonla değişir.
- Yakıt dengesi kapanmıyorsa Z olduğundan büyüktür: **φ, sıcaklık, PF, EI_CO ve verim birlikte yanlış olur** (h07 uyarısı).
- h09 `yanma_verimi_%` yalnız CO ve yanmamış yakıtı sayar; üst sınırdır.
- h17 metal sıcaklığı korelasyon tahminidir; h15 metal değil duvar gazıdır. Bunlar "güvenilmez" değil "sınırlı" sayılardır.
- Bu CFD modeliyle **hesaplanamayanlar**: NOx, is, akustik/alev titreşimi, damla parçalanması, tek koşudan LBO.
  Bunlar için sayı verme; eğilim söyle ve hesaplanamadığını yaz.
