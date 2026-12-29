---
name: aj-a-guncelleme-ve-is-i-yontem
description: "Güncelleme ve iş izleme: Yöntem. Workbench güncellemesini plan_update ile önizleyip onayla başlatma, get_update_status döngüsüyle bekleme, hücre işini log ve izleme penceresiyle takip etme ve gerektiğinde durdurma."
---

# Güncelleme ve iş izleme — Yöntem

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-guncelleme-ve-is-i-amac`, `aj-a-guncelleme-ve-is-i-araclar-workbench`, `aj-a-guncelleme-ve-is-i-onay-gerektiren`, `aj-a-guncelleme-ve-is-i-denetimler`, `aj-a-guncelleme-ve-is-i-sik-hatalar`.

1. Ön koşullar: `server_info()` → `running_jobs` boş mu (`max_jobs` 1), pencere `busy` değil mi. Tur
   betikleri varsa `tur_durum()` ile koşan iş ve boş diski oku.
2. `validate_project(deep=true)`: hata varsa güncelleme başlatma.
3. `plan_update(scope="cell", target="D:solution")` → koşacak hücre listesi. `unfulfilled` hücre plana girmez.
4. Planı öğrenciye söyle (hangi hücreler, işlemci sayısı, beklenen iş) ve ONAY al.
5. `update(scope="cell", target="D:solution")` → `update_id`'yi yaz.
6. Döngü: `get_update_status(update_id=..., wait_sec=40)` çağrısını `finished=true` olana dek yinele. Aralarda
   başka iş başlatma. Yanıttaki `cell_jobs` süren hücre işlerini (aşama, durum) listeler.
7. Ayrıntı: `tail_cell_log(cell="D:solution", lines=60)`; araç logu henüz yoksa yanıt `note_tr` ile olay
   günlüğüne düşer. Görsel izleme: `watch_cell(cell="D:solution")`; `waiting_ready: true` ise birkaç saniye sonra
   yeniden çağır.
8. Bitince: `describe_project(detail="brief")` → hücre `uptodate` mi `failed` mi. Başarısızsa
   `hata-kodlari-ve-sorun-giderme` skill'i.
9. Sonucu bildir: hangi hücreler koştu, durum, süre, sıradaki adım (ölçüm).
