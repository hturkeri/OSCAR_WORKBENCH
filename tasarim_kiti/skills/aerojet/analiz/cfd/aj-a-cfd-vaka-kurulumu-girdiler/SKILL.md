---
name: aj-a-cfd-vaka-kurulumu-girdiler
description: "CFD vaka kurulumu: Girdiler. Ağı hazır bir yanma odası sektörü için MiHAD CFD vakasını (periyodik sektör, sınır koşulları, türbülans, FGM, sprey, ışınım, CHT) kurmak ya da var olan kurulumu denetlemek gerektiğinde kullan."
---

# CFD vaka kurulumu — Girdiler

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cfd-vaka-kurulumu-amac`, `aj-a-cfd-vaka-kurulumu-adimlar`, `aj-a-cfd-vaka-kurulumu-kabul-olcutleri`, `aj-a-cfd-vaka-kurulumu-kurulumun-guvenilm`, `aj-a-cfd-vaka-kurulumu-sik-hatalar`, `aj-a-cfd-vaka-kurulumu-ornek-ornek-sayila`.

- Ağ: OpenFOAM vakası (polyMesh). Yama adları anlamlı olmalı: giriş, çıkış, iki periyodik yüz, liner/kubbe duvarları,
  delik duvarları (`wall_jets*`), swirler duvarları (`wall_swirler*`). Son işleme araçları açıklıkları bu adlardan bulur.
- Çalışma şartı: tam halka hava ve yakıt debisi, T3, yakıt sıcaklığı, basınç, sektör sayısı. Kaynak: ister dosyası ya da
  `kurallar` aracının `calisma_sarti` bölümü.
- Reaktif için: FGM tablosu (yakıt ve basınca uygun), sprey bilgisi (debi, damla çapı, koni açısı, enjektör yeri).
- CHT için: metal bölgeleri olan çok bölgeli ağ ve malzeme özellikleri.
