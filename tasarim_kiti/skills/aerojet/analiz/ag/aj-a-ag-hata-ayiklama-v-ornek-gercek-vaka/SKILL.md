---
name: aj-a-ag-hata-ayiklama-v-ornek-gercek-vaka
description: "Ağ hata ayıklama ve iyileştirme: Örnek (gerçek vaka notu: AeroJET S120). Başarısız ya da kalite sınırı dışı polyMesher ağında kök nedeni iş logu, tanı bloğu ve debug raporundan bulur, ilgili cfg anahtarını cfg_key_reference ile seçip en çok 1-3 değişiklikle düzeltir ve önceki koşuyla karşılaştırır."
---

# Ağ hata ayıklama ve iyileştirme — Örnek (gerçek vaka notu: AeroJET S120)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-hata-ayiklama-v-amac`, `aj-a-ag-hata-ayiklama-v-belirti-neden-ilk`, `aj-a-ag-hata-ayiklama-v-prosedur`, `aj-a-ag-hata-ayiklama-v-kontroller`, `aj-a-ag-hata-ayiklama-v-onay-gerektiren-ad`, `aj-a-ag-hata-ayiklama-v-sik-yapilan-hatala`.

Belirti: `maxNonOrtho 70` ile ilk geçişte 2 hücre 72°; otomatik ikinci geçiş periyodik yüzlerde BL hatası
veriyor. Yapılan: `maxNonOrtho 70 → 75` (cfg'ye yorumla yazıldı), sonuç geçerli ağ. Bu bir sınır gevşetmedir:
kabul raporunda "70-80 bandı, 2 hücre" olarak görünmeli ve kullanıcı onayı taşımalıdır. Kalıcı çözüm adayı:
iki hücrenin yerini `tani` bloğundan bulup o bölgede yerel boyutu küçültmek.
