# Çok bölgeli (CHT) ağ: akışkan ve katı bölgeler tek koşuda

Durum: **v1, 2026-12-24**. Akışkan ile temas eden metalin birlikte çözüldüğü (conjugate heat transfer) vakalar için
polyMesher bir geometrinin katılarını adlandırılmış bölgelere ayırır, her bölgeye ayrı bir OpenFOAM ağı yazar ve bölgeler
arasındaki duvarı iki tarafta **aynı yüzlerle** ağlar. Akışkan tarafında ortak duvarda sınır tabakası üretilir.

Dosyalar: `pm_cht.hpp` (yönetici, denetim, çıktı), `pm_chtprep.hpp` + `mimesh/mm_cht.hpp` (CAD hazırlığı),
`pm_iface.hpp` (ortak duvarın `.pmif` kaydı). `region` satırı olmayan cfg'de bu kod hiç koşmaz.

## 1. cfg

```
geometry ikili.step
scale 0.001
mesher mimesh
minSize 0.3
maxSize 1.2
region gaz   fluid volumes 1
region metal solid volumes 2 thicknessCells 3
layers n 4 growth 1.2 transition 0.272 patches gaz_to_metal
output openfoam vaka
```

| Anahtar | Anlam |
|---|---|
| `region <ad> fluid\|solid volumes <no...>` | Bölge ve ona ait katılar (`polyMesher --list` numaraları). Her katı tam bir bölgede olmalıdır (`boiBody` katıları hariç). En az bir akışkan ve bir katı bölge gerekir. |
| `... minSize h`, `maxSize h`, `maxCellSize h` | Yalnız bu bölge için boylar (CAD birimi). Verilmezse genel değerler. |
| `... thicknessCells n` | Katı bölgede et kalınlığı boyunca hedeflenen hücre sayısı. Ulaşılan sayı ağdan ölçülüp yazılır (bölüm 3, madde 5). |
| `regionTolerance v` | Bu uzaklıktan (CAD birimi) yakın yüzler değiyor sayılır. Küçük CAD boşlukları içindir. |
| `regionCheck on` | Yalnız CAD hazırlığı yapılır ve ortak duvarlar `CHTWALL` satırlarıyla listelenir; ağ üretilmez. |

`mesher mimesh`, `output openfoam <vaka>` ve OCCT'li derleme gerekir.

**Ortak duvarın adı.** Yüzler yalnız ortak duvarı kapsayan bir yamadaysa o ad kullanılır; yama daha genişse
`<yama>_to_<komşu>`; ad verilmemişse `<bölge>_to_<komşu>`. `layers`, `faceSize` ve benzeri satırlarda bu adlar ya da
kullanıcının kendi yama adları kullanılabilir.

### Bölge önerisi ve ortak duvarların aranması (pencere, MCP)

`pmgui/bolge_oneri.py` her katı için tür ve ad önerir. Kanıt sırası: giriş / çıkış yüzü (bölge türü ya da STEP yüz adı) →
CAD adındaki sözcük (`gaz`, `fluid`, `metal`, `duvar` ...; son anlamlı sözcük belirler, `Solid` / `Katı` tek başına kanıt
sayılmaz) → bilinen akışkana değme → şekil (boştaki yüzlerin düzlüğü, kalınlık 2V/A, sarma, hacim). Şekilden gelen öneri
çoğunlukla "emin değilim" diye işaretlenir. Temas CAD gösterim üçgenlerinden ölçülür: her katının yüzeyinde 600 nokta, 0.002 x
küçük katının köşegeni kadar uzaklık. Birbirine değen akışkanlar tek bölge önerilir.

Öneri proje durumunda `regions.pending: true` ile saklanır (yalnız doğruyken yazılır). Onaylanana dek pencere ve Workbench
hacim ağı üretmez. MCP `inspect_geometry` aynı öneriyi `region_suggestion` alanında verir. CAD katıları STEP'te adsızsa
adlar `akiskan_<no>` / `kati_<no>` olur.

Pencere ortak duvarları düğmesiz arar: bölge, sınır bölgesi ya da geometri değiştikten 0.7 s sonra `regionCheck on` koşusu
ayrı süreçte başlar (`.pm_stage_duvar`). Başka bir arka uç işi başlayınca durur, bitince yeniden başlar. Hata ya da temas
yoksa nedeni panelde yazar.

## 2. Çıktı

```
vaka/constant/regionProperties            regions ( fluid (gaz) solid (metal) );
vaka/constant/gaz/polyMesh                 ortak duvar: mappedWall, nearestPatchFace, sampleRegion metal
vaka/constant/metal/polyMesh               ortak duvar: mappedWall, nearestPatchFace, sampleRegion gaz
vaka/constant/cht_ag.json                  özet (şema polymesher-cht/1): bölgeler, kalite, ortak duvar denetimi
vaka/cht_bolge/                            bölge cfg'leri, .brep ve .pmif ara dosyaları
```

Vakada önceden tek bölgeli `constant/polyMesh` varsa `polyMesh.onceki` olur. Sonra aynı vakaya tek bölgeli ağ yazılırsa
`regionProperties` ve `cht_ag.json` `.onceki` adıyla kenara alınır.

Çıkış kodu, bir bölge geçersizse ya da ortak yüzler bire bir değilse 1'dir. polyMesher fizik dosyalarını (sıcaklık sınır
koşulları, malzeme) **yazmaz**; ortak duvara `compressible::turbulentTemperatureCoupledBaffleMixed` ya da FGM çözücüsünde
`compressible::fgmCoupledTemperature` koşulu verilmelidir.

## 3. Nasıl çalışır

1. **CAD hazırlığı.** Katılar genel birleştirmeden geçer. Değen yüzler tek ortak yüz olur, kısmen örtüşenler bölünür. İç
   içe geçen katılar ve hiçbir bölgeye değmeyen bölge açık hatayla durdurulur.
2. **Boy isteği.** Her bölgenin yüzey boyları (eğrilik, bölge boyu, et kalınlığı) ayrı alınır; ortak duvar iki isteğin
   küçüğüyle ağlanır. Komşu daha ince bir boy istemiyorsa akışkan ağı tek başına ağlandığındakiyle aynıdır.
3. **Ağlama.** Önce akışkanlar (ortak duvarda sınır tabakası serbest), sonra katılar ağlanır. Sonraki bölge önceki bölgenin
   bitmiş duvar yüzlerini `.pmif` kaydından aynen alır.
4. **Bağımsız denetim.** Diske yazılan ağlar yeniden okunur: yüz sayısı, merkez, alan ve normal karşılaştırılır
   (`[CHT] ... yuz bire bir ... GECTI`).
5. **Metal kalınlığındaki hücre sayısı.** Katı bölgenin her ortak duvarında, duvar yüzünün merkezinden karşı yüze kadar
   geçilen hücreler sayılır (yama başına en çok 20 000 ışın). Ortanca kalınlık, hücre sayısının ortancası ve `thicknessCells`
   sayısına ulaşan alan payı günlüğe ve `cht_ag.json` içindeki `solidThickness` listesine yazılır. Alanın %10'undan fazlası
   istenen sayının altındaysa `UYARI` çıkar. Karşı yüzü duvara yaklaşık paralel olmayan (45 dereceden eğik) yerler ölçüme
   girmez; payı `measuredShare` alanındadır.

## 4. Doğrulama

`tools/cht_dogrulama.py` geometriyi ve vakayı yazar, `chtMultiRegionSimpleFoam` koşar, analitik çözümle karşılaştırır:

| Vaka | Büyüklük | Analitik | Hesap | Fark |
|---|---|---|---|---|
| Düz plaka (2 137 gaz + 658 metal hücre) | ara yüzey sıcaklığı | 337,5 K | 337,5 K | 0,00 % |
| | ısı akısı | 625 W/m² | 625,0 W/m² | 0,00 % |
| | iki taraftaki ısı farkı | 0 | | 0,002 % |
| Boru, laminer Re 50 (28 584 + 13 766 hücre) | Nu | 48/11 = 4,364 | 4,411 | 1,1 % |
| | et kalınlığındaki sıcaklık farkı | 3,533 K | 3,553 K | 0,6 % |
| | iki taraftaki ısı farkı | 0 | | 0,02 % |

Ölçüm OpenFOAM v1912 ile yapıldı. MiHAD Corrected'ın FGM'li CHT çözücüleri (`chtMultiRegionSimpleSprayFGMFoam`,
`chtMultiRegionReactingFGMFoam`) aynı bölge düzenindeki ve aynı `mappedWall` eşlemesindeki küçük blockMesh ağlarıyla
koşuldu. polyMesher'ın kendi boru ağıyla (28 580 gaz + 13 766 metal hücresi, laminer, 470 K hava, dıştan 50 W/m²)
`chtMultiRegionSimpleSprayFGMFoam` 500 iterasyonda dıştan giren 0,1759 W ısının 0,1758 W'ını gaza geçirdi; gazın enerji
artışı ve girişten iletimle çıkan ısı toplamı 0,1761 W (fark % 0,07), ortak duvarın iki yüzündeki sıcaklık farkı en çok 3e-5 K.

Uyarı: GCC 11 ve sonrasıyla derlenen OpenFOAM paketlerinde (ör. Ubuntu 24.04 `openfoam` 1912) `fvc::reconstruct` yanlış
derlenir ve ortogonal olmayan ağda akışlı vaka ıraksar. Ağ hatası değildir; çözücü `-D__restrict__=` ile derlenince düzelir.

Gerçek geometri: Aerojet 45° sektörü (1 mm kubbe sacı, periyodik, 3 katman) 1 583 253 gaz ve 371 617 metal hücresi,
167 985 ortak yüzün hepsi bire bir, bütün kalite sınırları içinde, 217 s.

Aerojet Tur 16 sektörü, 1 mm delikli gömlekler, kubbe ve döndürücüyle birlikte (x = -15..91,5 mm, 3 katman, `tetThreads 1`,
4 çekirdek): 1 453 532 gaz ve 324 624 metal hücresi, dört ortak yamadaki 162 184 yüzün hepsi bire bir, 452 s.
Non-orthogonality en çok gazda 70,0, metalde 65,1 derece; skewness 3,90 ve 3,94. Gazda 39 hücrenin determinantı 0,001'in,
68 yüzün ağırlığı 0,05'in altında kaldı ("some cells exceed the quality limits").
Bu ağ `chtMultiRegionSimpleSprayFGMFoam` ile 4 süreçte koşuldu (150 soğuk + 300 yanmalı iterasyon, sprey, çelik varsayımı):
hatasız ilerledi, ateşleme kapandıktan sonra alev sürdü, metal 471-1049 K arasında ısındı. Yakınsamış sonuç değildir.
Ateşleme bölgesi metale değerse metal FGM tablosunun havadaki üst sınırını (bu tabloda 1470 K) aşar ve çözücü durur.

Delikli gömlek parçası (biri eğik üç delik, 4 katman): 15 574 gaz ve 2 197 metal hücresi, 1 748 ortak yüz bire bir.

## 5. Sınırlar

- Ortak duvar periyodik yama olamaz; iki akışkan bölge birbirine değemez (tek bölge yapın).
- Uyumsuz (AMI) ortak duvar, çok bölgeli Fluent `.msh` ve yerel yeniden ağlama (`pmyerel`) desteklenmez.
- Katılar izotrop malzeme varsayımıyla kullanılır (çözücü sınırı).
- Vakayı MiHAD Corrected kurar ve çözer (`docs/KULLANIM.md` 5g). Emekli MiHAD CFD çok bölgeli ağı almaz.
