---
name: aj-a-guncelleme-ve-is-i-onay-gerektiren
description: "Güncelleme ve iş izleme: Onay gerektiren. Workbench güncellemesini plan_update ile önizleyip onayla başlatma, get_update_status döngüsüyle bekleme, hücre işini log ve izleme penceresiyle takip etme ve gerektiğinde durdurma."
---

# Güncelleme ve iş izleme — Onay gerektiren

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-guncelleme-ve-is-i-amac`, `aj-a-guncelleme-ve-is-i-araclar-workbench`, `aj-a-guncelleme-ve-is-i-yontem`, `aj-a-guncelleme-ve-is-i-denetimler`, `aj-a-guncelleme-ve-is-i-sik-hatalar`.

- `update` (her kapsam): ağ ya da çözücü koşturur, işlemci ve disk kullanır.
- `cancel_update`: yalnız öğrenci isterse. Önce nazik (çözücü son adımı yazıp durur); yanıt yoksa ve öğrenci
  onaylarsa `force=true` (süreç ağacı sonlandırılır, yarım sonuç kalabilir).
- `reset_cell`: koşmuş çözümü ve `onceki_sonuc/` klasörünü siler.
