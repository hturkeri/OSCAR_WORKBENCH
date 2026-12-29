---
name: aj-a-workbench-proje-se-kipler-ve-hedef
description: "Workbench proje şeması: Kipler ve hedef. MiHAD Workbench proje şemasını (sistemler, hücreler, bağlar, durumlar, canlı kip ve dosya kipi) MCP araçlarıyla okuyup doğru hedefe ve doğru hücre başvurusuna karar verme."
---

# Workbench proje şeması — Kipler ve hedef

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-workbench-proje-se-amac`, `aj-a-workbench-proje-se-kavramlar`, `aj-a-workbench-proje-se-hucre-basvurusu`, `aj-a-workbench-proje-se-hucre-durumlari-st`, `aj-a-workbench-proje-se-yontem`, `aj-a-workbench-proje-se-denetimler`, `aj-a-workbench-proje-se-ornek`.

- **Canlı kip**: proje bir MiHAD penceresinde açık. İşlem pencerede yürür, kullanıcı görür, Ctrl+Z geri alır,
  diske yazılmaz (`saved: false`).
- **Dosya kipi**: pencere yok. Sunucu `.wbpj`'yi yükler, uygular ve hemen kaydeder (`saved: true`); geri alma yok.
- Hedef: `project="<yol>.wbpj"` ya da `session=<pid>`. İkisi de yoksa tek açık pencere kullanılır; birden çok
  pencere varsa `[ambiguous]`, hiç yoksa `[invalid]`.
