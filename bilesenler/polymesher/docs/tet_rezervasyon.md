# Tet adımında rezervasyonlu paralel nokta ekleme ve statik süzgeç

Kapsam: `mesher mimesh` tet adımının (TET) nokta ekleyen iki bölümü — ızgara doldurma (`izgara_dt`) ve inceltme
(`inceltme`) — ile yürüyüş / oyuk `orient3d` çağrılarının statik süzgeci. Kod: `mimesh/mm_tet.hpp`
(`Delaunay3::resRound`, `resBatch`, `insertReserved`, `staticFilter`), `mimesh/mm_tetmesh.hpp` (`meshTets`),
`mimesh/mm_predicates.hpp` (`staticOrient3d`, `staticInsphere`). `mesher gmsh` yolu etkilenmez.

## 1. Statik süzgeç (ağ aynı)

`pred::orient3d(a, b, c, d, sinir)`: `|det| > sinir` ise işaret kesindir ve hata sınırı için gereken permanent hiç
hesaplanmaz; değilse eski yol (yarı statik süzgeç, sonra tam aritmetik) çalışır. `sinir = staticOrient3d(M)`, `M` nokta
kutusunun en büyük kenarıdır (`|det| <= 6 M^3` üzerinden). Dönen değer her durumda eski `orient3d` değeridir; ağ bayt
bayt aynı kalır. `Delaunay3::staticFilter()` yalnız uzak köşeler atıldıktan sonra açılır ve sorgu noktası kutunun
dışındaysa o çağrı için kapalıdır. Kapatma: `MIMESH_STATIK_SUZGEC=0`.

## 2. Rezervasyon turları (varsayılan KAPALI; `MIMESH_TET_REZERV=1` ile açılır)

Açıkken ağ önceki sürümünkinden başka bir ağdır (aynı tet kalitesinde), iş parçacığı sayısından bağımsızdır ve koşudan
koşuya aynıdır. Kapalıyken (varsayılan) ağ önceki sürümle bayt bayt aynıdır. Neden kapalı: bkz. bölüm 4.

Blelloch ve ark. (PPoPP 2012) "deterministic reservations" düzeni:

1. **Boşluk** (paralel, ağ donuk): turdaki her nokta için yürüyüş ve oyuk (`resProbe`; kısıtlı Bowyer-Watson'ın tek tek
   eklemedeki oyuğuyla aynı kurallar). Oyuktaki her tete ve oyuk sınırının arkasındaki her tete noktanın anahtarı
   atomik "en küçük" ile yazılır (iki ayrı dizi: oyuk, halka). Anahtar = tur numarası + listedeki sıra.
2. **Rezervasyon** (paralel): bir nokta, oyuk tetlerinin hepsinde en küçük anahtar kendisininse ve halkasındaki hiçbir
   tet daha öncelikli bir noktanın oyuğunda değilse (ve tersi) kazanır. Kazananların oyukları ve halkaları ayrıktır.
3. **Sayım** (seri, kısa): kazananlara nokta numarası ve yeni tet yuvaları verilir (önce kendi oyuğunun yuvaları, sonra
   boş yuvalar, sonra yeni yuvalar), uzamsal (Morton) sırada.
4. **Ekleme** (paralel): her kazanan kendi yuvalarına yazar; komşuluklar oyuk sınırından kurulur.
5. Kaybedenler sonraki turun başına geçer.

Sonuç yalnız liste sırasına bağlıdır; hangi iş parçacığının hangi noktayı işlediği sonucu değiştirmez. Bu yüzden 1, 2
ve 4 iş parçacığı aynı polyMesh dosyalarını verir ve koşudan koşuya ağ aynıdır.

- **Izgara doldurma** (`insertReserved`): öncelik sabit tohumlu rastgele sıradır; yürüyüş, Morton eğrisinde en yakın
  eklenmiş noktanın tetinden başlar. Tur boyu 1 noktadan başlar ve sonraya kalan oranına göre büyür / küçülür
  (`resNextSize`: %30'dan fazlası sonraya kaldıysa yarıya, %12'den azı kaldıysa iki katına).
- **İnceltme**: adaylar (çevrel yarıçapı hedef boyuta göre büyük tetlerin merkezleri) eskisi gibi en büyük yarıçaptan
  küçüğe işlenir; aday toplama sabit boylu parçalarla paraleldir. Boyut ve yakınlık süzgeci (`MultiGrid`) boşluk
  adımında paralel sorulur, kazananlar için liste sırasında yeniden sorulur.
- **Bölgeler**: tetlerin hacim bölgesi eklemeyle birlikte taşınır (bir oyuk korunan yüzü geçmez, yeni tetler oyuğun
  bölgesini alır); tur sonunda `regionsConsistent` ile denetlenir, tutarsızsa eski sel doldurma (`classifyTets`) çalışır.
- **İş parçacıkları**: tur başına OpenMP bölgesi açılmaz; bir ekleme boyunca tek takım durur ve turların döngülerinden
  parça alır (`resBatch` / `resFor`). Başlamamış bir iş parçacığı beklenmez; dolu makinede yardımcı sayısı kısılır.

Eski yol (tek tek ekleme; `MIMESH_TET_BLOK` > 1 ise sabit bloklu paralel ekleme) kodda durur.

## 3. Anahtarlar (ortam değişkenleri)

| anahtar | varsayılan | anlamı |
|---|---|---|
| `MIMESH_TET_REZERV` | 0 | 1: doldurma ve inceltme rezervasyon turlarıyla; 2: yalnız doldurma; 3: yalnız inceltme; 0: önceki ekleme yolu (önceki sürümün ağı) |
| `MIMESH_TET_REZERV_PENCERE` | 2048 | inceltmede bir turun en çok aday sayısı |
| `MIMESH_TET_REZERV_BUYUME` | 8 | doldurmada tur boyu en çok (eklenen nokta sayısı / bu değer) |
| `MIMESH_TET_REZERV_BOLGE` | 0 | 1: inceltmede yeni tetlerin hepsi oyuğun bölgesini hemen alır (daha çok nokta; deneme amaçlı) |
| `MIMESH_STATIK_SUZGEC` | 1 | 0: statik süzgeç kapalı (ağ aynı) |
| `MIMESH_TET_ZAMAN` | — | 1: alt adım süreleri ve tur sayaçları (`izgara rezervasyon: ...`, `inceltme rezervasyon: ...`) |

`MIMESH_TET_BLOK` doldurmada yalnız rezervasyon kapalıyken etkilidir. `TetMeshOptions::reserve` aynı anahtarın kod karşılığıdır.

## 4. Neden varsayılan kapalı, bilinen sınırlar

- Tet kalitesi ölçütleri (TETQ gamma) rezervasyonlu ağda önceki ağla aynı düzeydedir; ama Aerojet vakalarında tet
  adımından SONRAKİ adımlar (ince tet onarımı, poly dönüşümü, katman birleşimi yerel onarımı) ağın tam hâline
  duyarlıdır: `aerojet_kaba` kapı vakası (`tests/gercek_kapi.json`, sınır: 0,1 altı tet <= 12) önceki sürümde 11 tetle
  geçer; rezervasyon açıkken 19 tet kalır ve vaka geçmez. Aynı vaka önceki sürümün kendi ekleme sırası seçenekleriyle de
  geçmez (`MIMESH_TET_BLOK=1`: 13, `=4`: 17, `=16`: 20 tet): sınır, varsayılan sıranın verdiği ağa göre ayarlıdır.
  `aerojet_bl` rezervasyon açıkken katman birleşiminden sonra onarılamayan 1 geçersiz yüzle biter (önceki sürümde yerel
  onarım hepsini giderir). Bu yüzden anahtar, sonraki adımlar ağdan bağımsız geçene dek kapalıdır.
- İlk sınır Delaunay'ı (`delaunay`) ve sınır kurtarma (`sinir`) seridir; ODT bu değişikliğin dışındadır.
- İnceltmede yeni yuvaya düşen tetlerin bölgesi tur sonuna dek bilinmez sayılır (önceki tek tek eklemenin davranışı
  korunmuştur; nokta yoğunluğu buna bağlıdır). `MIMESH_TET_REZERV_BOLGE=1` bunu kaldırır, ağ daha yoğun olur.
- Yürüyüşü hedefe varamayan aday (korunan yüzün arkası) o turda atlanır; doldurmada böyle noktalar sonda tek tek eklenir.
- Rezervasyon kapalıyken de etkin olan, ağı değiştirmeyen hızlandırmalar: statik süzgeç, inceltme adaylarının paralel
  toplanması, yakınlık ızgarasının (`MultiGrid`) düz tablosu.
