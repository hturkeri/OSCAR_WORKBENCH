---
name: or-t-referans-boyutland-sik-yapilan-hatala
description: "Referans boyutlandırma (A_ref, D_ref, liner alanı, boy): Sık yapılan hatalar. Yanma odasının referans alanını (basınç kaybı, theta yüklemesi ve referans hız ölçütleriyle), kasa/liner alan paylaşımını ve liner boyunu belirlemek gerektiğinde kullan."
---

# Referans boyutlandırma (A_ref, D_ref, liner alanı, boy) — Sık yapılan hatalar

Mimari: ortak · Grup: tasarim / boyut. Aynı konunun diğer parçaları: `or-t-referans-boyutland-amac`, `or-t-referans-boyutland-girdiler-si`, `or-t-referans-boyutland-adimlar`, `or-t-referans-boyutland-hangi-sayi-hangi-a`, `or-t-referans-boyutland-denetimler-ve-kabu`, `or-t-referans-boyutland-fiziksel-yon-hatir`, `or-t-referans-boyutland-ornek-girdiler-yer`.

- `theta_parametresi`'ne D_ref olarak annular **çapı** vermek; doğrusu halka yüksekliğidir.
- Basıncı kPa ya da bar vermek: araçlar Pa bekler; θ basıncın 1,75. kuvvetiyle değişir, hata çok büyür.
- Yalnız tasarım noktasında θ denetlemek.
- PLF'yi mimariden bağımsız almak (can için annular değeri kullanmak).
- Liner basınç kaybı ile toplam basınç kaybını karıştırmak: PF bağıntısına liner kaybı girer.
