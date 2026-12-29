---
name: or-t-performans-ve-emis-amac
description: "Performans ve emisyon: Amaç. Boyutlandırılmış ya da mevcut bir yanma odasının yanma verimini, theta yüklemesini, fakir sönme payını, tutuşmasını, çıkış sıcaklık dağılımını (PF/OTDF) ve NOx/CO eğilimlerini bütün çalışma noktalarında değerlendirmek gerektiğinde kullan."
---

# Performans ve emisyon — Amaç

Mimari: ortak · Grup: tasarim / performans. Aynı konunun diğer parçaları: `or-t-performans-ve-emis-girdiler-si`, `or-t-performans-ve-emis-tanimlar`, `or-t-performans-ve-emis-adimlar`, `or-t-performans-ve-emis-hangi-sayi-hangi-a`, `or-t-performans-ve-emis-sorun-donus-adimi`, `or-t-performans-ve-emis-denetimler`, `or-t-performans-ve-emis-korelasyon-gecerli`, `or-t-performans-ve-emis-sik-yapilan-hatala`, `or-t-performans-ve-emis-fiziksel-yon-hatir`, `or-t-performans-ve-emis-ornek-girdiler-yer`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Tasarımın isterleri **bütün çalışma noktalarında** sağlayıp sağlamadığını göstermek ve sağlamayan ister için hangi
tasarım adımına dönüleceğini söylemek.

### Altın kural
Verim, emisyon indeksi, sönme payı, PF: hepsi araç çıktısıdır. Model yalnız karşılaştırır, yorumlar ve yön gösterir.
1D emisyon korelasyonları mutlak değer değil **eğilim** verir; bunu her raporda yaz.
