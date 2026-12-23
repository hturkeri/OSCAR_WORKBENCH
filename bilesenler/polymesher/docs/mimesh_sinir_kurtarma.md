# MiMesh tet: sınır kurtarmanın son çaresi ve sınır yanı tet kalitesi

Kapsam: `mimesh/mm_tet.hpp` (`harvestConformity` ve yardımcıları), `mimesh/mm_tetmesh.hpp` (yerinde ODT hedefi,
kurtarma noktalarının serbest bırakılması). Girdi yüzey ağı (BL kapağı dahil) hiçbir yolda değişmez; eklenen her nokta
hacmin içindedir. Sonuç iş parçacığı sayısından bağımsızdır (bu adımlar sıralı çalışır).

## Neden

Kaba katmanlı Aerojet'te (`aerojet_kaba_bl`) tet aşaması "sinir kurtarilamadi" ile duruyordu. Takılı kalan girdi
kenarları iki türdü:

1. Düz periyodik duvarın dış kabuk (hull) kenarları: uç noktaları yuvarlama düzeyinde aynı düzlemde, kenar hiçbir tet
   yüzünü kesmiyor (kesişim sayısı 0), ama tet ağında da yok. Tek bir kabuk kenarı çevirmesi yetmiyor.
2. Çok ince yelpaze üçgenlerinin (0,066 x 1,27 boyunda) uzun kenarları: çevirmeler ve iç Steiner noktaları kenarı
   getirmiyor; eski "nokta sırası" yolu da doğrusal dizilmiş noktalar ve sıfır hacimli tetler bırakıyordu.

## Ne eklendi

| adım | işlev | ne yapar |
|---|---|---|
| kabuk yürüyüşü | `recoverEdgeOverHullWalk`, `peelHullTet` | Düz kabuk yüzlerinde a'dan b'ye yürür; kesilen kabuk kenarlarını (dörtgen kesin dışbükeyse) çevirir, yassı tek kabuk tetini soyar. |
| uyumlu kurtarma | `conforming` (lambda), `segmentHits`, `addSteinerAt`, `splitEdgeAt`, `trianglePiercings`, `facesAmong` | Eksik kenarın tet ağını kestiği yerlere ve eksik üçgeni delen tet kenarlarına yüzey ÜSTÜNDE geçici nokta koyar; kenar parçaları ve üçgen parçaları tet ağında oluşur. |
| noktayı yüzeyden ayırma | `partVertex`, `slideVertex` | Her geçici yüzey noktası iç / dış kopyaya ayrılır, kopyalar yüzeyden içeri kaydırılır, aradaki boşluk noktayı kullanmayan bir çokgen üçgenlemesi üstüne tetlerle doldurulur. Sonunda girdi üçgenleri bölünmemiş olarak tet yüzüdür. Biri bile başarısızsa bütün deneme geri alınır. |
| sadeleştirme | `collapseInner` | Kurtarma bittikten sonra, çevresinde şekli 0,1 altında tet bırakan iç kurtarma noktası bir komşusuna birleştirilir (kenar çöktürme); yalnız en kötü tet iyileşiyorsa ve kötü tet sayısı artmıyorsa. |
| ODT hedefi (varsayılan kapalı) | `mm_tetmesh.hpp` yerinde ODT | Sabit (sınır / tohum) köşesi olan tetin hedefi çevrel küre merkezi yerine ağırlık merkezidir (sınır yanında çevrel merkez hacmin dışına düşebilir). |
| serbest kurtarma noktaları (varsayılan kapalı) | `mm_tetmesh.hpp` yerinde ODT ve `shapeSmooth` | Kurtarma Steiner noktaları sabit kalmaz; diğer iç noktalar gibi taşınır. |

Varsayılan sıra: çevirmeler -> eski stratejiler (halka noktası, nokta sırası, yüz noktası) -> yalnız hâlâ eksik kenar /
üçgen kaldıysa (koşu eskiden burada "sinir kurtarilamadi" ile biterdi): kabuk yürüyüşü + kalanların hepsi için toplu
uyumlu kurtarma + sadeleştirme. Eski stratejilerin kurtardığı ağlar bu yüzden bit düzeyinde aynı kalır (ölçüm:
`kutu_300k`, `aerojet`, kapıdaki `aerojet_kaba`).

`MIMESH_TET_KURTARMA_ERKEN=1` ile sıra: çevirmeler -> kabuk yürüyüşü -> kenar başına uyumlu kurtarma -> (olmazsa) eski
stratejiler -> toplu uyumlu kurtarma -> sadeleştirme (her koşuda). Zor girdide kurtarma birkaç kat hızlıdır (kaba
katmanlı Aerojet tet girdisinde 10,4 s yerine 1,5 s), ama eski stratejilerin de kurtarabildiği ağları değiştirir:
kapıdaki `aerojet_kaba` bu kipte geçersiz ağ verdi (ortogonal kalite en az 0,0387 yerine -0,0631), bu yüzden varsayılan
değildir.

Yöntem kaynağı: George, Borouchaki, Saltel (2003) "Ultimate robustness in meshing an arbitrary polyhedron";
Chen ve ark. (2017) sınır kurtarmanın ikinci adımı.

## Anahtarlar (ortam değişkeni)

| değişken | etkisi |
|---|---|
| `MIMESH_TET_KURTARMA_ESKI=1` | Kabuk yürüyüşü, uyumlu kurtarma ve sadeleştirme kapalı (eski kurtarma). |
| `MIMESH_TET_KURTARMA_ERKEN=1` | Yeni adımlar eski stratejilerden önce denenir (yukarıdaki ikinci sıra). |
| `MIMESH_TET_STEINER_SADELESTIR=0` / `=1` | Sadeleştirme hiç / her koşuda (varsayılan: yalnız son çare gerektiğinde). |
| `MIMESH_TET_STEINER_SERBEST=1` | Kurtarma noktaları ODT / yumuşatmada serbest (varsayılan: sabit). |
| `MIMESH_TET_ODT_SINIR=1` | Sınır yanı tetlerde ODT hedefi ağırlık merkezi (varsayılan: çevrel küre merkezi). |
| `MIMESH_TET_KURTARMA_IZ=1` | Uyumlu kurtarma vazgeçtiğinde nedenini yazar (1-3 kenar parçası, 4-9 üçgen, 10 nokta ayrılamadı, 11-12 son denetim). |

`MIMESH_TET_ZAMAN=1` ile tet çıktısında "kotu tet dokumu" satırı: şekli 0,1 altındaki tetlerin köşe türüne göre sayısı
(Y sınır, T tohum, K kurtarma noktası, I iç nokta) ve türün en kötü değeri.

Rapor satırı: `[MIMESH-TET] ... son care (uyumlu kurtarma): N kenar, M ucgen, K yuzey noktasi ayrildi; duvar duzlemi
kenar cevirme H` ve `kurtarma noktasi sadelestirme: ...`.

Son iki satır (ODT hedefi, serbest kurtarma noktaları) varsayılan olarak kapalıdır: kaba katmanlı Aerojet'in iki tet
girdisinde şekli 0,1 altındaki tet sayısını düşürmedi (270'e karşı 272 ve 269; tohumsuz girdide 111'e karşı 104 ve
105), katmansız vakaların ağını ise değiştiriyor.

## Bilinen sınırlar

- Tek taraflı (kabuk üstündeki) nokta ayrılırken yeni bir köşe numarası kullanılır; eski numara hiçbir tete bağlı
  olmadan nokta listesinde kalır. `collapseInner` ile çıkarılan nokta da öyle.
- İnce yelpaze üçgenine (kısa kenar 0,066, uzun kenar 1,2-1,3) oturan tetin şekli üçgenin kendisiyle sınırlıdır; bu
  tetler 0,07-0,10 aralığında kalır.
- Eski stratejiler önce çalıştığında toplu uyumlu kurtarma her girdiyi çözmez: birim testindeki ince sektör ailesinin
  41. varyantı yalnız `MIMESH_TET_KURTARMA_ERKEN=1` ile kurtarılıyor.
- İnce tet pertürbasyonu (araştırma raporu madde 5) uygulanmadı.
