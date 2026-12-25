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
| `MIMESH_TET_IGNE` | 0 | 1: kısa korunan kenarın tuttuğu ince tete kenarın yanına nokta (bölüm 5; şekil eşiği 0,11); 1'den başka artı değer: şekil eşiği |
| `MIMESH_TET_BOLGE_TASI` | 1 | tek tek inceltmede yeni tetlerin bölgesi eklemeyle taşınır (bölüm 6; ağ aynı); 0: her turdan sonra sel doldurma |
| `MIMESH_TET_KOTU_IZ` | — | 1: şekli 0,11 altındaki her tet için döküm (yer, düğüm türleri, altı kenarın boyu / korunması / halkası, tek takasın ve halka noktasının vereceği en kötü şekil) |
| `MIMESH_TET_IGNE_IZ` | — | 1: kısa kenar noktasının denediği her yer (boşluğun ve yeni tetlerin en kötü şekli, kötü tet sayıları) |
| `MIMESH_TET_ZAMAN` | — | 1: alt adım süreleri ve tur sayaçları (`izgara rezervasyon: ...`, `inceltme rezervasyon: ...`) |

`MIMESH_TET_BLOK` doldurmada yalnız rezervasyon kapalıyken etkilidir. `TetMeshOptions::reserve` aynı anahtarın kod karşılığıdır.

## 4. Neden varsayılan kapalı: kök neden ve sayılar

Ölçümler: `temel.step` (Aerojet), 2 / 4 iş parçacığı; "önce" = bu değişiklikten önceki ikili. Her sayı bir koşunun
günlüğündendir (`MIMESH_TET_ZAMAN=1`, `MIMESH_TET_KOTU_IZ=1`).

**Rezervasyonlu ağ önceki ağla aynı düzeydedir, ama başka bir ağdır.** Katmansız Aerojet'te ortogonal kalite dağılımı
aynıdır (%1: 0,328 / 0,330; %5: 0,639 / 0,652; 0,25 altı hücre: 1746 / 1712), TETQ en küçük 0,137 / 0,123, 0,1 altı tet
0 / 0, hücre 579 774 / 584 890. Fark, ağın birkaç noktasındaki tek tek hücrelerdedir; üç belirti üç ayrı yerden gelir:

1. **`aerojet_kaba` kapı vakası (0,1 altı tet 11 -> 19, MESH INVALID): çok kısa sınır kenarı.** 19 tetin 11'i iki ağda
   da aynı tettir (dört sınır düğümü, iki sınır yüzü; 0,0635 boyunda bir sınır kenarının iki iğne üçgeni arasındaki
   "kulak" tetler, şekil 0,080-0,099; hiçbir ekleme sırası bunları değiştirmez). Kalan 8 tet tek bir yerdedir:
   (67,9; 55,9; -20,8) noktasında boyu 0,0298 olan bir sınır kenarının (boyut alanı orada 1,0) çevresindeki yelpaze.
   Kısa kenarı e, en uzun kenarı L olan bir tetin şekli en çok kök(6) e / L'dir; yelpazenin öbür düğümleri 1,3-1,5
   uzaktaysa şekil 0,038-0,055 olur ve hiçbir takas ya da uzak nokta taşıması bunu düzeltmez (`chainFix`: kısa kenar
   korunuyor, öbür kenarların halkası 4-11 tet ve her yeniden üçgenleme yine kısa kenarı içerir; `ringSplit`: halka
   merkezindeki nokta 0,033-0,051 verir, "yeni tetlerin hepsi 0,11 üstü" koşulunu sağlayamaz; `shapeSmooth`: serbest
   düğüm yok ya da uzakta). Önceki sürümün ağında aynı kenarın 0,30-0,44 yakınında rastlantıyla üç iç nokta vardır
   (boyut alanı 1,0 iken; ızgara noktaları sınır düğümüne 0,9 h'den, inceltme noktaları 0,5 h'den yakına konmaz, ODT
   onları oraya taşımış) ve yelpaze tetleri 0,111-0,160'tır. Yani kapının geçmesi nokta yoğunluğuna değil, bir kısa
   kenarın yanına nokta düşüp düşmediğine bağlıydı; `MIMESH_TET_BLOK=1/4/16` ile de düşmüyordu. **Tet ölçüsü düzeltilebiliyor**
   (bölüm 5, `MIMESH_TET_IGNE=1`): adım açıkken 0,1 altı tet sayısı varsayılan sırada 11, rezervasyonla 11 (kapalıyken
   19), `BLOK=4` ile 11 (17), `BLOK=16` ile 11 (20), `BLOK=1` ile 13 (13; kalan ikisi 0,093-0,098, aynı kenarda);
   rezervasyonlu kaba ağ geçerli. Adım varsayılan kapalıdır (çokyüzlü ağın OQ sayıları her vakada iyileşmiyor; bölüm 5).
2. **`aerojet_bl` (yerel onarımda takılan 1 geçersiz yüz): tet kalitesi değil, katman kapağı.** Geçersiz hücre
   (93,5; 48,5; 20,0) noktasında, 6 yüzlü bir katman hücresi ile 15 yüzlü çekirdek hücresinin arasındadır; yakınında
   (2 birim içinde) şekli 0,11 altında tohumsuz tet yoktur. Önceki ağda katman birleşiminden sonra 8 geçersiz yüz
   kalır ve `[AUTO-BL]` yerel onarımı hepsini giderir (7 -> 0); rezervasyonlu ağda 1 kalır ve onarım 28 geçişte onu
   gideremez (iki kurulumda da). Tet adımının düzeltebileceği bir kusur bulunmadı; açık, yerel onarımın bu
   yapılandırmadaki dayanıklılığıdır (`polyMesher.cpp`, tet adımının dışında).
3. **Katmansız Aerojet'te OQ en küçük 0,1411 -> 0,0631: aynı yerdeki tek hücre.** İki ağda da en kötü hücre aynı
   yerdedir: (74,2; 53,3; 22,0), hacmi 1,3e-12 / 1,0e-12 m^3, 10 yüzlü; çevresindeki sınır tetleri iki ağda aynıdır
   (şekil 0,37-0,83), fark bir iç noktanın yerindedir. Dört ekleme sırasının OQ en küçüğü: varsayılan 0,141 (0,20 altı
   5 hücre), `BLOK=1` 0,176 (8), `BLOK=4` 0,177 (6), rezervasyon 0,063 (9): bu ölçüt sıradan sıraya bu kadar oynar.

**Sonuç.** (1) giderildi; (2) tet adımının dışında; (3) ölçütün kendi oynaklığı. "Hiçbir vakada hiçbir ölçüt
kötüleşmesin" koşulu başka (eşdeğer) bir ağla sağlanamadığı için anahtar kapalı kalır. Açılabilmesi için gerekenler:
katman birleşimi yerel onarımının rezervasyonlu `aerojet_bl` ağındaki tek geçersiz yüzü gidermesi, ve kabul
karşılaştırmasının tek hücreye bağlı OQ en küçüğü yerine dağılıma (yüzdelikler, 0,20 altı sayısı için tolerans)
bakması.

**Kazanç (kapalı kaldığı için alınmayan).** Aerojet TET, 4 iş parçacığı, art arda iki tur (makine yüklü): önceki yol
33,3 / 31,8 s, rezervasyon 24,7 / 28,2 s; inceltme 8,9 / 8,6 s -> 4,2 / 4,8 s, ızgara ekleme 7,2 / 7,0 s -> 4,8 / 6,0 s.

**Denenip bırakılan: aynı ağı veren "öngörülü" tek tek ekleme.** İnceltmenin sıradaki 1024 adayı için yürüyüş ve
boşluk donuk ağda bütün iş parçacıklarında önceden bulundu, eklemeler yine sırayla yapıldı; okuduğu tetler
değişmemiş bir ekleme (665 207 adayın eklenen 144 270'inin 135 231'i) aramayı atlayıp yalnız `insert()`'in ikinci
yarısını çalıştırdı. Ağ bayt bayt aynı kaldı, ama süre düşmedi (inceltme 8,6-8,9 s yerine 8,5-10,8 s): sırayla yapılan
yarı (yürüyüş, yeni tetlerin yazılması) bellek erişimine bağlıdır ve arama onun önbelleğini ısıtıyordu. Kod alınmadı.

Diğer sınırlar:

- İlk sınır Delaunay'ı (`delaunay`) ve sınır kurtarma (`sinir`) seridir; ODT bu değişikliğin dışındadır.
- İnceltmede yeni yuvaya düşen tetlerin bölgesi tur sonuna dek bilinmez sayılır (önceki tek tek eklemenin davranışı
  korunmuştur; nokta yoğunluğu buna bağlıdır: rezervasyonla 1. turda 151 939, tek tek 144 270 nokta eklenir).
  `MIMESH_TET_REZERV_BOLGE=1` bunu kaldırır, ağ daha yoğun olur.
- Yürüyüşü hedefe varamayan aday (korunan yüzün arkası) o turda atlanır; doldurmada böyle noktalar sonda tek tek eklenir.
- Rezervasyon kapalıyken de etkin olan, ağı değiştirmeyen hızlandırmalar: statik süzgeç, inceltme adaylarının paralel
  toplanması, yakınlık ızgarasının (`MultiGrid`) düz tablosu, bölgelerin taşınması (bölüm 6).

## 5. Kısa korunan kenarın tuttuğu ince tet (`Delaunay3::needleSplit`; varsayılan KAPALI)

İnce tet onarımının (`mm_tetmesh.hpp`: taşıma, `chainFix`, `ringSplit`) dördüncü adımı. Üç adımdan sonra hâlâ şekli
0,11 altında kalan (ve tohum düğümü olmayan) bir tetin en kısa kenarı korunan bir kenarsa ve kök(6) e / L < 0,22 ise
(tet o kenar yüzünden kötü), tetin içine, kısa kenarın ortasından karşı kenarın ortasına giden doğru parçası üzerinde
bir nokta eklenir (olağan kısıtlı Delaunay eklemesi; korunan yüz ve kenarlar yerinde kalır). Parçanın 0,5 / 0,35 /
0,25 / 0,18 / 0,12 / 0,08'i denenir; kısa kenara 3 e'den yakın yer denenmez (yüzeye o kadar yakın nokta kendi ince
tetini yapar: 0,0635'lik kenarların "kulak" tetleri bu yüzden olduğu gibi kalır). Bir yer ancak yeni tetlerin en kötü
şekli boşluktakilerin en kötüsünden büyükse ve 0,11 altı tet sayısı artmıyorsa kabul edilir; en az kötü tet, sonra en
iyi en kötü şekil veren yer seçilir. Yeni nokta serbesttir, sonraki turda `shapeSmooth` onu taşıyabilir.

Onarımın ilk üç adımından sonra böyle tet kalmayan ağ adım açıkken de değişmez (sektor, kutu_300k, kutu_1M, aerojet,
aerojet_bl: bayt bayt aynı). Ölçülen etkisi (aerojet_kaba, katmansız):

| vaka | ekleme sırası | adım | 0,1 altı tet | TETQ en küçük | OQ en küçük | OQ < 0,10 | OQ < 0,20 |
|---|---|---|---|---|---|---|---|
| perf seti (minSize 1,0), 4 iş parçacığı | varsayılan | kapalı | 19 | 0,0376 | 0,0359 | 4 | 20 |
| perf seti (minSize 1,0), 4 iş parçacığı | varsayılan | açık (2 nokta) | 11 | 0,0800 | 0,0349 | 6 | 18 |
| kapı vakası (swirler 1,5), 2 iş parçacığı | varsayılan | açık (0 nokta) | 11 | 0,0801 | — | — | — |
| kapı vakası, 2 iş parçacığı | `MIMESH_TET_REZERV=1` | kapalı | 19 | — | — | — | — |
| kapı vakası, 2 iş parçacığı | `MIMESH_TET_REZERV=1` | açık | 11 | — | 0,0628 | 4 | 16 |
| kapı vakası, 2 iş parçacığı | `MIMESH_TET_BLOK=4` | kapalı | 17 | 0,0366 | — | — | — |
| kapı vakası, 2 iş parçacığı | `MIMESH_TET_BLOK=4` | açık | 11 | — | — | — | — |
| kapı vakası, 2 iş parçacığı | `MIMESH_TET_BLOK=16` | açık | 11 | — | — | — | — |
| kapı vakası, 2 iş parçacığı | `MIMESH_TET_BLOK=1` | açık (0 nokta) | 13 | — | — | — | — |

(— : o koşuda not edilmedi.) Adım tet ölçüsünü ekleme sırasından bağımsız kılar (0,1 altı tet hep 11-13: kalanlar
0,0635'lik kenarların kulak tetleri), ama çokyüzlü ağın ortogonal kalitesi tet şekliyle birlikte iyileşmez: perf
vakasında OQ < 0,10 hücre sayısı 4 -> 6, en küçük 0,0359 -> 0,0349 (en kötü hücreler iki ağda da aynı yerde, kulak
tetlerinin hücreleri; eşiğin iki yanına geçen hücreler değişiyor). "Hiçbir ölçü kötüleşmesin" koşulu sağlanmadığı
için varsayılan kapalıdır; rezervasyon ya da başka bir ekleme sırası açılacaksa birlikte açılması gerekir.

## 6. Tek tek inceltmede bölgelerin taşınması (ağ aynı)

Tek tek inceltme her turdan sonra bölgeleri sel doldurmayla (`classifyTets`) yeniden buluyordu. Artık her eklemenin
yeni tetleri (`Delaunay3::trackMade` / `lastMade`) boşluğun bölgesini ayrı bir dizide alır (aday sınamasının okuduğu
`region` dizisi eskisi gibi kalır); tur sonunda `regionsConsistent` ile denetlenir, tutarsızsa sel doldurma çalışır.
Aerojet, 4 iş parçacığı: turların `bolgeler` adımı 0,42 + 0,59 s -> 0,04 + 0,05 s. `isProtectedFace` kümeye sormadan
önce düğüm maskelerine bakar (aynı yanıt). Kapatma: `MIMESH_TET_BOLGE_TASI=0`.

## 7. Boyut alanı geri çağrısının payı (araştırma raporu madde 7: yapılmadı)

Aerojet TET adımı gdb ile örneklendi (0,15 s arayla bütün iş parçacıklarının yığını; çalışan iş parçacığı örnekleri):
4 iş parçacığında 129 örneğin 10'u (%7,8), 1 iş parçacığında 115 örneğin 6'sı (%5,2) boyut geri çağrısındadır
(`SizeField::eval` / `GradedSize::search` / `KdTree::nearest`); toplam 244 örnekte 16 (%6,6). Örneklerin 9'u `izgara`
adımındadır (hücre bölme kararı ve nokta boyutu), 7'si inceltmenin yeni nokta boyutlarında. Pay TET'in %10'unun
altında olduğu için önbellek yapılmadı.
