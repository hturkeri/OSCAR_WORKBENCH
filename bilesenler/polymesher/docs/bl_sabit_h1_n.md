# Sabit ilk yükseklik ve sabit katman sayısı (`layerConstant`)

Uçak dış akışı gibi durumlarda istenen sınır tabakası: ilk hücre yüksekliği `h1` tüm yüzeyde aynı (mikron
düzeyine inebilir) ve **her duvar düğümünde aynı katman sayısı `N`**. Köşede, firar kenarında, kanat-gövde
birleşiminde ya da dar aralıkta katman düşürülmez, sütun sonlandırılmaz; değişebilen tek şey sütunun büyüme oranıdır.
Literatür taraması ve yöntemlerin karşılaştırması proje notlarındadır (AFLR3 / T-Rex / Fluent / STAR-CCM+ / snappy
`h1`'i korur ama `N`'yi yerel olarak düşürür; `layerConstant` bunun yerine büyüme oranını düşürür).

## Varsayılan (2026-12-10)

`layerConstant` artık varsayılan olarak açıktır: `layers ...` satırında `firstHeight`, `firstHeightRel` ya da
`lastRatio` varsa ve yöntem BL-önce ise sabit h1 + sabit N uygulanır (`lastRatio` verilmeden: her yerde `growth`).
`transition` / `aspectRatio` modlarında (yerel h1) ve eski yöntemde kapalı kalır. Eski sonlandırma kuralları için
`layerConstant off`. GUI'de yeni projenin varsayılanı: kalınlık modu "ilk yükseklik: hücre boyuna oran" 0.05, kutu
işaretli (son katman / L_b 0.4, en büyük r 1.5); GUI `layerConstant on|off` satırını her zaman yazar. Eski projeler:
kalınlık modu ilk yükseklik / son katman oranı ise açık, geçiş oranı / en-boy oranı ise kapalı yüklenir. Periyodik
çift tanımlı projede (eski yöntem zorunlu) hücre boyuna oran modu kullanılamaz: ilk yükseklik ya da geçiş oranı seçin.

## cfg

```
layers n 30 firstHeight 0.005 patches govde kanat        # h1 mutlak (geometri biriminde; scale 0.001 ise 5 µm)
layers n 30 firstHeightRel 0.002 patches govde kanat     # h1 = 0.002 x duvar hücre boyu (L_b medyanı), TEK değer
layerFirstHeightRef median                               # firstHeightRel referansı: median (varsayılan) | min | mean
layerConstant on lastRatio 0.4 maxGrowth 1.5             # sabit h1 + sabit N
```

- `firstHeightRel <f>`: `h1 = f x L_ref`, `L_ref` katmanlı duvar düğümlerinin yerel taban ölçüsü `L_b`'nin medyanı
  (ya da en küçüğü / ortalaması). Bir kez hesaplanır; `h1` yüzey boyunca değişmez. Günlükte
  `firstHeightRel ... = h_1 ...` satırı gerçek değeri yazar, `polyMesher_kayit.json` içinde `firstHeightUsed`.
- `layerConstant on`: kalınlık modu `firstHeight`, `firstHeightRel` ya da `lastRatio` olmalı (yerel `h1` veren
  `transition` / `aspectRatio` modlarıyla açık hata). Yalnız `layerMethod first`.
  - `lastRatio <oran>`: son katman ≈ `oran x L_b` olacak biçimde her sütunun büyüme oranı
    `r = (oran L_b / h1)^(1/(N-1))`, `r >= 1`. Verilmezse her yerde `growth`. `layers ... lastRatio h1 oran` modunda
    o modun oranı kullanılır.
  - `maxGrowth <g>`: sütun büyüme oranının üst sınırı (0: yok). `layerDetGuard` açıkken (varsayılan) checkMesh
    determinantı için bu sınır aşılabilir; mikron düzeyinde `h1` ile sınırın geçerli olması için `layerDetGuard off`.
  - `sharpEdges drop|keep`: keskin iç köşede (`bl_keskin_kenar_basamak.md`) `drop` (varsayılan) `h1`'i korur, üst
    katmanları düşürür; `keep` orada da `N` katman bırakır ve `h1`'in altına sıkıştırır (`PM_BL_CONST_DROP=0` ile aynı
    kural). `keep` ile köşedeki hücreler kalite sınırını aşabilir ve onarım aşaması uzayabilir.

## Davranış

| Durum | Önceki BL-önce | `layerConstant on` |
|---|---|---|
| Dar aralık (`[18]` sıkıştırma) | orantılı küçülme, taban, sonlandırma | `h1` ve `N` kalır, `r` 1'e kadar iner |
| `N x h1` bile sığmıyor | sonlandırma / basamak | `N` eşit katman (`h1`'in altında), `first-height-conflict` kaydı |
| Emniyet payı `c` aralıktan büyük | `gap-no-room` → sonlandırma | pay aralığın en çok yarısı, `N` katman |
| Keskin kenar (`q < cos(layerTerminateAngle)`, `q > 0`) | sütun yok | v35: sütun yok; ona bağlı, `N x h1` sığmayan sütunlar `h1`'i korur ve üst katmanları düşürür (basamak, `bl_keskin_kenar_basamak.md`). `sharpEdges keep`: v34 (sütun var, en ince yığın `N x h1`, komşular rampayla) |
| Pinch bölgesi, `squeezeEnd`, geçerlilik turunda 4. vuruş | sonlandırma | yok; sütun %60 inceltilir (önce büyüme, sonra eşit sıkıştırma) |
| İyileştirici | 1. seviye noktaları aday | 1. seviye noktaları sabit (`h1` korunur) |

Kalan istisnalar (günlükte sayılır, `columns without any direction`): yönü hiç olmayan sütunlar, yani karşıt
normalli bıçak kenarı (sıfır kalınlıklı keskin firar kenarı) ve BL'siz üç sınırın köşesi. Bunlar için yelpaze
sütunları sonraki adımdır.

Günlük satırı (BL aşaması):

```
layerConstant: h_1 0.005, N 15 on 143817 of 143817 columns (142140 as requested, 1677 with a lowered growth,
  0 compressed uniformly below h_1, 0 sharp-edge columns kept); growth 1.1258 .. 1.5000; 0 columns without any direction ...
```

Son ağdaki `layers on <yama>: ... with all N layer cells, 0 transition, 0 without a layer cell` satırı katman
sayısının her yerde korunduğunu gösterir.

## GUI

Sınır tabakası paneli: kalınlık modu "ilk yükseklik: hücre boyuna oran" (`firstHeightRel`) ve
"Sabit h1 ve sabit katman sayısı" kutusu (son katman / L_b oranı, en büyük büyüme oranı). Gelişmiş bölümünde "Keskin
köşede de katman düşürme" (`sharpEdges keep`). "y+ hesabı ve denetimi…" düğmesi: `yplus_ewt.md`.

## Bilinen sınırlar

- Çok dar iç köşe (10° kama ucu, `keskin_kama`): v34'e kadar `N` katman zorlanınca uçtaki hücreler kalite sınırını
  aşıyordu (ağ geçerli). v35'te keskin içbükey kenara bağlı bölgede katmanlar basamaklı düşürülür
  (`bl_keskin_kenar_basamak.md`); keskin kenarı olmayan dar aralıkta `N` katman eskisi gibi sıkıştırılır.
- Kenar ve köşe düğümlerinde (kanat-gövde birleşim çizgisi, küt firar kenarı köşeleri, kanat ucu) sütun açıortay
  yönündedir; duvara dik ilk yükseklik `h1 cos(θ/2)` olur (90° köşede 0.71 `h1`, y+ açısından güvenli taraf). Tüm
  sütunu `1/q` uzatan ofset yolu (`layerConcaveOffset on`) kanat-gövde denemesinde onarım öncesi sınır dışı hücreyi
  5'ten 119'a çıkardı; bu yüzden `layerConstant` onu açmaz. Çözüm yelpaze sütunları / yalnız ilk katmana ofset
  (sonraki adım).
