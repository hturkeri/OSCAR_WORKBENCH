---
name: aj-a-ag-hata-ayiklama-v-onay-gerektiren-ad
description: "Ağ hata ayıklama ve iyileştirme: Onay gerektiren adımlar. Başarısız ya da kalite sınırı dışı polyMesher ağında kök nedeni iş logu, tanı bloğu ve debug raporundan bulur, ilgili cfg anahtarını cfg_key_reference ile seçip en çok 1-3 değişiklikle düzeltir ve önceki koşuyla karşılaştırır."
---

# Ağ hata ayıklama ve iyileştirme — Onay gerektiren adımlar

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-hata-ayiklama-v-amac`, `aj-a-ag-hata-ayiklama-v-belirti-neden-ilk`, `aj-a-ag-hata-ayiklama-v-prosedur`, `aj-a-ag-hata-ayiklama-v-kontroller`, `aj-a-ag-hata-ayiklama-v-sik-yapilan-hatala`, `aj-a-ag-hata-ayiklama-v-ornek-gercek-vaka`.

- Her yeni hacim ağı koşusu, `tune_mesh` (birden çok koşu demektir) ve `debug="full"` koşusu.
- Kalite sınırını gevşeten değişiklikler: `maxNonOrtho` > 70, `checkMeshLimits off`, `layerDetGuard off`.
- BL stratejisini değiştiren değişiklikler (katman sayısı, h1, bir yamadan katmanı kaldırmak).
- Çalışan bir işi `cancel_job` ile durdurmak (kullanıcının başlattığı iş olabilir).
