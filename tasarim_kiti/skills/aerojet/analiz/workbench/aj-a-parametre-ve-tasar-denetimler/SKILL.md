---
name: aj-a-parametre-ve-tasar-denetimler
description: "Parametreler ve tasarım noktaları: Denetimler. Hücre parametrelerini Parametre Kümesi'ne açma, türetilmiş parametre ve tasarım noktaları tanımlama ve delik çapı taraması gibi parametre çalışmalarını Workbench'te koşturma."
---

# Parametreler ve tasarım noktaları — Denetimler

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-parametre-ve-tasar-amac`, `aj-a-parametre-ve-tasar-kavramlar`, `aj-a-parametre-ve-tasar-araclar-workbench`, `aj-a-parametre-ve-tasar-yontem-delik-capi`, `aj-a-parametre-ve-tasar-doe-ve-dogrudan-op`, `aj-a-parametre-ve-tasar-sik-hatalar`, `aj-a-parametre-ve-tasar-ornek`.

- Parametre yönü doğru mu (CAD ölçüsü `input`, ölçüm `output`)?
- Değer birimi parametrenin birimiyle aynı mı (`list_design_data(what="parameters")`)? Birim dönüşümünü kafadan yapma.
- Geometri değişen her noktada ağ kalitesi yeniden denetlenmeli (non-ortho ≤ 70, skewness ≤ 4).
- CAD kuralları (delik aralığı, kenar mesafesi) her nokta için sağlanıyor mu? Sağlanmayan noktayı koşturma.
- Başarısız noktayı tabloda "Başarısız" olarak raporla; sonucu yokmuş gibi atlama.
