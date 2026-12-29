---
name: aj-a-parametre-ve-tasar-doe-ve-dogrudan-op
description: "Parametreler ve tasarım noktaları: DOE ve Doğrudan Optimizasyon. Hücre parametrelerini Parametre Kümesi'ne açma, türetilmiş parametre ve tasarım noktaları tanımlama ve delik çapı taraması gibi parametre çalışmalarını Workbench'te koşturma."
---

# Parametreler ve tasarım noktaları — DOE ve Doğrudan Optimizasyon

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-parametre-ve-tasar-amac`, `aj-a-parametre-ve-tasar-kavramlar`, `aj-a-parametre-ve-tasar-araclar-workbench`, `aj-a-parametre-ve-tasar-yontem-delik-capi`, `aj-a-parametre-ve-tasar-denetimler`, `aj-a-parametre-ve-tasar-sik-hatalar`, `aj-a-parametre-ve-tasar-ornek`.

- `add_system(template_id="doe")` ya da `"direct_opt"`: `PARAMS → hücre` `dx` bağı kendiliğinden kurulur.
- Bu hücreler Proje Güncelle ile koşmaz: `update(scope="project", include_dx=true)` ya da hücrenin kendi düğmesi.
- İzleme dosyaları DX hücre klasöründe `run/`: `status.json`, `history.jsonl`, `history.csv`, `rapor.html`;
  en iyi değerlendirme `en_iyi/` altına kopyalanır (ayar `keep`: `best` | `all` | `none`).
- İster sınır parametreleri (`role: requirement`) değişken listesinde varsayılan gizlidir.

### Onay gerektiren
- `update(scope="design_points")` ve DX koşuları: her nokta tam bir ağ + çözüm koşusudur. Nokta sayısı × koşu
  süresini ve disk gereksinimini onaydan önce söyle.
- `design_points(op="remove")`, `parameters(op="unexpose")`: nokta verisi / DP'ye özgü değerler kaybolur.
- `set_current`: DP0'ı değiştirir.
