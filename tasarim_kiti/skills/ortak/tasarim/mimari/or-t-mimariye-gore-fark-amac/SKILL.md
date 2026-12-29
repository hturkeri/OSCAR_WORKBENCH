---
name: or-t-mimariye-gore-fark-amac
description: "Mimariye göre farklar: Amaç. Yanma odası düz akışlı annular değilse (ters akışlı annular turboşaft, can, can-annular, mikro turbojet, endüstriyel) boyutlandırma adımlarının nasıl değiştiğini ve hangi araçların geçerli olmadığını öğrenmek için kullan."
---

# Mimariye göre farklar — Amaç

Mimari: ortak · Grup: tasarim / mimari. Aynı konunun diğer parçaları: `or-t-mimariye-gore-fark-arac-kapsami-bugun`, `or-t-mimariye-gore-fark-mimari-basina-fark`, `or-t-mimariye-gore-fark-adimlar`, `or-t-mimariye-gore-fark-sik-yapilan-hatala`, `or-t-mimariye-gore-fark-fiziksel-yon-hatir`, `or-t-mimariye-gore-fark-ornek-girdiler-yer`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Diğer skill'ler düz akışlı annular yanma odasını temel alır. Bu skill, başka mimarilerde hangi tanımın, sabitin ve
aracın değiştiğini söyler; asistanın geçersiz bir aracı sessizce kullanmasını önler.

### Altın kural
Bir araç o mimari için yazılmamışsa sonucu "yaklaşık" diye kullanma. Kullanıcıya aracın kapsam dışı olduğunu söyle
ve yeni araç önerisini göster.
