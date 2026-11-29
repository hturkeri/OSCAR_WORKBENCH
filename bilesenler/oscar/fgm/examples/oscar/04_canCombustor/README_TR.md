# Sadeleştirilmiş can tipi yanma odası

- x=0…0.02 m: merkez CH4 girişi (çap 6 mm), çevresinde hava halkası (dış çap 30 mm).
- x=0.02…0.25 m: çap 80 mm silindirik oda; ani genişleme ile geri dönüş bölgesi.
- x=0.25…0.30 m: çap 80 mm'den 40 mm'ye daralan konik çıkış.
- Yakıt 10 m/s, hava 8 m/s; her ikisi 300 K, 0.002 s giriş hız rampası.
- Duvarlar adyabatik/kaymama, çıkış 0 Pa gösterge basıncı.
- CH4/hava FGM, k-epsilon, reactingFGMFoam; hedef 0.01 s.
- Başlangıç: odada 1800 K, Z=0.055166414, c=1 yanmış karışım; sıfır hız.

Bu, sıcak başlatılmış gaz yakıtlı eğitim modelidir. Püskürtme, gerçek swirler
kanatları, seyreltme delikleri, radyasyon ve CHT içermez. Bunlar ek fizik/geometri
çalışmalarıdır. Sıcaklık, karışım kesri ve hızdaki geri dönüşü inceleyin.
OSCAR CFD'de bu klasörü açın ve mevcut başlangıç alanlarıyla Run Calculation seçin.
