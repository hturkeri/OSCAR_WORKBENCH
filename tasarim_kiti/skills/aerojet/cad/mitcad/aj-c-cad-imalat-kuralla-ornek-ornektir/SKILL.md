---
name: aj-c-cad-imalat-kuralla-ornek-ornektir
description: "CAD / imalat kuralları: Örnek (örnektir). Yanma odası CAD/imalat tasarım kurallarını (en küçük cidar, delik çapı ve d/t, delikler arası köprü, delik–büküm ve uç mesafesi, eğik yüzeye delik, büküm yarıçapı, anülüs boşluğu, NGV örtme, ısıl uzama, sektör simetrisi) model üzerinde denetler ve ihlalleri "
---

# CAD / imalat kuralları — Örnek (örnektir)

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-cad-imalat-kuralla-amac`, `aj-c-cad-imalat-kuralla-kurallar-ve-esikle`, `aj-c-cad-imalat-kuralla-adimlar`, `aj-c-cad-imalat-kuralla-denetimler`, `aj-c-cad-imalat-kuralla-sik-yapilan-hatala`.

```
CAD / imalat kuralları — AeroJET-CC-R04 (eşikler doğrulanmalı)
HATA   : yok
UYARI  : OL6 d/t eşiğin altında → zımbalama yerine lazer delme; ya da OL6_d büyütülür
UYARI  : IL6 çıkış ucuna mesafe eşiğin altında → IL6_x kubbeye doğru kaydırılır
MANUEL : ferrule yüzer boşluğu, kaynak–delik mesafesi (montaj çiziminde bakılacak)
Öneri  : IL6 için delik-sirasi-degisikligi ile dx denemesi, sonra yeniden denetim
```
(Değerler ve hangi satırın uyarı verdiği araç çıktısından alınır; yukarıdaki yalnız rapor biçimidir.)
