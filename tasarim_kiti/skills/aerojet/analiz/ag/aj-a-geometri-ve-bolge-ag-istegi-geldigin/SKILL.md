---
name: aj-a-geometri-ve-bolge-ag-istegi-geldigin
description: "Geometri ve bölge tanıma: Ağ isteği geldiğinde önce sorulacaklar <!-- kit-ek-2026-12 -->. Yanma odası akış hacmi STEP dosyasındaki yüzleri ve gövdeleri polyMesher ile inceleyip akış bölgelerine (swirler, kubbe/birincil bölge, jet delikleri, soğutma, liner, anülüs, giriş/çıkış, periyodik) eşler ve cf"
---

# Geometri ve bölge tanıma — Ağ isteği geldiğinde önce sorulacaklar <!-- kit-ek-2026-12 -->

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-geometri-ve-bolge-amac`, `aj-a-geometri-ve-bolge-bolge-sozlugu`, `aj-a-geometri-ve-bolge-prosedur`, `aj-a-geometri-ve-bolge-cfg-karsiligi`, `aj-a-geometri-ve-bolge-kontroller`, `aj-a-geometri-ve-bolge-sik-yapilan-hatala`, `aj-a-geometri-ve-bolge-ornek-gercek-vaka`.

"Ağı at" gibi kararsız bir istekte üretime başlamadan şunları sor (varsayma): seviye ve hedef hücre sayısı; duvar
yaklaşımı (y+≈1 çözümlü mü, duvar fonksiyonu mu) ve türbülans modeli; hangi çalışma noktası (y+ hıza ve yoğunluğa
bağlı); CHT için katı bölge gerekecek mi; efüzyon/küçük soğutma delikleri çözülecek mi, modellenecek mi. Geometri
incelemesini (bölge/yüz tanıma, periyodik çift, en küçük boşluk) bu sırada araçla yapıp rapor edebilirsin. Önerin
"önce kaba ağ + kalite denetimi" olabilir, ama kullanıcı kararı olan girdileri sen seçme.

### Onay gerektiren adımlar
Yok (bu skill yalnız okur ve tablo üretir). `region` satırları ve BOI gövde boyutu kullanıcıya sorulur.
