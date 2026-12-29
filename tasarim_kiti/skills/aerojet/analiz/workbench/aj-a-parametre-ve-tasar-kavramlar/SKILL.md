---
name: aj-a-parametre-ve-tasar-kavramlar
description: "Parametreler ve tasarım noktaları: Kavramlar. Hücre parametrelerini Parametre Kümesi'ne açma, türetilmiş parametre ve tasarım noktaları tanımlama ve delik çapı taraması gibi parametre çalışmalarını Workbench'te koşturma."
---

# Parametreler ve tasarım noktaları — Kavramlar

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-parametre-ve-tasar-amac`, `aj-a-parametre-ve-tasar-araclar-workbench`, `aj-a-parametre-ve-tasar-yontem-delik-capi`, `aj-a-parametre-ve-tasar-doe-ve-dogrudan-op`, `aj-a-parametre-ve-tasar-denetimler`, `aj-a-parametre-ve-tasar-sik-hatalar`, `aj-a-parametre-ve-tasar-ornek`.

- Açılan parametreler `P1`, `P2`... kimliği alır; ad ile de çağrılır. Yön: `input` ya da `output`.
- **DP0** geçerli tasarım noktasıdır; `set` yalnız DP0'ı değiştirir.
- Ek noktalar (`DP1`...) dosyalarını `proje_files\dpN\` altında tutar (`retain=true` ise silinmez).
- `update(scope="project")` tasarım noktalarını HESAPLAMAZ; `scope="design_points"` gerekir.
- Yapısal değişiklik ya da ayar değişikliği bütün noktaları "Güncellenmeli" yapar.
- MitCad Geometri hücresi belgedeki sayısal parametreleri ve çıkışları (hacim, yüzey alanı, gövde sayısı...)
  parametre olarak sunar; yayınlanmış ölçüler (ör. `OL4_d`) buradan açılır.
