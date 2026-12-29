---
name: aj-a-apply-operations-a-yontem
description: "apply_operations ile atomik kurulum: Yöntem. Çok adımlı Workbench şema kurulumunu apply_operations ile önce kuru çalıştırıp sonra tek atomik, tek geri al adımlı çağrıda uygulama."
---

# apply_operations ile atomik kurulum — Yöntem

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-apply-operations-a-amac`, `aj-a-apply-operations-a-eylemler-tam-liste`, `aj-a-apply-operations-a-ornek`.

1. `describe_project(detail="brief")` ile başlangıç durumunu oku.
2. İşlem listesini yaz; her dosya yolunun var olduğunu doğrula.
3. `apply_operations(operations=[...], dry_run=true)` → `preview`'u incele: sistem sayısı, bağlar, `unfulfilled`
   hücre kalmış mı.
4. Önizlemeyi öğrenciye bir iki cümleyle anlat ve onay al.
5. Aynı listeyle `dry_run=false` çağır.
6. `validate_project()`; sonra gerekirse `auto_layout()`.
7. Canlı kipte kaydetme ayrı adımdır: `save_project()` (onayla).

### Onay gerektiren
- Listede `delete_system`, `replace_cell_source`, `disconnect` ya da `set_cell_settings(replace=true)` varsa.
- Dosya kipinde her uygulama (geri alınamaz, hemen diske yazılır).
- `atomic=false` kullanma; kullanırsan yarıda kalan işlemleri `results` içinden tek tek raporla.

### Denetimler
- Kuru çalıştırma `ok: true` döndü mü?
- Gerçek çalıştırmada `changed: true` mi; `relettered` boş mu?
- Yeni sistemlerin harf ve `sid` değerlerini kaydet (sonraki `update` hedefi için).
- Canlı kipte `saved: false` görülür: kaydetmediğini öğrenciye söyle.

### Sık hatalar
- `dry_run` atlamak.
- `$takma`'yı tanımlandığı adımdan önce kullanmak.
- Emekli şablon (`oscar`, `fluid_flow`) yazmak: `[rule]` ile reddedilir.
- Hata sonrası listeyi parça parça yeniden göndermek: atomik çağrıda hiçbir şey uygulanmamıştır, düzeltip TÜM
  listeyi yeniden gönder.
- Güncellemeyi listeye koymaya çalışmak.
