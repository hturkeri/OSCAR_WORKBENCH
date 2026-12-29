---
name: aj-a-guncelleme-ve-is-i-amac
description: "Güncelleme ve iş izleme: Amaç. Workbench güncellemesini plan_update ile önizleyip onayla başlatma, get_update_status döngüsüyle bekleme, hücre işini log ve izleme penceresiyle takip etme ve gerektiğinde durdurma."
---

# Güncelleme ve iş izleme — Amaç

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-guncelleme-ve-is-i-araclar-workbench`, `aj-a-guncelleme-ve-is-i-yontem`, `aj-a-guncelleme-ve-is-i-onay-gerektiren`, `aj-a-guncelleme-ve-is-i-denetimler`, `aj-a-guncelleme-ve-is-i-sik-hatalar`.

Ağ ve çözüm gibi uzun işleri (dakikalar, saatler) güvenle başlatmak, bitene kadar izlemek ve sonucu doğru okumak.

### Ne zaman
- Bir hücre `update` / `refresh` / `interrupted` durumundayken hesap isteniyorsa.
- Süren koşunun durumu sorulduğunda ("test ne durumda").
- Koşu durdurulacaksa.
