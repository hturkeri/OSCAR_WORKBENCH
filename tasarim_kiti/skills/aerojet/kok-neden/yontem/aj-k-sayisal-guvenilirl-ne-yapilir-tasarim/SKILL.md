---
name: aj-k-sayisal-guvenilirl-ne-yapilir-tasarim
description: "Sayısal güvenilirlik (her analizin ilk adımı): Ne yapılır (tasarım değişikliği DEĞİL). Fiziksel kök neden aranmadan önce CFD kaydının oturmuş, kütle ve yakıt dengesi kapanmış ve karşılaştırılabilir olduğunu denetler; geçmezse nedeni sayısal (oturmamis / kapanma) olarak adlandırır."
---

# Sayısal güvenilirlik (her analizin ilk adımı) — Ne yapılır (tasarım değişikliği DEĞİL)

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-sayisal-guvenilirl-belirti-tanimi-ve`, `aj-k-sayisal-guvenilirl-kanit-tablosu-hang`, `aj-k-sayisal-guvenilirl-fiziksel-sayisal-m`, `aj-k-sayisal-guvenilirl-sik-akil-yurutme-h`, `aj-k-sayisal-guvenilirl-kisa-ornek-ogretic`.

| Durum | Yapılacak | Beklenen | Yan etki |
|---|---|---|---|
| Erken kesilmiş koşu | Koşuyu sürdür, daha geç kaydı ölç | oynama küçülür | hesap süresi |
| Salınımlı akış | Birkaç yüz iterasyonluk zaman ortalamasını ölç | ardışık ortalamalar aynı | anlık en yüksek değerler kaybolur |
| Z dengesi kapanmıyor | Z taşınım şemasını ve sprey kaynağını denetle; yeni koşu | `çıkan/verilen` → 1 | — |
| Ağ kalitesi sınır dışı | Ağı düzelt (mesher skill'i) | kalıntılar düşer | yeni ağ, yeni koşu |
| Farklı çözücü | Aynı çözücüyle yeniden koş ya da karşılaştırmayı yapma | — | — |

### Doğrulama ölçüsü
`h13.oturmuş` evet, `basınç_oynaması_%` ≤ 2, `kütle_farkı_%` ≤ 0.5 (mutlak), `h16.kapanıyor` evet,
`h09.yakıt_kapanması` 0.9–1.1 **ve** ardışık iki kayıtta ana büyüklükler (`karsilastir`) değişmiyor.
