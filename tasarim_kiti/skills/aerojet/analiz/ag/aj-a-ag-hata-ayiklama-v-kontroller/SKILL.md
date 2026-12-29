---
name: aj-a-ag-hata-ayiklama-v-kontroller
description: "Ağ hata ayıklama ve iyileştirme: Kontroller. Başarısız ya da kalite sınırı dışı polyMesher ağında kök nedeni iş logu, tanı bloğu ve debug raporundan bulur, ilgili cfg anahtarını cfg_key_reference ile seçip en çok 1-3 değişiklikle düzeltir ve önceki koşuyla karşılaştırır."
---

# Ağ hata ayıklama ve iyileştirme — Kontroller

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-hata-ayiklama-v-amac`, `aj-a-ag-hata-ayiklama-v-belirti-neden-ilk`, `aj-a-ag-hata-ayiklama-v-prosedur`, `aj-a-ag-hata-ayiklama-v-onay-gerektiren-ad`, `aj-a-ag-hata-ayiklama-v-sik-yapilan-hatala`, `aj-a-ag-hata-ayiklama-v-ornek-gercek-vaka`.

- Her turda tek hipotez mi denendi?
- Değişiklik seviye tanımını bozdu mu? (ör. `volumeSizeScale` değişti → diğer seviyelere de uygula ya da
  bağımsızlık çalışmasında not et.)
- Düzeltme başka ölçütü bozdu mu (`compare_runs`): hücre sayısı, BL kapsamı, süre.
- İptal edilen iş gerçekten durdu mu (`get_job`)? `cancel_job` yalnız sunucunun başlattığı işi durdurur.
