---
name: aj-a-apply-operations-a-amac
description: "apply_operations ile atomik kurulum: Amaç. Çok adımlı Workbench şema kurulumunu apply_operations ile önce kuru çalıştırıp sonra tek atomik, tek geri al adımlı çağrıda uygulama."
---

# apply_operations ile atomik kurulum — Amaç

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-apply-operations-a-eylemler-tam-liste`, `aj-a-apply-operations-a-yontem`, `aj-a-apply-operations-a-ornek`.

Birden çok şema adımını (sistem ekle, bağla, ayar yaz, parametre aç) ya hep ya hiç mantığıyla uygulamak. Yarım
kalmış şema bırakmaz; canlı kipte tek Ctrl+Z ile geri alınır.

### Ne zaman
- İki ya da daha çok değiştirici adım art arda gelecekse.
- Dosya kipinde (geri alma yok) çalışırken.
- Aynı kurulumu her tur için yinelerken.

### Araç
`apply_operations(operations, atomic=true, dry_run=false, project=None, session=None)` (workbench)

- `operations`: `[{"action": "<eylem>", "args": {...}}, ...]`, en çok 200.
- `atomic=true`: bir adım hata verirse hiçbiri uygulanmaz.
- `dry_run=true`: hiçbir şey uygulanmaz; yanıtta `preview` sonucu gösterir.
- Yanıt: `ok`, `changed`, `saved`, `results`, `relettered`.
