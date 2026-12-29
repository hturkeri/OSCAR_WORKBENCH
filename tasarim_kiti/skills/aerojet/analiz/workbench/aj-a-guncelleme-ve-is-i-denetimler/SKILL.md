---
name: aj-a-guncelleme-ve-is-i-denetimler
description: "Güncelleme ve iş izleme: Denetimler. Workbench güncellemesini plan_update ile önizleyip onayla başlatma, get_update_status döngüsüyle bekleme, hücre işini log ve izleme penceresiyle takip etme ve gerektiğinde durdurma."
---

# Güncelleme ve iş izleme — Denetimler

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-guncelleme-ve-is-i-amac`, `aj-a-guncelleme-ve-is-i-araclar-workbench`, `aj-a-guncelleme-ve-is-i-yontem`, `aj-a-guncelleme-ve-is-i-onay-gerektiren`, `aj-a-guncelleme-ve-is-i-sik-hatalar`.

- Başlatmadan önce: başka koşu yok, disk yeterli, kurulum denetimi geçti (`vaka("kontrol", tur)` 0 dönmeli).
- `finished=true` tek başına başarı değildir: `state` ve hücre durumuna bak.
- Çözüm "tamam" olsa da Mesajlar'da uyarı olabilir (`reconstructPar`, başlangıç alanı aktarımı): logu oku.
- Çözüm çıktıları: `init_source_used`, `init_report`, `log`.
- `clamped_to_sec` görürsen `wait_sec` sunucu sınırına çekilmiştir (50 s).
