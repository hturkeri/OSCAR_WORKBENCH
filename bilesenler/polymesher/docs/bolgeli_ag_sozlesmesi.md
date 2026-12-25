# Bölgeli ağ sözleşmesi — v1 (A1)

Durum: **v1, 2026-12-07; bölüm 7 kuralı 2026-12-18'de genişletildi** (periyodik yamayla kesişen arayüz, `mesher mimesh`; `.pmif`
biçimi değişmedi). Bu belge polyMesher ile OSCAR Private arasındaki bölgeli ağ sözleşmesinin **tek kaynağıdır**.
OSCAR `docs/SOZLESME.md` (f) bölümü buraya referans verir; iki belge çelişirse bu belge geçerlidir ve (f) düzeltilir.
polyMesher tarafındaki cfg anahtarları (bölüm 8) **deneysel** işaretlidir (v33.6): biçimler (bölüm 2–6) dondurulmuştur,
anahtar adları ve günlük satırları A2'de değişebilir.

Amaç: 80–100 M polihedral hücrelik bir yanma odası ağını düğüm başına ≤ 128 GB bellekle bölge bölge üretmek ve OSCAR'a global
ağ kurmadan vermek; bir bölge değişince yalnız o bölge (ve dondurulmuş arayüzü değişmediyse yalnız o) yeniden ağlanır.

Kaynak dosyalar: polyMesher `pm_ifacefmt.hpp` (.pmif biçimi, bağımsız başlık), `pm_iface.hpp` (Gmsh / BL / poly tarafı),
`polyMesher.cpp` (anahtarlar, aşama kancaları), `tools/bolge_manifest.py`, `tools/bolge_kok_boundary.py`,
`tools/bolge_uctan_uca.sh`, `tests/cpp/iface_tests.cpp`, `tests/arayuz_periyodik.sh` (bölüm 7); OSCAR `src/decomp_regions.*`.

## 1. Terimler

| Terim | Anlam |
|---|---|
| bölge | CAD modelinin bir parçası (kendi STEP'i ve cfg'si); polyMesher'ın tek koşuda ağladığı birim |
| bölge artefaktı | bir bölgenin çıktısı: ikili `polyMesh` + `bolge_artefakt.json` (bölüm 3.3) |
| örnek (instance) | bir artefaktın katı dönüşümle (özdeş / dönme / öteleme) global ağa yerleştirilmiş kopyası |
| arayüz | iki örneğin ortak yüzü; iki tarafta da adı `arayuz_<id>` olan bir yama |
| yazan / okuyan | arayüzü önce ağlayıp `.pmif`'e donduran bölge / o kayda göre ağlayan bölge |
| `.pmif` | dondurulmuş arayüz kaydı (bölüm 2) |

Kullanıcı kararları (rev2 planı): tam halka periyodik OLMAYAN parçalar içerir → **θ = sabit kesimli bölgeler birincil**, dönel
örnekleme ikincil; isimli yüzeyler persistCAD'den gelir; OpenFOAM birincil teslimi `processor*`, tek parça polyMesh isteğe bağlı;
Fluent `.msh` yalnız isteğe bağlı dışa aktarım.

## 2. `.pmif` v1 biçimi

### 2.1 Karar: metin + kesin onaltılı kayan nokta (ikili DEĞİL)

| Ölçüt | Metin + hex-float (seçilen) | İkili |
|---|---|---|
| Bit kesinliği | `%a` biçiminin kanonik hali, kendi kodlayıcı / çözücümüz: platformdan ve C kütüphanesinden (glibc / MinGW / MSVC), yerel ayardan bağımsız; 200 000 rastgele bit deseni gidiş-dönüş testi | doğal |
| Okunabilirlik / denetim | `diff`, `grep`, Python `float.fromhex` ile doğrudan; hata satır numarasıyla bildirilir | araç gerekir |
| Bütünlük | bölüm başına SHA-256 (başlık satırı dahil); `.tmp` + yeniden adlandırma (yarım dosya görünmez); CR satır sonu reddedilir | aynı yapılabilir |
| Boyut | ~250 bayt / poly arayüz yüzü (ölçüm: kutu 2065 yüz → 522 KB, çatal 472 yüz → 101 KB). 100 M hücrelik θ kesiminde arayüz ~0.3–1 M yüz → ~75–250 MB | ~3× küçük |
| Hız | ayrıştırma O(n), saniyeler mertebesi (arayüz yüz sayısı hücre sayısının ~2/3 kuvveti) | daha hızlı |

Gerekçe: arayüz hacimle değil yüzeyle büyür; bölgeli akışta darboğaz bellek ve ağlama süresidir, arayüz dosyasının okunması değil.
Sözleşmenin en kırılgan yeri bit kesinliği ve bozulma tespitidir; metin biçimi ikisini de araçsız denetlenebilir kılar.
`PMIF 2` (ikili gövde, aynı bölüm/SHA yapısı) arayüz > ~2 M yüz olursa A2+ için **ayrılmıştır**; v1 okuyucu onu reddeder.

### 2.2 Dilbilgisi

UTF-8/ASCII, `\n` satır sonu, alanlar tek boşlukla. Kayan noktalar `hexd()` kanonik biçiminde: `0x1.<onaltılı>p<±üs>` (sondaki sıfırlar
atılır), sıfır `0x0p+0` / `-0x0p+0`, alt normal `0x0.<13 hane>p-1022`; inf/nan yazılamaz. Okuyucu yalnız bu biçimi kabul eder
(başka yazım = HATA; sessiz yuvarlama yok).

```
PMIF 1
program <metin>                    bilgi
interface <id>                     bolgeler.json arayüz id'si ('arayuz_<id>' -> '<id>'; başka ad -> adın kendisi)
patch <ad>                         yazan bölgedeki yama adı (okuyanda aynı ad zorunlu)
region <ad>                        yazan bölge (regionName)
geometry_sha256 <hex>              yazanın STEP'i (bilgi)
cfg_sha256 <hex>                   yazanın cfg'si (bilgi)
scale <hex>                        yazanın cfg 'scale' değeri; okuyanınki BİT BİT aynı olmalı
transform identity                 v1: yalnız özdeş (dönel kopyalar bolgeler.json'da, bölüm 3)
section surface <nEnt>             SURFACE sonu Gmsh ağı: arayüz CAD yüzleri, eğrileri, noktaları
  E <dim> <etiket> <nDüğüm> <nSınır> <sınır...> <nBağ> <periyodikMaster|0>
  N <düğümEtiketi> <x> <y> <z>
  C <bağlantı...>                  (çizgi: eleman başına 2, üçgen: 3)
section bl <nDüğüm> <N>            BL-önce aşamasının arayüzdeki sonucu (yazanın TUTULAN geçişi)
  B <bx> <by> <bz> <cx> <cy> <cz> <n> [h_0..h_(N-1)] [p_0..p_N (x y z)]
                                   b = yüzey konumu (anahtar, bit kesin), c = çekirdek sınırı konumu,
                                   n = sütunun katman sayısı (-1: sütun yok; h/p yok)
section poly <nNokta> <nYüz>       arayüz yamasının son poly yüzleri, YAZAN sırasıyla (yazanın hücresinden bakışla)
  P <x> <y> <z> <tür>              tür 0: yama içi, 1: yama sınırında (başka yamayla ortak)
  F <n> <v0> .. <v(n-1)>
sha256 <bölüm> <hex>               her bölüm için; bölüm metninin (başlık satırı dahil) SHA-256'sı
end
```

Bilinmeyen `section` bloğu atlanır (ileri uyum) ama `sha256` satırı yine denetlenir. `surface` ve `poly` zorunlu, `bl` BL-önce
aşaması olan yazanda vardır. **Ayrılmış (v1 yazıcı yazmaz):** `section cells` (komşu hücre merkezleri), poly yüz başına sahip BL
katmanı, nokta türünün ince ayrımı (yüzey duali / eğri ortası / köşe / BL sütun+katman) — A2'de gerekirse yeni bölüm olarak eklenir.

## 3. `bolgeler.json` v1

### 3.1 OSCAR'ın okuduğu anahtarlar (OP-B1 şeması; değişmedi)
`schema` = `"oscar-private-regions/1"` (v1 okuyucu başka sürümü HATA ile reddeder), `scale` (> 0, dönüşümden önce noktalara
çarpılır; polyMesher artefaktları ölçeklenmiş yazıldığı için **1**), `root`, `match_tolerance` ((0, 0.1], vars. 1e-6, yüz boyuna
bağıl), `instances[] = {name, path, transform, parts}`, `interfaces[] = {id, a{instance, patch}, b{instance, patch}}`.
`transform`: `{"type":"identity"}` | `{"type":"rotation","axis":[x,y,z],"origin":[x,y,z],"angle_deg":a}` | `{"type":"translation","vector":[x,y,z]}`.
Dönme: n = eksen/|eksen|, θ = a·π/180, R = cI + s[n]× + (1−c)nnᵀ, p' = o + R(p − o); işlem sırası `src/decomp_regions.cpp` ve
`tests/bolge_uret.py` ile aynıdır (sözleşme). Ayrıntılı tablo: OSCAR `docs/SOZLESME.md` (f).

### 3.2 polyMesher ekleri (OSCAR uyarısız kabul eder, okumaz)

| Anahtar | Tip | Açıklama |
|---|---|---|
| `contract` | string | `"bolgeli_ag_sozlesmesi/1"` |
| `regions` | nesne | bölge adı → kaynak bilgisi (aşağıda) |
| `regions.<ad>.cfg`, `.cfg_sha256` | string | bölge cfg'si ve SHA-256'sı |
| `regions.<ad>.geometry`, `.geometry_sha256` | string | bölge STEP'i ve SHA-256'sı |
| `regions.<ad>.artifact` | string | `bolge_artefakt.json` yolu |
| `regions.<ad>.n_cells` | int | bilgi |
| `regions.<ad>.fingerprint` | null \| nesne | **A2'de doldurulacak** (önbellek anahtarı: program, Gmsh, STEP, cfg, okunan `.pmif` SHA'ları). v1'de `null` |
| `regions.<ad>.cut` | null \| nesne | kesim tanımı: `{"type":"plane","point":[x,y,z],"normal":[x,y,z],"side":"negative"\|"positive","units":"geometry"}` ya da `{"type":"theta","axis":[x,y,z],"origin":[x,y,z],"theta_min_deg":a,"theta_max_deg":b,"units":"geometry"}` (geometry = STEP birimi, `scale` öncesi) |
| `instances[].region` | string | örneğin artefaktı hangi bölgeden; `regions`'ta yoksa OSCAR UYARI |
| `interfaces[].kind` | string | `region` (vars.; iki polyMesher bölgesi, `.pmif` ile) \| `periodic` (bir sektör artefaktının periyodik çifti, dönel örnekler arasında; `.pmif` yok) — başka değer HATA |
| `interfaces[].pmif`, `.writer`, `.n_faces`, `.pmif_poly_sha256` | | arayüz kaydı, yazan bölge, yüz sayısı, kaydın poly SHA'sı |

Göreli yollar manifest dizinine göredir. Örnek sırası = global numaralama sırası (bölüm 4).

### 3.3 Bölge artefaktı `bolge_artefakt.json` (`<foamCase>/`, şema `polymesher-region-artifact/1`)
`region, cfg, cfg_sha256, geometry, geometry_sha256, scale (hex), mesh_dir, format, valid, n_cells, n_points, n_faces,
fingerprint (null, A2), interfaces[] {id, patch, role write|read, pmif, pmif_poly_sha256, writer_region, n_faces,
(okuyan) bit_identical_points, snapped_points, conformal}`. `tools/bolge_manifest.py` artefaktlardan manifesti üretir ve
reddeder: geçersiz bölge, okuyanın kaydı yazanınkinden farklı (poly SHA), uyumsuz arayüz, aynı ad iki kez; `snapped_points > 0` UYARI.

## 4. Global numaralama ve 64 bit

Ofset tabanlı; processor dosyaları, bu kuralla birleştirilmiş tek parça ağın `decompose()+writeProcessorMeshes` çıktısıyla bayt aynıdır:
* **hücre** = örnek ofseti + yerel hücre (örnekler manifest sırasıyla);
* **nokta**: örnekler sırayla, her örneğin kalan noktaları yerel sırayla; arayüz noktaları birleşim-bul ile eşlenir, temsilci en küçük
  (örnek, yerel nokta) — düşük numaralı örnek tarafı; atılan nokta temsilcinin numarasını ve KOORDİNATINI alır;
* **iç yüzler**: örnek i bloğu = i'nin iç yüzleri ∪ global sahibi i'de olan arayüz yüzleri, (sahip, komşu) üst üçgen sırası; eşit
  anahtarda bölge yüzü önce, arayüz yüzleri (arayüz sırası, yüz sırası). Arayüz yüzünün nokta sırası global sahip tarafınınki;
* **sınır**: arayüzde kullanılmayan yamalar ADA göre birleşir (ilk görülme: örnek, yama sırası; tipler aynı olmalı);
* **parçalar**: örnek başına N_r, numaralar örnek sırasıyla; **N ≥ örnek sayısı**.

64 bit kuralları:
1. Global sayılar ve ofsetler (hücre, yüz, nokta, ofsetler, `decomp.json`) her yerde **64 bit** tutulur.
2. Bir bölge artefaktının kendi indisleri **32 bit** sığmalıdır (hücre, yüz, nokta < 2^31 − 1): polyMesher'ın iç dizileri `int`,
   tek bölge ≤ ~45–55 M hücre (128 GB) zaten bu sınırın altındadır. Bölge dosyaları polyMesher kuralıyla yazılır (v33.3: yüz-nokta
   girdisi 2^31'i aşarsa `label=64`).
3. OSCAR processor dosyaları: tüm sayılar < 2^31 ise `label=32`, değilse `label=64` (otomatik; OpenFOAM v1912 okur).
4. `.pmif` indisleri kayda yereldir (32 bit yeter); düğüm/eleman etiketleri Gmsh `size_t`.

## 5. Arayüz yönü ve nokta eşleme

* İki tarafta yama adı aynıdır: `arayuz_<id>`; tipi `patch` (iç yüze dönüşür; `wall` UYARI), katman almaz, periyodik değildir.
* `a` ve `b` yamalarının yüz sayıları eşittir; **i. yüzler aynı fiziksel yüzdür**, her taraf KENDİ hücresinden dışarı bakar (ters yön).
* Nokta eşleme: **B_i[k] = A_i[(s − k) mod n]**; **kanonik s = 0**: B_i = [a0, a(n−1), …, a1].
* polyMesher bunu yapımla sağlar: yazan yamayı kendi sırasıyla kaydeder; okuyan CHECK'te yüzlerini kayıt sırasına dizer (i. yüz =
  kaydın i. yüzü, ilk nokta ortak, döngü ters) — yani okuyan tarafta s = 0. Yazma sırasında hücre yeniden numaralaması (RCM) sınır
  yüzlerinin sırasını değiştirmez (doğrulandı: yazılan dosyalarda 472/472 ve 2065/2065 yüz kanonik, bit aynı).
* Manifestte `a` = yazan, `b` = okuyan (bolge_manifest.py); OSCAR eşlemeyi yine yüz başına doğrular (s'yi en yakın noktadan bulur).

## 6. Bit-aynılık sınıfları

| Sınıf | Nerede | Kural |
|---|---|---|
| **A — bit aynı** | özdeş dönüşümlü `region` arayüzü (iki polyMesher bölgesi) | arayüz noktalarının üç koordinatı İKİ TARAFTA BİT BİT aynı. Snap YOK. `interfaceSnap on` (vars., geçici güvenlik ağı) yalnız A tutmazsa devreye girer, sayılır (`[BOLGE] ... different N`, artefakt `snapped_points`) ve manifest UYARI verir; `interfaceSnap off` ile böyle bir ağ geçersizdir |
| **B — toleranslı** | dönme / öteleme dönüşümlü örnekler (`periodic` arayüzler, dönel kopyalar) | dönüşümden sonra sapma ≤ `match_tolerance` × yüz boyu (vars. 1e-6; ölçüm ≤ 1e-12 bağıl). Linux / MinGW libm `sin/cos` son bit farkı bu sınıfta kalır. Birleşik ağda atılan nokta temsilcinin koordinatını alır: ağ yine sızdırmaz |

A sınıfını sağlayan mekanizma (A0'daki snap'in yerine):
1. **Dondurulmuş yüzey:** okuyan, arayüz eğri/yüz ağını kayıttaki düğümlerle (bit kesin) Gmsh'e koyar; komşu yüzler bu eğri
   düğümlerine göre örülür. Dondurulan yüzler sonrasında gizlenir (`Mesh.MeshOnlyVisible 1`, `Mesh.MeshOnlyEmpty 0`): A0'nun
   `MeshOnlyEmpty 1` yolu, kap tohumları zincir eğri olarak gömülünce HXT tet örücüsünü asılı bırakıyordu (kutu_silindir, çatal; ölçüldü).
2. **Kayıttan gelen BL hareketi:** BL-önce aşaması BL'siz komşu sınırı uyarlar (kavşak düğümü sütun tepesine çıkar, 8 halka
   sönümlenir). Her bölge bunu KENDİ sütun yükseklikleriyle yaptığından arayüz düğümleri bölgeye göre kayıyordu (A0 ölçümü:
   çatalda 0.344 mm, kutuda 0.057 mm; A0 raporundaki "legacy büzme" bulgusu BL-önce yolunda bu uyarlamadır). Okuyan, üreteçten hemen
   sonra arayüzün her yüzey düğümünün çekirdek-sınırı konumunu ve arayüzdeki kavşak sütunlarının (n, h, seviye konumları) yazanın
   tutulan geçişindeki değerlerini kayıttan alır — periyodik çiftteki "identical motion"ın dosyadan beslenen hali.
3. **Sıralı üçgen merkezi:** arayüz yamasındaki sınır üçgenlerinin dual noktası `(a+b+c)/3` köşeler koordinata göre sıralanarak
   toplanır (iki bölge üçgeni ters yönlü görür; toplama sırası son biti etkiler). Varsayılan yol (arayüz anahtarı yok) değişmez.
4. **Eğrisiz arayüz kenarının orta noktası (2026-12-18):** arayüz yamasına komşu olup CAD eğrisi üzerinde OLMAYAN özellik kenarının
   (katman sütununun hemen üstündeki ilk çekirdek kenarı: alt düğümü yükseltilmiş sütun tepesidir) dual noktası düz orta noktadır
   `0.5 (a + b)`, CAD'e izdüşürülmez. Önceden nokta, kenarın "ilk" sınır üçgeninin yüzeyine izdüşürülüyordu; iki bölge üçgenleri
   farklı sırada gördüğünden biri arayüz düzlemine, öbürü komşu yüzeye izdüşürüyordu (ölçüm: parcali_sektor x = 20, 210 noktadan 2'si,
   7.2e-13 mm). Varsayılan yol (arayüz anahtarı yok) değişmez.
5. Sonuç (snap'siz): kutu_silindir (x = 25) 3468/3468, çatal (x = 700) 707/707 arayüz noktası her aşamada (dual, çökertme, temizlik,
   iyileştirme, BL birleşimi, PLANAR, CHECK) bit aynı.

Platform notu: A sınıfı aynı ikili/platform çifti için doğrulanmıştır (Linux g++ 13 + Gmsh 4.15.2). Yazan Linux, okuyan Windows
(MinGW) gibi karışık çiftler A2'de ölçülecektir (CAD izdüşümü OCC'de yapılır; farklıysa güvenlik ağı sayar ve raporlar).
`layerMethod legacy` arayüz anahtarlarıyla REDDEDİLİR: legacy bitmiş ağı bölge bölge büzer ve arayüz noktalarını bölgeye bağlı
kaydırır; v1'de bunun kayıttan beslenmesi yoktur (legacy yalnız karşılaştırma için tutulan yöntemdir).

## 7. Periyodik yama + arayüz kesişim kuralı

**Kural (2026-12-18): bir arayüz yaması periyodik bir yamayla kesişebilir (ortak CAD eğrisi), ama yalnız `mesher mimesh` ile.**
`mesher gmsh` ile kesişim açık HATA'dır. Arayüz yamasının kendisi periyodik olamaz ve katman almaz (değişmedi).
θ = sabit kesiminde periyodik çift, komşu bölgeler arasında arayüz olur (değişmedi).

Ürün kullanımı: dönel periyodik bir swirler SEKTÖRÜ eksenel düzlemlerle (x = sabit) sabit bölge(ler) ve "tasarım bölgesi" olarak
kesilir; CAD parametresi değişince yalnız tasarım bölgesi yeniden ağlanır. Eksenel düzlem arayüzü iki periyodik yüze de değer;
tasarım dilimi iki arayüz okur (x = a ve x = b), ikisi de aynı periyodik çifti keser.

Koşullar:
* Her bölgede periyodik çift kendi içinde eşleşmelidir: kesim yüzeyi periyodik dönüşüm altında kendi üzerine gitmelidir (dönel çift
  için eksene dik düzlem / eksen etrafında dönel yüzey, öteleme çifti için öteleme yönünü içeren düzlem). Değilse bölgenin
  periyodik yüzleri eşleşmez ve polyMesher bunu zaten HATA ile bildirir (`periodic patches ... do not match`).
* Bölgelerin `periodic` satırı aynı olmalıdır (aynı dönüşüm: `tools/a0_bolge_bol.py` satırı aynen kopyalar). Dönüşüm `.pmif`'e
  yazılmaz ve karşılaştırılmaz; farklıysa eş kenardaki arayüz noktaları bit aynı çıkmaz (`different N`; `interfaceSnap off` ile ağ
  geçersiz) ya da periyodik kopya kayıttaki eş eğri düğümleriyle eşleşmez (HATA).

Nasıl çalışır (`mesher mimesh`):
* **Yazan, yüzey:** arayüz yüzünün periyodik iki kenarından biri *ana*, öbürü *eş* eğridir. MiMesh ana eğriyi ağlar, eş eğri
  düğümlerini dönüşümle kopyalar (`mm_hybrid.hpp` `copyPeriodicCurves`); arayüz yüzü bu dört eğriyle örülür. Kayıt (`section surface`)
  iki eğrinin düğümlerini de bit kesin taşır (eş eğrinin `periyodikMaster` alanı dolu).
* **Okuyan, yüzey:** `generate(1)` bütün eğrileri (periyodik kopyalar dahil) ağlar; arayüz eğrilerinin ağı silinir, kayıttaki ana VE eş
  eğri düğümleri konur. MiMesh'te bu düğümler deponun sıradan girdileridir (Gmsh'in "örülmüş master" koşulu yok). `generate(2)`
  periyodik ana yüzü dondurulmuş eğri düğümlerine göre örer, eş yüzü ana yüzün kopyası olarak kurar; kopyanın sınır düğümleri
  kayıttaki eş eğri düğümleriyle eşlenir (yazanın eş düğümleri ana düğümlerinin görüntüsü olduğundan eşleşme tamdır).
* **BL:** periyodik çiftin sütunları / çekirdek sınırı düğümleri her bölgede birbirinin tam görüntüsüdür (v33.8 `perPairs`).
  Okuyan, arayüz düğümlerinde (periyodik kenardakiler dahil) yazanın tutulan geçişindeki değerleri kayıttan alır (bölüm 6, madde 2);
  yazanın değerleri kendi içinde periyodik olduğundan okuyanın periyodik kenarı da periyodik kalır.
* **Poly dual:** periyodik kenardaki arayüz noktaları iki bölgede aynı işlemlerle üretilir: bölüm 6 madde 3–4, ardından
  `pairPeriodicPoints` eş taraf noktasını ana taraf noktasının görüntüsüne oturtur (B = T(A)); A bit aynı ve T aynı olduğundan B de
  bit aynıdır. CHECK'teki periyodik uyum denetimi (`periodic a/b: ... conformal`) her bölgede ayrıca koşar.
* **Eksenden geçen sektör (pasta):** arayüz, iki periyodik yüzün ORTAK eksen eğrisine de değer; eksen düğümleri kendi periyodik
  görüntüleridir, ek kural gerekmez. (Bu geometride MiMesh çekirdek tet ağı arayüzden bağımsız olarak sıfır hacimli bir tet
  üretebiliyordu — periyodik yüzün iki düğümü ile karşı yüzdeki görüntüleri yuvarlama hassasiyetinde eş düzlemli ve eş çemberli;
  bölünmemiş `pasta.cfg` de `mesher mimesh` ile aynı HATA'yı veriyordu. Çözüm: çekirdek ağında sıfır hacimli tet kalırsa çekirdek,
  MiMesh'in düz tet bölmesiyle bir kez daha örülür; `[MIMESH] cekirdek aginda N sifir hacimli tet ...` satırı. Yalnız başarısız olacak
  koşu değişir.)

`mesher gmsh` neden desteklenmiyor: Gmsh eş (slave) eğriyi ancak kendisinin "ördüğü" (DONE) ana eğriden kopyalar; API ile konan
dondurulmuş ana eğri DONE sayılmaz ("Cannot find periodic counterpart / No elements in curve", A0). Çözmek Gmsh'in periyodik iç
durumunu elle beslemeyi gerektirir. Hata iletileri: cfg aşamasında `interface patch <ad> intersects a periodic patch (CAD curve <n>):
supported with 'mesher mimesh' only ...`; Gmsh modelinde yakalanan periyodik eğri için `interfaceRead ...: curve <n> of the interface
is the periodic copy of curve <m> - an interface crossing a periodic patch needs 'mesher mimesh' ...`.

Ölçüm (`tests/arayuz_periyodik.sh`, Linux g++ 13, OCCT, `mesher mimesh`, `interfaceSnap off` — snap YOK; PM_THREADS 1 / 2 / 4 aynı
sonuç). Her bölge `mesh valid`, her bölgede periyodik çift `conformal` (uyumsuzluk 0), `tools/poly_denetim.py` (bağımsız) her bölgede
ve birleşik ağda GEÇTİ, `tools/a0_birlestir.py` (bit aynı nokta şartı) başarılı:

| Test | Vaka / kesim | Bölge hücreleri | Arayüz noktaları bit aynı / farklı | Birleşik ağ |
|---|---|---|---|---|
| ps2 | parcali_sektor (30° halka sektör, 3 katman), x = 20 | 1400 + 1400 | 210 / 0 | 2800 hücre, arayüz yüzlerinde non-ortho en çok 10.1° |
| ps2_ince | aynı, x = 17, minSize 0.25 / maxSize 1 | 3577 + 4768 | 389 / 0 | 8345 hücre |
| ps3 | aynı, x = 15 ve x = 25; orta bölge iki arayüz okur | 1071 + 856 + 1046 | 207 / 0 ve 207 / 0 | 2973 hücre |
| sektor3 | ornek/sektor (hub / shroud / kanat, 4 katman), x = 20 ve x = 40; kanat orta bölgede | 1413 + 5524 + 1393 | 286 / 0 ve 292 / 0 | 8330 hücre, arayüz yüzlerinde non-ortho en çok 19.5° / 16.9° |
| pasta2 | pasta (eksenden geçen sektör), x = 20 | 664 + 608 | 129 / 0 | 1272 hücre |
| delikli2 | delikli_kanal (öteleme çifti in/out), z = 10 | 2884 + 3438 | 702 / 0 | 6322 hücre |
| cift2 | cift_periyodik (iki öteleme çifti), y = 5: arayüz iki çifti de keser | 2047 + 2094 | 594 / 0 | 4141 hücre |

Bölgelerde en büyük non-orthogonality 59.9°–65.2° (sınır 70°); bölge başına süre 0.1–0.9 s (küçük vakalar). Ek denemeler (betikte yok):
parcali_sektor x = 7 / 13.3 / 31 (en ince: 20081 + 6081 hücre, 827 / 0), sektor x = 22 ve x = 30 (kesim kanadın İÇİNDEN: 918 / 0),
pasta x = 11 / 27.5 — hepsi bit aynı, birleşik ağ geçerli.

## 8. polyMesher anahtarları (DENEYSEL, v33.6)

| Anahtar | Anlam |
|---|---|
| `interfaceWrite <yama> <dosya.pmif>` | bu bölge arayüzü yazar (SURFACE sonu yüzey, CHECK'te BL + poly). Birden çok satır olabilir (farklı yamalar) |
| `interfaceRead <yama> <dosya.pmif>` | bu bölge arayüzü kayda göre ağlar; birden çok satır olabilir (v1: iki okunan arayüz CAD eğrisi paylaşamaz, nokta paylaşabilir; ikisi de aynı periyodik çifti kesebilir — bölüm 7) |
| `interfaceWrite` / `interfaceRead` ` ... wall` | akışkan–katı duvarı (CHT): yama `wall` kalır ve yazan tarafta **katman alabilir**; okuyan taraf katmansızdır ve bitmiş yüzleri kayıttan aynen alır. Kullanıcı yazmaz, `region` satırları üretir (`docs/cht_cok_bolge.md`) |
| `regionName <ad>` | bölge adı (vars. cfg dosya adı) — `.pmif` `region`, artefakt, manifest |
| `interfaceSnap on\|off` | vars. `on`: A sınıfı tutmazsa noktaları kayda oturt ve SAY (geçici güvenlik ağı); `off`: ağ geçersiz |

`a0InterfaceWrite` / `a0InterfaceRead` eski adlar olarak kabul edilir (NOT satırı). Kısıtlar (açık HATA): `interfaceRead` +
`surfaceLoad`; `interfaceRead` + `surfaceImprove on`; arayüz + `layerMethod legacy` (katmanlıyken); arayüz yaması `layers` listesinde ya da
periyodik; arayüz yaması periyodik yamayla kesişiyor ve `mesher gmsh` (bölüm 7: `mesher mimesh` ile desteklenir); `.pmif` başka yamanın kaydı, `scale` farklı, `transform` özdeş değil, bozuk/kesik (SHA).
Okuyanın BL seçimi arayüzde yazanınkiyle uyuşmalı (aynı düğümde sütun var/yok) ve katman sayısı aynı olmalı.
Günlük: `[BOLGE]` satırları (ör. `[BOLGE] interfaceRead arayuz_1: ... bit-identical points 707, different 0 ... bit-identical`).
Çıktı: `<foamCase>/bolge_artefakt.json`. Anahtar yokken çıktı bayt bayt aynıdır (20 vaka, bölüm 10).

## 9. Uçtan uca zincir (iki bölge)

```
tools/bolge_uctan_uca.sh --pm polyMesher --op oscar_private --op-mpi oscar_private_mpi --cfg <vaka.cfg> \
    --duzlem "px py pz nx ny nz" --is <iş dizini> --vaka-json tests/data/bolge/catal_laminer.json --np 4 --comm mpi|tcp
```
1. `tools/a0_bolge_bol.py`: Gmsh/OCC fragment ile iki STEP + cfg (`arayuz_1`);
2. polyMesher b1 (`interfaceWrite`), b2 (`interfaceRead`); tek süreç referans ağı;
3. `tools/bolge_manifest.py` → `bolgeler.json` v1;
4. `oscar_private --decompose N --regions bolgeler.json --root reg`; `tools/bolge_kok_boundary.py` kökte global yama listesi
   (OSCAR `--reconstruct` için; OSCAR'ın kendisinin yazması A2'ye devredildi);
5. `mpirun -np N checkMesh -parallel` (OpenFOAM varsa);
6. `oscar_private case.json --comm mpi|tcp`, `--reconstruct`;
7. aynı vaka tek süreç ağıyla `--np N`; raporlar (debi, ortalama basınç, kuvvet, hacim ortalaması) karşılaştırılır.
Her adım `durum.txt`'ye satır yazar, biten adım işaret dosyasıyla atlanır (kesilen koşu aynı komutla sürer).

## 10. Doğrulama

* polyMesher: `g++ -O1 -std=c++17 -I. tests/cpp/iface_tests.cpp -o iface_tests && ./iface_tests` (hex-float, SHA-256, kayıt
  gidiş-dönüş, bozuk/kesik/CRLF/yabancı dosya, bilinmeyen bölüm); `tests/a0_regresyon.sh` (anahtarsız 20 vaka bayt aynı);
  `tests/arayuz_periyodik.sh <ikili> <iş dizini>` (periyodik yamayla kesişen arayüz: 2 ve 3 bölge, bölüm 7; `mesher mimesh`,
  PM_OCCT derlemesi); `tests/cpp/mimesh_tet_tests.cpp` (eksenden geçen ince sektörde düz tet bölmesi).
* OSCAR: `bash tests/decomp_regions_testi.sh`, `python3 tests/regresyon.py`, `bash tests/denetim.sh`.
* Ölçüm sonuçları: `SURUM_NOTLARI_v33.6.txt`.

## 11. Sürüm ve uyum

v1'de donmuş: `.pmif` dilbilgisi (bölüm 2.2), bölüm adları `surface/bl/poly`, SHA kuralı; `bolgeler.json` OSCAR anahtarları;
numaralama; yön/eşleme; bit sınıfları; periyodik kuralı (2026-12-18'de GENİŞLETİLDİ: önceden reddedilen kesişim `mesher mimesh` ile
kabul edilir; önceden geçerli her girdi aynı kalır, `.pmif` ve manifest değişmedi). Genişleme yolu: yeni `.pmif` bölümü (okuyucu atlar), yeni manifest anahtarı
(OSCAR'ın bilinen listesine eklenir, yoksa UYARI). Uyumsuz değişiklik = `PMIF 2` / `oscar-private-regions/2`.
A2'ye ayrılanlar: `fingerprint` doldurma ve önbellek, `--propose-regions`, `section cells`, karışık platform A sınıfı ölçümü,
OSCAR'ın kökte global `boundary` yazması, Windows (MinGW) çalışma zamanı doğrulaması.
