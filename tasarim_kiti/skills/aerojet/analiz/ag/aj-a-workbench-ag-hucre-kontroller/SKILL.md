---
name: aj-a-workbench-ag-hucre-kontroller
description: "Workbench ağ hücresi: Kontroller. polyMesher ağını MiHAD Workbench projesindeki Ağ (mesh) hücresi üzerinden kurar; cfg'yi hücre ayarına yazar, boyutları parametreleştirir, güncellemeyi başlatıp izler ve çıktı parametrelerini okur."
---

# Workbench ağ hücresi — Kontroller

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-workbench-ag-hucre-amac`, `aj-a-workbench-ag-hucre-araclar`, `aj-a-workbench-ag-hucre-hucre-ayarlari-ve`, `aj-a-workbench-ag-hucre-prosedur`, `aj-a-workbench-ag-hucre-sik-yapilan-hatala`.

- Sistem harfleri silmede kayar; yanıtlardaki `relettered` eşlemesine ya da kalıcı `sid`/`cid`'ye güven.
- Geometri hücresi değişti mi? Yüz numaraları değişmiş olabilir: yama atamalarını yeniden doğrula
  (`geometri-ve-bolge-tanima`).
- Hücre durumu güncel mi ve çıktı parametreleri bu koşuya mı ait?
- Çözücü hücresi ağı aktarımla (transfer) mı alıyor; ağ değişince çözücü hücresi "eski" oldu mu?
- Hata kodları: `busy` (bekle, yeniden dene), `gui_modal` (kullanıcı iletişim kutusunu kapatmalı), `locked`
  (proje başka işte), `rule` (bağlantı kuralı).

### Onay gerektiren adımlar
- `update` (ağ ve ardından çözücü koşabilir; `plan_update` çıktısını gösterip onay al).
- `reset_cell`, `delete_system`, `cancel_update(force=true)`.
- `set_cell_settings(..., replace=true)` ve kalite sınırı parametrelerini (`maxNonOrtho`, `maxSkewness`)
  gevşetmek.
- Açık pencerede `generate` (polymesher-canli) ve canlı `update` (mihad-canli).
