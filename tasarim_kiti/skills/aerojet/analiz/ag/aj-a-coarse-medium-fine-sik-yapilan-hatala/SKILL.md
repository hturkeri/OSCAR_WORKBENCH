---
name: aj-a-coarse-medium-fine-sik-yapilan-hatala
description: "Coarse / medium / fine seviyeleri: Sık yapılan hatalar. Yanma odası ağı için coarse, medium ve fine seviyelerini sayısal ölçütlerle (delik çapı başına hücre, swirler geçidi boyunca hücre, BL katmanı, büyüme oranları, toplam hücre aralığı) tanımlar ve bir cfg'yi seviyeler arasında tutarlı ölçekler."
---

# Coarse / medium / fine seviyeleri — Sık yapılan hatalar

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-coarse-medium-fine-amac`, `aj-a-coarse-medium-fine-seviye-olcutleri`, `aj-a-coarse-medium-fine-olcekleme-kurali`, `aj-a-coarse-medium-fine-prosedur`, `aj-a-coarse-medium-fine-kontroller`, `aj-a-coarse-medium-fine-ornek-r-1-3-medium`.

- Seviyeleri yalnız `maxSize` ile ayırmak: jet ve swirler çözünürlüğü değişmez, "bağımsızlık" sahte çıkar.
- Seviyeye göre BL h1'ini değiştirmek: y+ ve duvar modeli davranışı değişir, hata kaynağı karışır.
- Üç seviyeyi aynı çıktı klasörüne yazmak: son koşu öncekileri ezer.
- Fine ağı coarse denenmeden başlatmak: kurulum hatası saatler sonra ortaya çıkar.
- `auto_tune` açıkken seviyeleri karşılaştırmak: otomatik ayar `maxVolumeRatio` / `volumeSizeScale` değiştirip
  seviyeler arası tutarlılığı bozabilir. Seviye koşularında `auto_tune=false` kullan (sarmalayıcı `ag_baslat`
  zaten böyle çağırır).
