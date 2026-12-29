---
name: or-t-referans-boyutland-amac
description: "Referans boyutlandırma (A_ref, D_ref, liner alanı, boy): Amaç. Yanma odasının referans alanını (basınç kaybı, theta yüklemesi ve referans hız ölçütleriyle), kasa/liner alan paylaşımını ve liner boyunu belirlemek gerektiğinde kullan."
---

# Referans boyutlandırma (A_ref, D_ref, liner alanı, boy) — Amaç

Mimari: ortak · Grup: tasarim / boyut. Aynı konunun diğer parçaları: `or-t-referans-boyutland-girdiler-si`, `or-t-referans-boyutland-adimlar`, `or-t-referans-boyutland-hangi-sayi-hangi-a`, `or-t-referans-boyutland-denetimler-ve-kabu`, `or-t-referans-boyutland-sik-yapilan-hatala`, `or-t-referans-boyutland-fiziksel-yon-hatir`, `or-t-referans-boyutland-ornek-girdiler-yer`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Kasanın en büyük kesit alanını (A_ref), referans boyutunu (D_ref), liner kesit alanını ve liner boyunu bulmak.
A_ref üç ölçütün **en büyüğüdür**: aerodinamik (basınç kaybı), kimyasal (θ yüklemesi, tüm çalışma noktalarında) ve
referans hız sınırı.

### Altın kural
Alan, çap, hız, θ, boy: hepsi araçtan. "En büyüğünü seç" kararını model verir ama karşılaştırdığı sayılar araç
çıktısıdır.
