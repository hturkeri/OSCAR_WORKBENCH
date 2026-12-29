---
name: aj-a-workbench-proje-se-hucre-durumlari-st
description: "Workbench proje şeması: Hücre durumları (`state`). MiHAD Workbench proje şemasını (sistemler, hücreler, bağlar, durumlar, canlı kip ve dosya kipi) MCP araçlarıyla okuyup doğru hedefe ve doğru hücre başvurusuna karar verme."
---

# Workbench proje şeması — Hücre durumları (`state`)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-workbench-proje-se-amac`, `aj-a-workbench-proje-se-kavramlar`, `aj-a-workbench-proje-se-hucre-basvurusu`, `aj-a-workbench-proje-se-kipler-ve-hedef`, `aj-a-workbench-proje-se-yontem`, `aj-a-workbench-proje-se-denetimler`, `aj-a-workbench-proje-se-ornek`.

| Değer | Anlam | Yapılacak |
|---|---|---|
| `uptodate` | Güncel | yok |
| `update` | Güncelleme gerekiyor | `update` (onayla) |
| `refresh` | Üst veri değişti | güncelleme / yenileme |
| `unfulfilled` | Giriş verisi yok | dosya ver ya da kaynak bağla; `update`'te koşmaz |
| `attention` | Eksik ayar | `validate_project(deep=true)` iletisini oku |
| `failed` | Son güncelleme başarısız | `tail_cell_log`, `get_journal` |
| `interrupted` | Kesildi | yeniden güncelle |
| `pending` | Kuyrukta / çalışıyor | bekle |
