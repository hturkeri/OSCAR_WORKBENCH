---
name: aj-k-kok-neden-yontemi-sik-akil-yurutme-h
description: "Kök neden yöntemi: Sık akıl yürütme hataları. Bir ister sağlanmadığında belirtiden kök nedene giden ortak yöntemi (belirti → güvenilirlik kapısı → kanıt → en çok üç sıralı neden → tek değişkenli tasarım değişikliği → doğrulama ölçüsü) uygular ve hangi konu skill'ine geçileceğini söyler."
---

# Kök neden yöntemi — Sık akıl yürütme hataları

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-kok-neden-yontemi-ne-zaman-kullanili`, `aj-k-kok-neden-yontemi-temel-kurallar`, `aj-k-kok-neden-yontemi-adimlar`, `aj-k-kok-neden-yontemi-cevap-bicimi`, `aj-k-kok-neden-yontemi-neden-etiketleri-1`, `aj-k-kok-neden-yontemi-kisa-ornek-ogretic`.

- Kapıyı atlayıp güvenilmez OTDF/verimle delik değiştirmek.
- Belirtiyi kök neden diye yazmak ("OTDF yüksek çünkü çıkış sıcak").
- Tek kanıtla tek nedene kilitlenmek; ayırt edici ölçümü söylememek.
- Yön hatası: **swirler havası artarsa birincil bölge fakirleşir (φ düşer)**; delik alanı artarsa kayıp azalır ama nüfuz zayıflar.
- Bir turda çok ölçü değiştirmek; yan etkiyi (kayıp ↔ nüfuz, soğutma ↔ OTDF) yazmamak.
- Soğuk koşudan yanma sonucu, anlık kayıttan kalıcı davranış çıkarmak.
- Farklı çözücü sürümlerinden iki kaydın farkını tasarıma bağlamak.
