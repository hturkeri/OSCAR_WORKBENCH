# Yüzey aşamasının iki geçişi: ölçüm ve sonuç (yol haritası 3.3, 2026-12-22)

Kapsam: SURFACE aşamasında birinci geçişin (boyut alanı için ilk yüzey ağı) maliyeti kısılabilir mi. Bütün sayılar bu
çalışmada ölçüldü (Aerojet 45° sektör: 167 yüz, 545 eğri; `mesher mimesh` 245 k / 560 k üçgen). Süre ölçümleri paylaşılan
bir makinede alındı (yük ortalaması 3–9); kesin karşılaştırmalar callgrind komut sayısıdır.

## İkinci geçiş birinci geçişten ne okur (`polyMesher.cpp`, `runPass1`)

Varsayılan `faceSizing auto`:

1. `sPts` / `sH`: her geçiş-1 düğümünde **gerçekleşen** ortalama kenar boyu (istenen boyut değil).
2. `faceH`: her CAD yüzünün iç düğümlerindeki `sH` değerlerinin alt çeyreği (P25); komşu yüzler arasında `faceSizeRatio`
   ile sınırlanır (düzlemsel yüzlerin P25'i de bu sınırlamaya girer).
3. `planar`: `Plane` olmayan yüzlerde geçiş-1 üçgenlerinin eş düzlemlilik sınaması.
4. `curveP` / `curveH`: düzlemsel–eğri yüz arası eğrilerde eğri düğümlerindeki `sH`'nin P25'i.
5. `graded` kaynakları: eğri yüzlerin bütün geçiş-1 düğümleri (değer `faceH`) ve bütün eğri düğümleri (`curveH` ya da `sH`).
6. İsteğe bağlı yerel alan (`buildSurfField`, `pm_surf.hpp`): geçiş-1 ağı taşıyıcıdır (Dijkstra kenar grafı, ara değerleme).

Yani geçiş-1 ağının yalnız düğüm sayısı değil, **düğüm konumları ve kenar boyları** da ikinci geçişe girer.

## Neden hiçbir yüz yeniden kullanılamıyor

- Eğri yüz: geçiş 1 eğrilik + sınırdan yayılma alanıyla, geçiş 2 yüz başına tek boyutla (P25) ağlanır; alan farklıdır.
- Yalnız düzlemlerden oluşan kutu (`run/accept/kutu_bl_yok`, maxSize 2): geçiş 1 2424, geçiş 2 2462 üçgen. Kaynak değeri
  istenen 2.0 değil gerçekleşen ortalama kenar boyudur (yüz P25: 1.88–1.91); ikinci geçiş eğrilerde bu küçük değeri ister,
  yüz içinde de doğrusal aktarım yerine kenarlardan `growthRate` ile büyür. Bu bir hata değil, yöntemin kendisidir;
  değiştirmek bütün ağları değiştirir.

## Birinci geçişi ucuzlatmak ağı değiştirir

Deney (geçiş 1'de düzgünleştirme turu sayısı; geçiş-1 üçgen sayısı hep 244 682):

| geçiş-1 tur | geçiş-1 2B [s] | son yüzey üçgeni | fark |
|---|---|---|---|
| 4 (bugünkü) | 1.75–2.6 | 559 658 | – |
| 2 | 1.39 | 546 532 | −2.3 % |
| 1 | 1.41 | 532 404 | −4.9 % |
| 0 | 0.83 | 512 728 | −8.4 % |

P25 gerçekleşen kenar boyuna bağlı olduğu için geçiş-1 ağının kalitesi son ağın boyutunu kaydırır. Bu yüzden varsayılan
davranışa dokunan ya da isteğe bağlı bir "hızlı geçiş 1" eklenmedi. Gmsh çekirdeğinde geçiş 1 için `Mesh.Algorithm` 5:
30.5 → 24.3 s, son yüzey 535 368 → 554 350 üçgen (+3.5 %); 1: 50.3 s. O da eklenmedi.

## Yapılan: tri2d'de tekrar atlama (bayt bayt aynı)

`mm_tri2d.hpp` `flipAll` / `smooth`: sonucu önceki denemeyle aynı olacağı kanıtlı denemeler (ilgili noktaların konumu,
metriği ve üçgenleri o zamandan beri değişmemiş) yeniden hesaplanmaz. `MIMESH_TRI2D_ATLAMA=0` eski davranış.
Callgrind, Aerojet yüzey koşusu (PM_STOP_REGIONS): toplam 46.20 → 43.30 milyar komut (−6.3 %), `tri2d::run` −8.7 %,
`smooth` −12.6 %, `flipAll` −23 %. Yüzey kaydı `veri_sha256` aynı (Aerojet 1 ve 4 iş parçacığı, 745 k üçgenli ince
Aerojet, kanat); tam ağ `ayni` (sektor, kutu_20k, kutu_300k, aerojet_kaba, aerojet).

## Büyük modelde SURFACE (ölçüm, 1 iş parçacığı, yeni ikili)

| son yüzey üçgeni | geçiş 1 (üçgen) | geçiş 1 [s] | geçiş 2 [s] | SURFACE CPU [s] | REGIONS [s] |
|---|---|---|---|---|---|
| 559 658 | 244 682 | 1.9 | 3.4 | 6.3 | 1.0 |
| 745 380 | 381 226 | 3.4 | 5.2 | 9.8 | 1.1 |
| 1 225 440 | 618 900 | 5.9 | 9.0 | 16.4 | 1.9 |

Geçiş 1, SURFACE CPU süresinin %30–36'sıdır; görev tanımında verilen 84 s'lik tam Aerojet koşusuna göre SURFACE payı %8 dolayındadır (tam koşu burada yük altında ölçüldü: 204–246 s, bu yüzden pay için kullanılmadı).

## Kalan adaylar (yapılmadı)

- `BoundaryInterp::at` (geçiş 1, sınırdan yayılma): yüzey koşusu komutlarının %4.3'ü; hücre listelerini üçgen–hücre
  kesişimine göre daraltmak aynı sonucu verir.
- `faceSize` Distance alanı (`KdTree::nearest`): %8.8; geri çağrı `min(lc, faceH)` aldığı yüzlerde aramayı `faceH`'ye
  karşılık gelen uzaklıkla sınırlamak aynı sonucu verir ama boyut geri çağrısı arayüzünü değiştirir.
- `GradedSize::search` (geçiş 2, düzlemsel yüzler): %22.5.
- Geçiş 1'i tümden kaldırmak `faceH` tanımını (gerçekleşen yerine istenen boyut) değiştirmeyi gerektirir: ürün kararı.
