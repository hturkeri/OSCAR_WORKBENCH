# İçbükey hücreler (`concaveFix`)

Kaynak: `pm_convex.hpp` (geometri ve algoritma), `pm_convexhost.hpp` (polyMesher'a bağlantı, kabul ve geri alma).
Testler: `tests/cpp/convex_tests.cpp`, `tests/test_icbukey_hucre.py`.

## Neden

OpenFOAM `checkMesh -allGeometry`, bir yüzünün merkezi başka bir yüzünün düzleminde ya da dışında kalan hücreyi
içbükey sayar. Review15-20 kalite motoru periyodik ağlara dokunmaz ve birkaç hücre kaldığında yaptığı işin tamamını
geri alır. Bu yüzden Tur 12 (periyodik yanma odası dilimi) ağlarında hücrelerin yaklaşık %10'u içbükey kalıyordu.

Tur 12 orta ağındaki (916 bin hücre) 86.485 içbükey hücrenin ölçülen kaynağı:

- Yaklaşık %40'ı katman hücresi. Yan yana iki sütun arasında **iki** yan yüz var ve ikisi hemen hemen aynı düzlemde
  (ortanca kırılma 0,6°). Şekilde bir kusur yok, fazladan bir yüz var.
- Yaklaşık %55'i çekirdek hücresi: iki yüzü birkaç derece içe dönük.
- Kalanı duvarın keskin kenarını saran hücreler.

## Ne yapar

Son onarımdan sonra, CHECK aşamasında bir kez çalışır. Hücre eklemez ve silmez, hücre numaralarını değiştirmez.

1. **Yüz birleştirme:** aynı iki hücre arasındaki iki yüz, aradaki açı 10°'yi aşmıyorsa ve sonuç düzse tek yüz olur.
   Nokta silinmez. Periyodik yüzler eşiyle birlikte birleşir ya da hiç birleşmez.
2. **Nokta taşıma:** içbükey çekirdek hücrenin en kötü iki yüzünün noktaları küçük adımlarla kayar. Sınırdaki ve katman
   hücrelerindeki noktalar sabittir. Her adım çevredeki bütün hücre ve yüzlerin gerçek geometrisiyle yargılanır:
   içbükeylik ile kötü yüz cezasının toplamı azalmalı; 62° dikliğin (non-orthogonality), 3 çarpıklığın, 12 hacim
   oranının ya da 0,25 ortogonal kalitenin ötesindeki hiçbir değer kötüleşmemeli.

Sonuç bütün ağda ölçülür. Geçersiz yüz, sınır dışı hücre, diklik, çarpıklık, ayrışım teti, determinant,
enterpolasyon ağırlığı ya da 0,1'in altındaki ortogonal kalite sayılarından biri bile artarsa ağ eski hâline döner. Sonuç iş parçacığı sayısına bağlı değildir.

`concaveFix off` adımı kapatır. Günlük satırı: `[ICBUKEY] {"status": ...}`; debug raporunda `concaveFix`.

## Ölçüm

MiMesh, 4 çekirdekli makine. "Kapalı" ve "açık" aynı kaynağın iki koşusu; kaba ağ OpenFOAM `checkMesh` ile de
denetlendi. Süre: kaba ağda 72 sn'nin üstüne 7 sn, orta ağda toplam 145 sn'nin 13 sn'si. `concaveFix off` ile ağ eski
sürümle bayt bayt aynıdır.

| ağ | ölçü | kapalı | açık |
|---|---|---|---|
| Tur 12 orta (916 bin hücre) | içbükey hücre | 86.485 | 23.430 |
| | 2°'den çok içe dönük | 27.828 | 14.798 |
| | kötü ayrışım tetli yüz | 3.843 | 2.911 |
| | ağırlığı 0,05'in altında yüz | 46 | 32 |
| | ortogonal kalitesi 0,1'in / 0,2'nin altında hücre | 158 / 1.337 | 85 / 739 |
| | en büyük / ortalama diklik | 69,98° / 5,93° | 69,87° / 5,85° |
| | en büyük çarpıklık | 3,77 | 3,77 |
| Tur 12 kaba (556 bin hücre) | içbükey hücre | 63.030 | 20.264 |
| | kötü ayrışım tetli yüz | 1.716 | 1.432 |
| | ağırlığı 0,05'in altında yüz | 4 | 2 |
| | ortogonal kalitesi 0,1'in / 0,2'nin altında hücre | 6 / 170 | 4 / 147 |
| sektor | içbükey hücre | 1.096 | 358 |
| cad_dikis | içbükey hücre | 2.519 | 727 |
| delikli_kanal | içbükey hücre | 756 | 126 |
| basamakli_sektor_bl | içbükey hücre | 616 | 113 |
| keskin_kama | içbükey hücre | 271 | 265 |
| Aerojet kaba (`aerojet_kaba`, katmansız) | içbükey hücre | 3.735 | 2.027 |

## Çözüme etkisi

Bu düzeltme `checkMesh` hatasını azaltır; çözümün doğruluğunu ölçülebilir biçimde değiştirmedi. Tur 12 kaba ağında iki
yolla bakıldı:

- **Gradyan hatası:** bilinen bir alanın Gauss gradyanı. Doğrusal alanda hata bütün ağda %0,6, önceden içbükey olan
  hücrelerde yaklaşık %1,4 azaldı. 5 mm dalga boylu alanda değişim %0,1'in altında.
- **Soğuk akış:** `simpleFoam`, kOmegaSST, 400 iterasyon, son beş anlık çözümün ortalaması (düzeltmenin ortogonal
  kalite koruması eklenmeden önceki sürümüyle). Kararlı çözüm salınıyor: aynı ağda iki yarı-ortalama arasındaki hız
  farkı 14-16 m/s, iki ağ arasındaki fark 6,8 m/s (hızın kare ortalaması 38 m/s). Girişteki toplam basınç 6.927 ve
  7.023 m²/s²; tek ağdaki anlık değerler 6.767-7.026 arasında. Fark bu salınımdan ayırt edilemez.

## Sınırlar

- Kalan içbükey hücrelerin çoğu gerçek duvar kırıklarında ya da çok küçük yüzlerde. Orada noktalar sabittir. keskin_kama
  gibi hücrelerinin çoğu duvar kırığında olan modellerde kazanç bu yüzden küçüktür.
- Hücreyi kendi kenarlarından geçen bir kesitle bölmek de denendi: 1.914 hücrenin hiçbirinde sonuç daha iyi olmadı
  (dual hücrenin kenar halkası zikzaktır, yeni yüz düz olmaz). Bu yol koda alınmadı.
- Birleşen yan yüzler dörtgen değildir. Bu katman hücreleri arayüzün hücre türü sayımında "çokgen prizma" yerine "genel
  çokyüzlü" görünür. Katman sayımı (`pmgui/quality.py` `boundary_layer_cells`) bunları tanır ve değişmez.
