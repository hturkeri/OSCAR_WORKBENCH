---
name: aj-a-geometri-ve-bolge-amac
description: "Geometri ve bölge tanıma: Amaç. Yanma odası akış hacmi STEP dosyasındaki yüzleri ve gövdeleri polyMesher ile inceleyip akış bölgelerine (swirler, kubbe/birincil bölge, jet delikleri, soğutma, liner, anülüs, giriş/çıkış, periyodik) eşler ve cfg yamalarını (patch) üretir."
---

# Geometri ve bölge tanıma — Amaç

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-geometri-ve-bolge-bolge-sozlugu`, `aj-a-geometri-ve-bolge-prosedur`, `aj-a-geometri-ve-bolge-cfg-karsiligi`, `aj-a-geometri-ve-bolge-kontroller`, `aj-a-geometri-ve-bolge-ag-istegi-geldigin`, `aj-a-geometri-ve-bolge-sik-yapilan-hatala`, `aj-a-geometri-ve-bolge-ornek-gercek-vaka`.

Ağ boyutları bölgeye göre verilir; bu yüzden önce "hangi yüz hangi bölge" sorusu cevaplanır. Çıktı: adlandırılmış
yamalar (`patch` satırları), periyodik çift, BOI gövdeleri listesi ve her bölgenin karakteristik ölçüsü
(delik çapı, geçit genişliği, yarık yüksekliği). Bu tablo `bolgesel-boyut-atama` skill'inin girdisidir.

### Girdiler
- Akış hacmi STEP dosyası (MitCad'den dışa aktarılan akışkan gövdesi; varsa `BOI_...` adlı gövdelerle birlikte).
- Varsa yüz kimlikleri dosyası (`face_identities_path`) ve CAD meta bilgisi (sektör açısı, delik sıraları, çaplar).
- Sektör açısı ve dönme ekseni (ör. 8 swirler → 45° sektör).
