---
name: aj-a-workbench-proje-se-kavramlar
description: "Workbench proje şeması: Kavramlar. MiHAD Workbench proje şemasını (sistemler, hücreler, bağlar, durumlar, canlı kip ve dosya kipi) MCP araçlarıyla okuyup doğru hedefe ve doğru hücre başvurusuna karar verme."
---

# Workbench proje şeması — Kavramlar

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-workbench-proje-se-amac`, `aj-a-workbench-proje-se-hucre-basvurusu`, `aj-a-workbench-proje-se-hucre-durumlari-st`, `aj-a-workbench-proje-se-kipler-ve-hedef`, `aj-a-workbench-proje-se-yontem`, `aj-a-workbench-proje-se-denetimler`, `aj-a-workbench-proje-se-ornek`.

- **Sistem**: şablondan gelen blok (harf `A`, `B`...; kalıcı kimlik `sid`, 8 onaltılık).
- **Hücre**: sistemin satırı. Tipler: `geometry`, `mesh`, `setup`, `solution`, `results`, `external_data`,
  `parameters`, `doe`, `optimization`, `swirler_design`, `requirements`. Kalıcı kimlik `cid` (`sid:n`).
- **Bağ türleri**: `share` (paylaşım), `transfer` (veri aktarımı), `dx` (Parametre Kümesi → DOE / Optimizasyon),
  `param` (hücre → Parametre Kümesi; parametre açınca kendiliğinden oluşur).
- **Şablonlar** (`list_templates`): `fluid_flow_corrected` (Geometri→Ağ→Kurulum→Çözüm→Sonuçlar tek sistem),
  `geometry_mitcad`, `mesh`, `mihad_corrected` (Kurulum→Çözüm→Sonuçlar), `results`, `external_data`,
  `requirements`, `swirler_designer`, `doe`, `direct_opt`. `retired: true` olanlar (`fluid_flow`, `oscar`,
  `fluid_flow_private`, `oscar_private`) eklenemez.
