---
name: aj-a-geometri-ve-bolge-sik-yapilan-hatala
description: "Geometri ve bölge tanıma: Sık yapılan hatalar. Yanma odası akış hacmi STEP dosyasındaki yüzleri ve gövdeleri polyMesher ile inceleyip akış bölgelerine (swirler, kubbe/birincil bölge, jet delikleri, soğutma, liner, anülüs, giriş/çıkış, periyodik) eşler ve cfg yamalarını (patch) üretir."
---

# Geometri ve bölge tanıma — Sık yapılan hatalar

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-geometri-ve-bolge-amac`, `aj-a-geometri-ve-bolge-bolge-sozlugu`, `aj-a-geometri-ve-bolge-prosedur`, `aj-a-geometri-ve-bolge-cfg-karsiligi`, `aj-a-geometri-ve-bolge-kontroller`, `aj-a-geometri-ve-bolge-ag-istegi-geldigin`, `aj-a-geometri-ve-bolge-ornek-gercek-vaka`.

- Delik cidarlarını `walls` içinde bırakmak: jet boğazına yerel boyut verilemez.
- Periyodik yüzleri `wall` bırakmak: sektör kapalı kutu gibi çözülür.
- STEP yeniden dışa aktarılınca yüz numaralarının değiştiğini unutmak (aşağıdaki örnekte aynı yama iki
  revizyonda farklı numaralar taşır). Geometri her değiştiğinde 2-4. adımları yinele ya da `label` kullan.
- BOI gövdesini akışkan sanmak ya da akışkan gövdeyi BOI sanmak: hacim numarasını `inspect_geometry` hacim
  listesinden doğrula.
