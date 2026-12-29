---
name: or-t-performans-ve-emis-denetimler
description: "Performans ve emisyon: Denetimler. Boyutlandırılmış ya da mevcut bir yanma odasının yanma verimini, theta yüklemesini, fakir sönme payını, tutuşmasını, çıkış sıcaklık dağılımını (PF/OTDF) ve NOx/CO eğilimlerini bütün çalışma noktalarında değerlendirmek gerektiğinde kullan."
---

# Performans ve emisyon — Denetimler

Mimari: ortak · Grup: tasarim / performans. Aynı konunun diğer parçaları: `or-t-performans-ve-emis-amac`, `or-t-performans-ve-emis-girdiler-si`, `or-t-performans-ve-emis-tanimlar`, `or-t-performans-ve-emis-adimlar`, `or-t-performans-ve-emis-hangi-sayi-hangi-a`, `or-t-performans-ve-emis-sorun-donus-adimi`, `or-t-performans-ve-emis-korelasyon-gecerli`, `or-t-performans-ve-emis-sik-yapilan-hatala`, `or-t-performans-ve-emis-fiziksel-yon-hatir`, `or-t-performans-ve-emis-ornek-girdiler-yer`.

| Büyüklük | Beklenen (varsayılan hedefler; **doğrulanmalı**) |
|---|---|
| Verim, tasarım noktası | ≥ 0,99 |
| θ, her nokta | ≥ 73·10⁶ |
| LBO payı, her nokta | ≥ 1,5; `LBO_kalibre = false` ise sonuç **yalnız eğilimdir** |
| PF | ≤ 0,25 (hedefe göre) |
| EI_NOx, EI_CO | hedef verilmişse ≤ hedef |
| İki NOx korelasyonu | P3–T3 şiddet parametresi kontrollerde kullanılır; Lefebvre (1984) bilgi amaçlıdır ve örnekte yaklaşık 3 kat yüksek verir |
