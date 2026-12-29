---
name: aj-a-guncelleme-ve-is-i-sik-hatalar
description: "Güncelleme ve iş izleme: Sık hatalar. Workbench güncellemesini plan_update ile önizleyip onayla başlatma, get_update_status döngüsüyle bekleme, hücre işini log ve izleme penceresiyle takip etme ve gerektiğinde durdurma."
---

# Güncelleme ve iş izleme — Sık hatalar

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-guncelleme-ve-is-i-amac`, `aj-a-guncelleme-ve-is-i-araclar-workbench`, `aj-a-guncelleme-ve-is-i-yontem`, `aj-a-guncelleme-ve-is-i-onay-gerektiren`, `aj-a-guncelleme-ve-is-i-denetimler`.

- `update` çağırıp beklemeden yeni komut vermek ya da ikinci `update` başlatmak (`[busy]` / `[locked]`).
- `wait_sec=0` ile sık sık sorgulamak: `wait_sec=40` kullan.
- "Kesildi" hücreyi başarısız sanmak: yeniden güncellenir.
- Dosya kipinde iş sürerken projeyi GUI'de açıp değiştirmek: iş bitince dosyayı yazar, değişiklikler ezilebilir.
- İş `lost` (işçi süreç öldü): `cancel_update` kilidi bırakır; günlük `.wb_mcp\jobs\<iş>\`.
- Durumu logdan tahmin etmek: iterasyon, artık ve süre değerlerini logdan aynen aktar, yorum katma.

### Örnek
```
plan_update(scope="cell", target="D:solution")   -> cells: ["D1", "D2"]
(öğrenci: evet)
update(scope="cell", target="D:solution")        -> {update_id: "live:40936:7", finished: false}
get_update_status(update_id="live:40936:7", wait_sec=40)  -> finished: false, cell_jobs: [{cell: "D2", phase: "solve"}]
tail_cell_log(cell="D:solution", lines=20)
get_update_status(update_id="live:40936:7", wait_sec=40)  -> finished: true
describe_project(detail="brief")                 -> D2 state: "uptodate"
```
