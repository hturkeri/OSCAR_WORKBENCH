---
name: aj-a-ag-hata-ayiklama-v-belirti-neden-ilk
description: "Ağ hata ayıklama ve iyileştirme: Belirti → neden → ilk hamle. Başarısız ya da kalite sınırı dışı polyMesher ağında kök nedeni iş logu, tanı bloğu ve debug raporundan bulur, ilgili cfg anahtarını cfg_key_reference ile seçip en çok 1-3 değişiklikle düzeltir ve önceki koşuyla karşılaştırır."
---

# Ağ hata ayıklama ve iyileştirme — Belirti → neden → ilk hamle

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-hata-ayiklama-v-amac`, `aj-a-ag-hata-ayiklama-v-prosedur`, `aj-a-ag-hata-ayiklama-v-kontroller`, `aj-a-ag-hata-ayiklama-v-onay-gerektiren-ad`, `aj-a-ag-hata-ayiklama-v-sik-yapilan-hatala`, `aj-a-ag-hata-ayiklama-v-ornek-gercek-vaka`.

| Belirti | Olası kök neden | İlk hamle (anahtarı `cfg_key_reference` ile doğrula) |
|---|---|---|
| cfg reddedildi | sözdizimi, olmayan yama, katman periyodik yamada | `validate_cfg` iletisini oku; `edit_cfg` ile düzelt |
| Yüzey aşamasında hata / çok uzun süre | CAD mikro kenarları, çok küçük `minSize`, ağır B-spline | `inspect_geometry` ile küçük yüzleri bul; `surfaceCleanup` (varsayılan `first`); gerekirse CAD'i düzelt |
| "periodic patches not conformal" | eksen/orijin/açı yanlış, iki yan birbirinin görüntüsü değil | `periodic` satırını ve yüz eşlemesini düzelt; CAD'de iki yanı karşılaştır |
| BL aşamasında hata, dar aralık | iki duvarın katmanları aralığı aşıyor | katman sayısını azalt; `layerKeepFirstHeight grow`; `layerGapFactor`; o yamayı `layers patches`'ten çıkar |
| Katmanlar keskin kenarda düşüyor (kapsam düşük) | keskin içbükey/dışbükey kenar, pah | `layerConstant ... sharpEdges keep` (her geometride iyi sonuç vermez; süre artabilir); kenara yerel boyut |
| Non-ortho > 70, hücreler `katman` türünde | BL sütunları eğri/keskin duvarda bükülüyor | yerel yüzey boyutunu küçült (`faceSize`); katman toplam kalınlığını azalt |
| Non-ortho > 70, hücreler `gecis` türünde | BL kapağı → çekirdek boyut sıçraması | `lastRatio`/`transition` oranını gözden geçir; `maxVolumeRatio`; `growthRate` düşür |
| Non-ortho / çarpıklık, hücreler `cekirdek` türünde | hızlı boyut geçişi, BOI kenarı | `growthRate` düşür; BOI boyutlarını kademelendir (komşu oran ≤ 2); `volumeSizeScale` |
| Hacim oranı uyarıları | BOI ile çevre arasında sıçrama | `maxVolumeRatio 10`; ara BOI ekle |
| checkMesh hataları (face-tet, determinant, içbükey hücre, ağırlık) | ince/bükük BL hücreleri, içbükey çokyüzlüler | `run_check_mesh` ile hangisi; `faceTetPolish on`; `faceTetGate repair`; `concaveFix on` (varsayılan) |
| Delik çokgen / jet kötü çözülmüş | `faceSize` `minSize`'a takılmış | `minSize` düşür; `faceSize wall_jets` küçült; delik çevresine BOI |
| Bellek / süre aşımı | fine seviyede hücre patlaması | hangi bölgenin şiştiğini bul (yüzey eleman sayısı); `narrowFaceSpread`; BOI hacmini küçült; `max_runtime_min` ver |
| "volume ... named as a body of influence" uyarısı | BOI gövdesi için `boiBody volume` satırı yok | satırı ekle (gövde akışkan olarak ağlanmış) |
