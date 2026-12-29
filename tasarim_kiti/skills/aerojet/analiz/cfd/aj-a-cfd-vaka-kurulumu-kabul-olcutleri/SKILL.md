---
name: aj-a-cfd-vaka-kurulumu-kabul-olcutleri
description: "CFD vaka kurulumu: Kabul ölçütleri. Ağı hazır bir yanma odası sektörü için MiHAD CFD vakasını (periyodik sektör, sınır koşulları, türbülans, FGM, sprey, ışınım, CHT) kurmak ya da var olan kurulumu denetlemek gerektiğinde kullan."
---

# CFD vaka kurulumu — Kabul ölçütleri

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cfd-vaka-kurulumu-amac`, `aj-a-cfd-vaka-kurulumu-girdiler`, `aj-a-cfd-vaka-kurulumu-adimlar`, `aj-a-cfd-vaka-kurulumu-kurulumun-guvenilm`, `aj-a-cfd-vaka-kurulumu-sik-hatalar`, `aj-a-cfd-vaka-kurulumu-ornek-ornek-sayila`.

- `check_case` hatasız; kalan uyarılar tek tek açıklanmış.
- Giriş debisi + yakıt debisi, sektör payına göre ister dosyasıyla aynı (araç çıktısıyla gösterilmiş).
- Periyodik çift tanımlı ve eşleşiyor.
- Soğuk vakada yanma/sprey kapalı; reaktif vakada FGM tablosunun yakıtı ve basıncı çalışma şartına uygun.
- Kullanıcının yaptığı değişiklikler (`ui_watch`) fark edilmiş ve üzerine yazılmamış.
