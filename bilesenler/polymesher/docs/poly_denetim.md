# Bağımsız poly mesh denetimi (`tools/poly_denetim.py`, `tools/poly_karsilastir.py`)

Bu belge, polyMesher çıktısının (OpenFOAM polyMesh) bağımsız olarak denetlenmesi için kullanılan ölçüleri,
formüllerini, yönlerini, neyi kanıtlayıp neyi kanıtlamadıklarını, toleransları ve temel (önce) ölçümleri anlatır.
Denetçi yalnız `points`, `faces`, `owner`, `neighbour`, `boundary` dosyalarından hesap yapar; backend'in kendi
kalite sayıları (log, `polyMesher_kayit.json` içindeki değerlendirmeler) hiçbir kararda kullanılmaz.  Kayıttan
yalnız CAD hacmi (varsa) ve birim ölçeği okunur.

> **Düzlemsellik ölçüleri (a)–(d) bu projenin kendi tanımlarıdır.  Herhangi bir ticari aracın (Fluent, STAR-CCM+,
> ANSA, ...) iç metriğiyle denklik iddia edilmez.**  OpenFOAM v1912 `checkMesh` ile karşılaştırma yalnız aynı
> formülü paylaşan büyüklükler için yapılmıştır (aşağıda).

> **Sıfır sapma geçerliliği kanıtlamaz.**  Üçgen yüzde bütün düzlemsellik sapmaları tanım gereği 0'dır; ters,
> dejenere ya da yanlış bağlanmış bir üçgen yine de hatalı olabilir.  Her ölçü yalnız kendi tanımladığı şeyi söyler.

## 1. Çalıştırma

```
python3 tools/poly_denetim.py <vaka> [--json out.json] [--md out.md] [--esik ad=değer ...] [--zorunlu ad=değer ...]
                                     [--cad-hacim V] [--kayit polyMesher_kayit.json] [--bl-derinlik 12]
                                     [--sc-eps EPS] [--en-kotu 10] [--oq-yok] [--bolge ...] [--halka 3]
python3 tools/poly_karsilastir.py <önce> <sonra> [--md out.md] [--json out.json] [--bl-n N] [--esik ad=değer ...]
                                  [--bolge ...] [--halka 3]
python3 tools/poly_kesit.py <vaka | dosya.msh.h5> --nokta x y z --normal nx ny nz --cikti ONEK [--bolge ...] [--olcek 1000]
python3 tools/referans_hacim_gecisi.py <dosya.msh.h5> [--md out.md] [--json out.json]
```

* `<vaka>`: vaka dizini, `constant` ya da `constant/polyMesh`; ayrıca Fluent `.msh.h5` (h5py ile,
  `tools/referans_hacim_gecisi.oku`: normal c0'a doğru kuralıyla her yüz açıkça ters çevrilir).  Fluent dosyasında
  owner < neighbour kuralı yoktur; `sahip_komsu` orada başarısız görünür ve geometri hatası anlamına gelmez.
* Çıkış kodu: **0** = bütün sert denetimler geçti (ve `--zorunlu` eşikleri sağlandı); **1** = en az biri başarısız;
  **2** = mesh okunamadı.
* `--esik ad=değer`: yumuşak ölçüye eşik ekler; yalnız sayılır, kararı değiştirmez.
* `--zorunlu ad=değer`: eşiği sert yapar (aşan tek değer çıkış kodunu 1 yapar).
* `--cad-hacim V`: CAD biriminde hacim; kayıttaki `birim.olcek` ile mesh birimine çevrilir (kayıt yoksa ölçek 1).
  Kayıtta adında `cad` ve `hacim`/`volume` geçen sayısal bir alan varsa o kullanılır.  Bugünkü `polyMesher_kayit.json`
  CAD hacmini içermediği için temel ölçümlerde değer backend logundaki `CAD volume` satırından argümanla verilmiştir
  (karar için değil, yalnız karşılaştırma satırı için).
* Testler: `python3 -m pytest -q tests/test_poly_denetim.py tests/test_tet_formulas.py tests/test_referans_hacim.py`.

**Eşik kuralı (bütün yumuşak ölçüler):** "büyük kötü" ölçülerde `değer > eşik`, "küçük kötü" ölçülerde
`değer < eşik` tetikler.  **Değer eşiğe tam eşitse tetiklemez** ("sınır içinde" = `<=` / `>=`).  Bu, testlerde
tam temsil edilebilen değerlerle (ör. kenar oranı 2^-6, hacim oranı 1.25) ve bir ulp yukarısı/aşağısı ile sınanır.
JSON'da eşik anahtarları `repr(float)` biçimindedir (ör. `"0.015625"`, `"1.25"`), böylece bir ulp farklı iki eşik
ayrı anahtar alır.

## 2. Yüz geometrisi (bütün ölçülerin temeli)

Bir yüzün düğümleri p_0 .. p_(n-1) (sağ el kuralı: normal sahip hücreden dışa / komşuya doğru).

* Köşe ortalaması `c0 = (1/n) sum p_i`.
* Yelpaze üçgenleri (c0 etrafında) `t0_i = 0.5 (p_i - c0) x (p_(i+1) - c0)`; **alan vektörü**
  `A = sum t0_i = 0.5 sum p_i x p_(i+1)`.  Merkezlenmiş biçim kullanılır: orijine göre ham biçim uzak ötelemede
  yuvarlama kaybı verir (test: öteleme 5, boyut 3e-3 iken bağıl hata 5e-10).
* **Yüz merkezi** `c_f = c0 + sum(alpha_i g_i) / sum(alpha_i)`, `g_i = (p_i + p_(i+1) + c0)/3 - c0`,
  `alpha_i = sign(t0_i . n) |t0_i|` (işaretli yelpaze alanı, `n = A/|A|`).  Düz içbükey çokgende kesin alan
  merkezini verir (U çokgeni testi: (1.5, 9.5/7), merkez çokgenin dışında).  İşaretsiz ağırlık (`|t0_i|`, OpenFOAM
  v1912) içbükey yüzde yanlış merkez verir (testte gösterilir).  Not: izdüşüm ağırlığı `t0_i . n` de denendi;
  düz yüzde aynıdır, bükülmüş yüzde farklıdır ve sahibin referans ölçümlerini 1e-3 düzeyinde kaçırdı (bölüm 9).
* `c_f` etrafında yelpaze üçgenleri `t_i = 0.5 (p_i - c_f) x (p_(i+1) - c_f)`; `sum t_i = A` (kesin).
* Sıfır alanlı (dejenere) yüz: `|A| <= 1e-12 (çevre/n)^2`.  Bu yüzlerde normal tanımsızdır; düzlemsellik ölçüleri
  NaN ("tanımsız") olur, 0 sayılmaz.

## 3. Sert denetimler (çıkış kodunu belirler)

| ad | tanım | kanıtladığı / kanıtlamadığı |
|---|---|---|
| `aralik` | düğüm indisleri `points` içinde, owner/neighbour boyları tutarlı, negatif indis yok | diğer bütün denetimlerin önkoşulu; başarısızsa geometri hesaplanmaz |
| `yuz_dugum_sayisi` | her yüzde >= 3 düğüm | — |
| `sahip_komsu` | her iç yüzde owner < neighbour ve owner != neighbour | yalnız etiket kuralı; geometri değil |
| `yama_duzeni` | sınır yüzleri `boundary`'deki sırayla bitişik, startFace/nFaces boşluksuz ve örtüşmesiz, son yama yüz sayısında biter | yama türlerinin doğruluğunu değil |
| `hucre_yuz_sayisi` | her hücrede >= 4 yüz (hiç yüzü olmayan hücre dahil) | — |
| `tekrarli_dugum` | bir yüzde aynı düğüm indisi iki kez | aynı koordinatlı farklı indisleri değil (onlar `sifir_kenarli` sayımında) |
| `sifir_alan` | `|A| <= 1e-12 (çevre/n)^2` | — |
| `yinelenen_yuz` | aynı düğüm kümesine sahip iki yüz (`tools/mesh_denetim.yinelenen_yuzler`) | — |
| `kenar_kapali` | yüzler hücreden dışa yönlendirildiğinde hücrenin her kenarı tam 2 kez kullanılır (dejenere kenar `a==a` hücreyi açık sayar) | topolojik kapalılık |
| `kenar_yon` | aynı koşulda iki kullanım zıt yönde | yüz yönlerinin hücre içinde tutarlı olduğu; hücrenin içe dönmüş olmadığını DEĞİL (bunu `hacim_pozitif` yakalar) |
| `alan_kapali` | `|sum s_f A_f| / sum |A_f| <= 1e-6` (s = +1 sahip, -1 komşu) | geometrik kapalılık (OpenFOAM cell openness ile aynı eşik) |
| `hacim_pozitif` | iki yöntemle de `V / S^1.5 > 1e-12` (S = hücrenin toplam yüz alanı) | hücre içe dönmemiş; alt-tetlerin pozitifliğini değil |
| `periyodik` | (cyclic yama varsa) bölüm 7 | — |

Bilgi (karar vermez): kullanılmayan nokta, upper-triangular sıra, aynı iki hücre arasında çoklu yüz (izinli;
sayılır ve histogramı verilir), negatif yüz piramidi `(c_f - C).A_dis <= 0`, ters alt-tet içeren hücre.

## 4. Yumuşak ölçüler

Her ölçü ayrı raporlanır; tek bir puanda birleştirilmez.  Dağılımlar: n, tanımsız sayısı, min, P1, P5, P50,
P90, P95, P99, P99.9, max, ortalama (numpy `percentile`, varsayılan **linear** kural), en kötü N kimlik ve eşik
sayımları.  Yüz ölçüleri gruplara ayrılır: `tum`, `ic` (bütün iç yüzler), `bl_yan`, `bl_kapak`, `ic_bl_disi`
(iç yüzlerden BL yan/kapak olmayanlar), `sinir:<yama>`.  `bl_yan` hem iç hem sınır yüzlerini içerir (sınırdaki
BL yan yüzleri kendi yamalarında da sayılır).  Hücre ölçüleri: `tum`, `bl`, `bl_disi`.

### 4.1 Düzlemsellik (dört bağımsız tanım)

| ad | formül | yön | aralık | not |
|---|---|---|---|---|
| `duzlem_a` | `|sum t_i| / sum |t_i|` (c_f etrafında) | küçük kötü | 0..1 | alan ortalamalı; düz **içbükey yıldız olmayan** yüzde de < 1 olur (ters yelpaze üçgeni) — bu yüzden ters yelpazeli yüzler ayrıca sayılır |
| `duzlem_b` | `max_i |(p_i - c_f).n| / sqrt(|A|)` | büyük kötü | >= 0 | alan ağırlıklı ortalama düzleme en büyük düğüm uzaklığı, yüz boyutuna göre |
| `duzlem_c_derece` | `max_i atan2(|t_i x n|, |t_i . n|)` | büyük kötü | 0..90° | yerel (en kötü yelpaze üçgeni) eğim; ters dönmüş üçgen eğim sayılmaz (`|t.n|`), `ters_yelpaze_ucgenli` sayımına girer.  Alanı yüz yelpaze toplamının 1e-9'undan küçük üçgenler atlanır |
| `duzlem_d_derece` | dörtgen: iki köşegen bölünmesinin üçgen normalleri arası açının **küçüğü** | büyük kötü | 0..180° | yalnız dörtgen (diğerleri NaN); düz içbükey dörtgende 0 (iç köşegen) |
| `duzlem_d_max_derece` | aynı, **büyüğü** | büyük kötü | 0..180° | düz içbükey dörtgende 180 (dış köşegen) |

Testlerle doğrulanmış kapalı biçimler: bükülmüş birim kare (bir köşe +h): `A = (-h/2, -h/2, 1)`, köşegen açıları
`acos(1/(1+h^2))` ve `acos(1/sqrt(1+2h^2))`; eyer altıgeni (köşeler ±h): `a = 1/sqrt(4h^2+1)`,
`b = h / sqrt(3 sqrt3 / 2)`, `c = atan(2h)`.  Düz girdide dördü de 0 (yuvarlama içinde); hafif (h=0.01) ve güçlü
(h=0.2) bükülmeyi dördü de aynı sırada sıralar.  Gerçek mesh'lerde (c) ~90° iken (a) ~0.84 olabilir: en kötü
yelpaze üçgeni yüz alanının %2–10'unu taşır ve katlanmıştır; (c) yereldir, (a) alan ortalamasıdır.

### 4.2 Diğer yüz ölçüleri

| ad | formül | yön |
|---|---|---|
| `alan` | `|A|` | — (boyutlu) |
| `alan_yelpaze` | `sum |t_i|` | — (boyutlu) |
| `kenar_orani` | yüzün en kısa kenarı / en uzun kenarı | küçük kötü |
| `ic_aci_max_derece` | en büyük iç açı, yüz normaline göre işaretli (0..360; >180 = refleks köşe) | büyük kötü |
| `icbukey_aci_derece` | OpenFOAM faceConcavity: refleks köşelerde `asin(|ê_prev x ê_next|)` (0..90) | büyük kötü |
| `ortogonal_olmama_derece` | `acos(A.d/(|A||d|))`, d = komşu hacim merkezi − sahip hacim merkezi; iç ve periyodik yüzler (komşu merkezi dönüşümle) | büyük kötü |
| `hacim_orani_R` | bölüm 5 | büyük kötü |

Yüz sayımları (`yuz_sayimlari`): içbükey (refleks köşe sinüsü < −1e-9), içbükey > 10°, ters yelpaze üçgenli,
doğrusal köşeli (|sin| < 1e-9, aynı yön), sıfır kenarlı, hücresine göre çok küçük (`|A| / hücre toplam alanı < 1e-6`),
üçgen/dörtgen/çokgen.

### 4.3 Hücre ölçüleri

| ad | formül | yön |
|---|---|---|
| `hacim` | diverjans: `V = 1/3 sum_f s_f (c_f - X0).A_f`, X0 = küresel kutu merkezi | küçük kötü |
| `hacim_yelpaze` | `V = 1/3 sum_f sum_i s_f (c_f - C).t_i` = `1/3 sum_f s_f A_f.(c_f - r_c)`, r_c = C = yüz merkezlerinin ortalaması | küçük kötü |
| `hacim_c0` | aynı formül, yüz merkezi = köşe ortalaması c0 | küçük kötü |
| `hacim_tanim_farki` | `|V_c0 - V_cf| / |V_cf|` (düz yüzlerde 0; yalnız bükülmüş yüzlerden) | büyük kötü |
| `kapalilik` | `|sum s A| / sum |A|` | büyük kötü |
| `yuz_alan_orani_hucre` | en küçük yüz alanı / hücrenin toplam yüz alanı | küçük kötü |
| `yuz_alan_orani_enbuyuk` | en küçük yüz alanı / en büyük yüz alanı | küçük kötü |
| `alt_tet_orani` | en küçük alt-tet (C, c_f, p_i, p_i+1) hacmi / (V / alt-tet sayısı); < 0 ters alt-tet | küçük kötü |
| `ortogonal_kalite` | Fluent Orthogonal Quality, `pmgui/quality_fluent.py` `OrthogonalQualityEvaluator` (yeniden kullanıldı) | küçük kötü |
| `hacim_gecis_SC`, `hacim_gecis_SC_korumali`, `SC_kup_koku`, `h_esdeger` | bölüm 5 | — |

Ortogonal kalite: yön büyük iyi, aralık −1..1, hücre başına; kapsam: hücrenin bütün yüzleri, her yüz için
`A.f/(|A||f|)` (f = yüz merkezi − hücre merkezi) ve `A.c/(|A||c|)` (c = komşu merkezi − hücre merkezi; sınır
yüzünde yok, periyodikte dönüştürülmüş komşu merkezi) terimlerinin en küçüğü; tet/prizma/piramitte
`min(ortogonallik, 1 − çarpıklık)`; merkez = hacim merkezi.  Geometri `pmgui/quality_geometry.py`'dan gelir
(aynı polyMesh dosyaları; backend değil).

Hacimlerde mutlak değer kullanılmaz: içe dönmüş hücre negatif çıkar.  `hacim` ve `hacim_yelpaze` aynı tanımın iki
farklı referans noktasıyla hesabıdır; kapalı hücrede eşittir, farkı (`yontem_farki_max_bagil`) açıklık / yuvarlama
göstergesidir.

## 5. Komşu hacim geçişi

* Komşu: **yüz paylaşan** hücreler (iç yüzler).  Sınır yüzleri atlanır; **periyodik yüzler de atlanır** (OpenFOAM'da
  sınır yüzüdür).  Aynı iki hücre arasındaki birden çok yüz aynı R'yi tekrarlar (yüz başına sayımda her yüz bir kez).
* Hacim: `hacim_yelpaze` (V_c = 1/3 sum s A.(c_f − r_c)).
* Fiziksel ölçü: `R_ij = max(V_i/V_j, V_j/V_i) >= 1`; V_i <= 0 ya da V_j <= 0 ise R tanımsız (NaN; V <= 0 zaten
  `hacim_pozitif` sert hatasıdır, korumadan bağımsız).  `SC_i = max_j R_ij`.
* Karşılaştırılabilir komşusu olmayan hücre uyumluluk için SC = 0 döndürür, ama **"komşu yok"** olarak ayrı sayılır
  (yalnız sınır yüzlü / komşuları geçersiz ayrımıyla) ve dağılımlara girmez — mükemmel geçiş sayılmaz.
* Korumalı (uyumluluk) ölçü: `V* = clip(V, eps, DBL_MAX)`, `q = V_i*/V_j*`; `q < eps -> DBL_MAX`, `q < 1 -> 1/q`,
  aksi halde q; komşular üzerinde max.  eps birim bağımlıdır, evrensel sabit değildir: birim testlerinde 1e-12;
  gerçek mesh'lerde varsayılan `1e-12 × (sınır kutusu köşegeni)^3` (ölçekle ölçeklenir; mm/m aynı kararı verir),
  `--sc-eps` ile değiştirilebilir ve rapora yazılır.  Korumalı biçim `1/(a/b)` hesapladığı için simetri bit düzeyinde
  değil ~1 ulp içindedir; fiziksel biçim bit düzeyinde simetriktir.
* `SC^(1/3)`: **eşdeğer hacim tabanlı uzunluk oranı**; gerçek kenar oranı DEĞİLDİR.
* `h_eq = (6 sqrt2 V)^(1/3)` (V > 0): hacmi V olan düzgün tetin kenarı; genel çokyüzlünün gerçek kenar uzunluğu
  DEĞİLDİR (test: eşit hacimli küp ve kaydırılmış paralelyüzde h_eq aynı, gerçek kenarlar farklı).
* Eşik sayımı: `R > eşik` (katı); `R == eşik` sayılmaz.  Yüz başına R ve hücre başına SC **iki ayrı dağılımdır**.
* Ayrım: yüz çiftleri `bl-bl`, `bl-cekirdek`, `cekirdek-cekirdek`; hücreler `bl`, `cekirdek` — BL hücreleri bölüm 6'daki
  topolojik tanımayla.
* Ayrıca iki yüz merkezi tanımıyla hacim farkı (`hacim_tanim_farki`): tüm hücrelerde, bükülmüş yüzlü hücrelerde
  (`duzlem_b > 1e-9` olan bir yüzü bulunan) ve düz yüzlü hücrelerde ayrı en büyük değer.

## 6. BL tanıma

`tools/bl_olcum.py` sıkı prizma sütun yürüyüşü (`sutun_yuru`) duvar türündeki yamalardan (tür adında `wall`),
derinlik 12'ye kadar.  Tanınan hücrenin alt halkada 2 ve üst halkada 2 düğümü olan dörtgen yüzü **BL yan yüzü**;
bütün düğümleri tek halkada olan iç yüz **BL kapak yüzü**.  Sınırlama: sıkı prizma ölçütü BL kökenini kanıtlamaz
(duvara bitişik tesadüfi prizma çekirdek hücreleri N+1. katman gibi görünebilir); köşe geçiş hücreleri dışarıda
kalabilir.

## 7. Periyodik çiftler

Her cyclic yama çifti bir kez: yüz sayıları eşit; yüz i ↔ yüz i; düğüm sayıları eşit; OpenFOAM sırası
`a_k ≈ T(b_((−k) mod n))` (komşu yüz ters sırada, 0. düğüm ortak).  T, yüz merkezi çiftlerinden uydurulur:
rotational (boundary'deki eksen/merkez, açı uydurulur; `rotationAngle` varsa karşılaştırma için yazılır) veya
translational; tür belirtilmemişse artığı küçük olan.  Tolerans: `matchTolerance` (yoksa 1e-4) × yüzün en kısa
kenarı.  Uyumsuzluklar ayrı sayılır: düğüm sayısı farklı, **sıra hatası** (başka bir dairesel kaydırma/yönde
eşleşiyor), geometrik uyumsuz.  Periyodik yüzlerde ortogonal olmama dönüştürülmüş komşu merkeziyle hesaplanır.

## 8. Eş-düzlemli parçalar (bölünmüş yüz tanıma)

(1) Aynı iki hücre arasındaki yüz grupları; (2) aynı sahip hücre + aynı yama + ortak kenar + ikili eş-düzlemlilik
ile bağlı sınır yüzleri.  Grup eş-düzlemli: her yüzün normalinin grup normaline (`sum A`) açısı < 0.5° ve bütün
düğümlerin grup düzlemine uzaklığı / sqrt(grup alanı) < 1e-4.  Eş-düzlemli grup = bölünmüş düz yüz olarak
tanınabilir; eş-düzlemli olmayan çoklu yüz grubu (iki hücre arasında kırık arayüz) ayrıca sayılır.  Köşeyi saran
aynı hücre yüzleri (eş-düzlemli değil) bağlanmaz.

## 9. Toleranslar ve ölçek

Bütün toleranslar boyutsuzdur (yerel uzunluk/alan ölçeğine göre): `kapalilik 1e-6`, `sifir_alan 1e-12 (çevre/n)^2`,
`hacim V/S^1.5 > 1e-12`, `icbukey/dogrusal sin 1e-9`, `yelpaze_dejenere 1e-9`, `esduzlem 0.5° / 1e-4`,
`periyodik matchTolerance × en kısa kenar`, korumalı hacim oranı `eps = 1e-12 L^3`.  Ölçek testi: bütün
koordinatlar 1/1024 ile çarpılınca (kesin) bütün boyutsuz sayılar bit düzeyinde aynı; 1000 ve 1e-3 ile 1e-9 bağıl
içinde aynı ve bütün kararlar/eşik sayımları aynı.  Uzunluk s, alan s², hacim s³ ile ölçeklenir (test edilmiştir).
Bir değer tam eşikteyse farklı birimdeki yuvarlama kararı değiştirebilir; bu, eşitlik kuralının doğal sonucudur.

## 10. OpenFOAM v1912 checkMesh ile çapraz denetim

`tools/checkmesh.sh <vaka>` (çıktılar `docs/poly_denetim_temel/checkmesh_*.txt`).  Bizim değerler JSON'daki
`capraz_openfoam` bloğundadır (OpenFOAM'un merkez tanımıyla hesaplanan düzlük yalnız bu karşılaştırma içindir).

| büyüklük | kutu (biz / checkMesh) | new3ar | new4 | sec |
|---|---|---|---|---|
| min hacim | 1.5434e-11 / 1.5434e-11 | 3.4650e-13 / 3.46497e-13 | 3.4104e-13 / 3.41043e-13 | 6.7907e-11 / 6.79075e-11 |
| toplam hacim | 1.50004e-05 / 1.50004e-05 | 0.00105659 / 0.00105659 | 0.00105659 / 0.00105659 | 1.78492e-05 / 1.78492e-05 |
| ortogonal olmama max (°) | 64.6932 / 64.6932 | 65.0848 / 65.0848 | 69.4050 / 69.3998 | 61.4950 / 61.495 |
| ortogonal olmama ortalaması (°), acos(ortalama cos) | 12.6937 / 12.6937 | 15.9285 / 15.9284 | 17.0967 / 17.0965 | 15.97 / 16.1563 |
| düzlük min (OpenFOAM merkezi) | 0.757438 / 0.757438 | 0.530822 / 0.530822 | 0.513070 / 0.51307 | 0.641607 / 0.641607 |
| düzlük < 0.8 yüz (OpenFOAM merkezi) | 4 / 4 | 462 / 462 | 754 / 754 | 11 / 11 |
| düzlük < 0.8 yüz (bizim `duzlem_a`) | 4 | 472 | 774 | 11 |
| bizim `duzlem_a` min | 0.757438 | 0.348297 | 0.405342 | 0.641607 |
| içbükey açı > 10° yüz | 269 / 269 | 5397 / 5397 | 7208 / 7208 | 165 / 165 |
| en büyük içbükey açı (°) | 89.8304 / 89.8304 | 90 / 90 | 90 / 90 | 87.9261 / 87.9261 |
| çoklu ara yüzlü komşu hücre çifti | 1122 / 1122 | 6834 / 6834 | 9240 / 9240 | 0 / (yok) |
| periyodik eşleşme | — | — | — | geçti, en büyük uzaklık/en kısa kenar 3.9e-13 / "Coupled point location match OK" |

Tanım farkları:
* **Düzlük:** OpenFOAM v1912 yüz merkezini işaretsiz `|t0_i|` ağırlıklarıyla alır; biz işaretli
  `sign(t0_i.n)|t0_i|` kullanırız.  Fark yalnız yelpaze üçgeni ters dönen (yıldız olmayan) bükülmüş yüzlerdedir
  (new3ar 279, new4 388 yüz); OpenFOAM merkeziyle checkMesh sayıları birebir tutar, bizim tanımla bu yüzlerde
  düzlük daha düşük çıkar.  OpenFOAM'un "average" değeri (0.996505) ile bizim yüz ortalamamız (0.996569) arasındaki
  6e-5 fark açıklanamadı (checkMesh'in ortalamaya giren yüz kümesi doğrulanmadı).
* **Ortogonal olmama ortalaması:** checkMesh `acos(ortalama cos)` verir (açıların ortalaması değil; bizim
  `ortogonal_olmama_derece` dağılımındaki ortalama açıların ortalamasıdır, kutu'da 8.20°).  new4 max'taki 0.005°
  fark hücre merkezi tanımındandır (bükülmüş yüzlerde yüz merkezi farkı).  sec'te checkMesh ortalaması periyodik
  yüzleri OpenFOAM'un kendi eşleşme dönüşümüyle içerir; bizim 15.97° ile 0.19° fark doğrulanmadı (yalnız iç
  yüzlerle 16.35°).
* **Face tets / concave cells / low volume ratio:** checkMesh new3ar'da 684, new4'te 1046 yüzü "face tets" hatası
  sayar (taban noktası ayrışımı, `tetBasePtIs`); bizim `alt_tet_orani` merkez (C, c_f) ayrışımıdır, eşdeğer değildir
  (ters alt-tetli hücre: new3ar 599, new4 744).  "Concave cells" ve "face volume ratio" hesaplanmadı.

## 11. Temel (önce) ölçümler — mevcut backend

Backend: klondaki `./polyMesher` (commit b71b236), `run/` içinden: `kutu.cfg` (1.3 s), `new3ar.cfg` (11.8 s),
`new4.cfg` (17.2 s), `sec.cfg` (0.5 s).  Raporlar: `docs/poly_denetim_temel/{kutu,new3ar,new4,sec}.{md,json}`.
Dört vakada da sert denetimler geçti.  Denetim süresi (okuma hariç / uçtan uca, 2 çekirdekli makine, yük ~3):
kutu 1.9 / 2.2 s, new3ar 8.0–8.9 / 8.5–16 s, new4 14 / 15–19 s, sec 0.7 / 1.0 s.

| büyüklük | kutu | new3ar | new4 | sec |
|---|---|---|---|---|
| hücre | 28242 | 101955 | 123862 | 8100 |
| yüz | 142846 | 487829 | 572198 | 39054 |
| sonuç | GEÇTİ | GEÇTİ | GEÇTİ | GEÇTİ |
| mesh/CAD hacim − 1 | 3.775e-4 | −3.89e-5 | −3.888e-5 | 4.206e-4 |
| min hacim (m³) | 1.543e-11 | 3.465e-13 | 3.41e-13 | 6.791e-11 |
| çoklu yüzlü hücre çifti | 1122 | 6834 | 9240 | 0 |
| (a) min, tümü | 0.7574 | 0.3483 | 0.4053 | 0.6416 |
| (a) min, iç (BL dışı) | 0.7574 | 0.3483 | 0.4838 | 0.6416 |
| (a) min, BL yan | 0.886 | 0.4965 | 0.4053 | 0.8345 |
| (a) min, BL kapak | 0.9453 | 0.7689 | 0.6055 | 0.8578 |
| (b) max, tümü | 0.4329 | 0.6415 | 0.6662 | 0.4561 |
| (b) max, BL yan | 0.2332 | 0.4186 | 0.4082 | 0.2944 |
| (b) max, sınır yamaları | 0.0336 | 0.1497 | 0.1652 | 0.0440 |
| (c) max °, tümü | 89.99 | 89.98 | 89.95 | 86.42 |
| (c) max °, BL yan | 59.91 | 89.54 | 89.9 | 53.67 |
| (d) max °, tümü (dörtgen) | 89.33 | 150.9 | 162.2 | 125.4 |
| (d) max °, BL yan | 76.63 | 136.5 | 162.2 | 77.4 |
| (a) < 0.99: iç (BL dışı) / BL yan / BL kapak / sınır | 14287 / 95 / 57 / 0 | 56929 / 6780 / 3728 / 157 | 57719 / 10856 / 5616 / 161 | 4441 / 118 / 66 / 0 |
| (c) > 10°: iç (BL dışı) / BL yan / BL kapak / sınır | 24061 / 97 / 95 / 0 | 78464 / 8435 / 5701 / 375 | 77856 / 13613 / 8597 / 374 | 6230 / 134 / 193 / 0 |
| içbükey yüz / > 10° | 1722 / 269 | 13885 / 5397 | 17798 / 7208 | 1000 / 165 |
| ters yelpaze üçgenli yüz | 4 | 279 | 388 | 6 |
| en küçük kenar oranı (yüz içi) | 0.01969 | 0.009182 | 0.004587 | 0.03525 |
| en küçük yüz alanı / hücre toplam alanı | 2.306e-4 | 5.679e-5 | 4.08e-5 | 3.875e-4 |
| en küçük yüz / en büyük yüz (hücre) | 1.631e-3 | 3.971e-4 | 1.656e-4 | 2.185e-3 |
| en küçük ortogonal kalite | 0.2326 | 0.2 | 0.0473 | 0.2034 |
| en büyük ortogonal olmama (°) | 64.69 | 65.08 | 69.41 | 61.49 |
| ters alt-tet içeren hücre | 7 | 599 | 744 | 8 |
| en büyük iki-tanım hacim farkı (V_c0 / V_cf) | 7.83e-3 | 4.39e-2 | 5.80e-2 | 9.38e-3 |
| SC P50 / P99 / max | 2.272 / 8.449 / 17.86 | 3.055 / 19.89 / 144.8 | 2.864 / 20.12 / 224.2 | 2.242 / 11.36 / 20.08 |
| R max: bl-bl / bl-çekirdek / çekirdek-çekirdek | 5.07 / 17.86 / 12.59 | 125.9 / 56.97 / 144.8 | 105.1 / 80.05 / 224.2 | 4.37 / 20.08 / 17.82 |
| R > 2 yüz: bl-bl / bl-çekirdek / çekirdek-çekirdek | 4864 / 4567 / 15758 | 38588 / 24240 / 73371 | 51979 / 24476 / 71193 | 1051 / 1394 / 6166 |
| komşu yok hücre | 0 | 0 | 0 | 0 |

Periyodik (sec): per1↔per2 898/898 yüz, rotational eksen (1,0,0), uydurulan açı −30.000° (per2 → per1), düğüm sayısı
farkı 0, sıra hatası 0, geometrik uyumsuz 0, en büyük uzaklık / en kısa kenar 3.9e-13.

Karşılaştırma aracının örneği: `docs/poly_denetim_temel/ornek_karsilastirma_new3ar_new4.md` (new3ar → new4: BL 3→4
katman; sınır uzaklığı en büyük 5.1e-5 m swirler_wall'da, toplam alan farkı −2e-6; BL toplam kalınlığı medyanı
swirler_wall 0.463 → 0.375 mm).

## 12. Referans mesh yeniden üretimi (sahibin Fluent poly BL3 swirler mesh'i)

`tools/referans_hacim_gecisi.py`, sonuç `docs/poly_denetim_temel/referans_hacim_gecisi.md` (+ `.json`), test
`tests/test_referans_hacim.py` (dosya yoksa atlanır).  **Bu sayılar tek bir mesh'in ölçümleridir; bizim
mesh'lerimiz için kabul eşiği değildir.**  H5'te yüz normali c0'a doğru bakar; okuyucu her yüzü açıkça ters çevirir
(çoğunluk testi yok), mutlak değer kullanmaz.  Sonuç: hücre/yüz/iç yüz sayıları, bütün R eşik sayımları ve en
büyük R'nin yüzü/hücreleri birebir; toplam/min/max hacim, R ve SC yüzdelikleri 4.5e-14 bağıl içinde (numpy
'linear' kuralı; diğer kurallar 1e-6..1e-4 farklı).  Bu uyum yüz merkezi ağırlığı `sign(t.n)|t|` iken sağlandı;
`t.n` ağırlığı en küçük hacimde 1.5e-3 fark veriyordu.  Aynı tanımın iki bağımsız hesabı (küresel / hücre referans
noktası) bütün hücrelerde en çok 1.4e-12 bağıl fark, kapanma hatası en çok 2.3e-16.  BL/çekirdek ayrımı dosyada
yoktur; raporlanan ayrım bizim topolojik sınıflandırmamızdır.

## 13. Formül denetimleri (`tests/test_tet_formulas.py`)

Bağımsız numpy uygulamaları (backend içe aktarılmaz): tet çevrel merkezi kapalı biçimi ile p0'a göre doğrusal çözüm
1000 iyi koşullu rastgele tette en büyük |fark|/R = 2.8e-15 (mutlak koordinatlı çözüm 6e-11: öteleme/boyut 1e6'ya
kadar, yuvarlama); dört köşeye uzaklık yayılımı 2.2e-14; düzgün tette `1 − V/((8/(9√3))R³) = 0` ve
`1 − 6√2 V/m6^(3/2) = 0`; 24 ağırlık merkezi alt-teti her biri V/24, köşe başına 6 tane V/4; üçgen çevrel merkezi;
çokgen alan vektörü (üçgen, bükülmüş dörtgen `0.5 (p2−p0)×(p3−p1)`, içbükey, öteleme/ölçek); işaretli merkez
içbükey ve rastgele yıldız olmayan çokgenlerde kesin merkez; kenar oranı kuralı `R² l1² < l2²` (eşitlikte
tetiklemez); uzaklık oranı koruyan ara değer; izdüşüm artığı (`x' = b + [(x−b).n] n` doğruya izdüşüm olarak, ve
düzleme izdüşüm `x − [(x−b).n] n`); en yakın düğüm uzaklığının yarısıyla sınırlı düzleştirme adımı.

## 14. BL → çekirdek arayüzü (`tools/bl_arayuz.py`)

* **Son katman prizması:** bölüm 6'daki yürüyüşte tanınan, üst kapak yüzü bir iç yüz olan ve o yüzün öbür
  tarafı BL hücresi OLMAYAN hücre.  **Arayüz yüzü** = bu üst kapak (her sütunda en çok bir; aynı yüz iki sütunda
  görünürse bir kez).  BL ile çekirdek arasındaki diğer iç yüzler **yan temas** olarak ayrıca sayılır.
* **Halkalar:** etiket −1 `bl` (son katman olmayan BL), 0 `bl_son`, 1..K `h1..hK` (h1: son katman prizmasıyla
  YÜZ paylaşan çekirdek hücresi; hk: h(k−1) ile yüz paylaşan, henüz etiketlenmemiş çekirdek hücresi), K+1
  `cekirdek_derin`.  Varsayılan K = 3 (`--halka`).  Hücre başına SC ve yüz başına R her etiket / etiket çifti için
  ayrı raporlanır (bütün mesh ve bölge içi).
* **Arayüz yüzü başına:** n_cap = arayüz yüzünün çekirdeğe bakan birim normali (yüz yönü sahip/komşu ile çevrilir,
  mutlak değer yok; `dn_isaretli_tN > 0` bunu doğrular); t_N = |(c_üst − c_alt).n_cap| (son katman prizmasının
  duvar tarafı ve kapak tarafı yüz merkezleri); h_cap iki tanım: `sqrt(|A_cap|)` ve kapak yüzünün ortalama kenar
  uzunluğu (`çevre/n`); c_BL, c_core hacim merkezleri; d = c_core − c_BL;
  `R = max(V_BL/V_core, V_core/V_BL)`, `d_n = |d.n_cap|`, `d_t = |d − (d.n_cap) n_cap|`; boyutsuz `d_n/t_N`,
  `d_t/h_cap`.  Biçim tanımlayıcıları (hacim oranı tek başına yetmez: ince prizmanın yanında izotrop çekirdek
  hücresi): prizma en-boy `h_cap/t_N`; çekirdek `h_eq/h_cap` (h_eq eşdeğer düzgün tet kenarı, gerçek kenar değil).
  Dağılımlar duvar yaması başına ve bütün yamalar için.  **İyi aralıklar proje seçimidir; araç yargılamaz.**
* Kapalı biçim testi (`test_bl_interface_closed_form`): iki ince hex katmanı (0.1, 0.12) + kaydırılmış çekirdek
  (yükseklik 0.5, üst kayma sh): t_N = 0.12, h_cap = 1, R = 0.5/0.12, d_n/t_N = 0.31/0.12, d_t/h_cap = sh/2,
  en-boy 1/0.12, h_eq/h_cap = (6√2·0.5)^(1/3); halkalar ve BL-son R = 1.2.

## 15. Bölge süzgeci

`--bolge kutu:xmin,ymin,zmin,xmax,ymax,zmax` veya `--bolge silindir:ax,ay,az,ox,oy,oz,r_ic,r_dis,s_min,s_max`
(eksen yönü, eksen üzerinde nokta, radyal aralık, eksen boyunca o noktadan uzaklık aralığı), **mesh biriminde**.
Hücre: hacim merkezi bölgede; yüz: yüz merkezi bölgede.  Verilince bütün ölçü tablolarına `bolge` grubu, hacim
geçişine `bolge`, `bolge_bl`, `bolge_cekirdek` hücre grupları ve `bolge:<çift>` yüz grupları, arayüze ve
halkalara "bölge içi" kapsamı eklenir; bölge tanımı ve hücre/yüz sayısı JSON'da `bolge` alanına yazılır.
Karşılaştırma aracı aynı bölgeyi iki vakaya da uygular.  Dar swirler kanalı için kullanılan bölge (swirler_wall
sınırlarından): x ekseni etrafında halka, r 5–19 mm, x −2…21 mm, yani m biriminde
`silindir:1,0,0,0,0,0,0.005,0.019,-0.002,0.021`.

## 16. Kesit dışa aktarımı (`tools/poly_kesit.py`)

Bir düzlemin kestiği hücreler (bir düğümü düzlemin her iki yanında olan; düzlemdeki düğüm '+' sayılır) için iki
VTK legacy ASCII POLYDATA dosyası: `_hucreler.vtk` bu hücrelerin **gerçek mesh yüzleri** (her yüz bir kez, çokgen
olarak, yeniden üçgenlenmeden; hücre verisi: yuz_id, sahip, komsu, duzlem_a/b/c) ve `_kesit.vtk` her hücrenin
düzlemle kesişim çokgeni (yüz kenarı kesişim noktaları, kenar anahtarıyla zincirlenir; hücre verisi: hucre_id,
hacim, SC, etiket).  Veriler FIELD bloğunda (her okuyucu bütün dizileri yükler).  Başlıkta vaka, parmak izi,
düzlem, bölge ve `--olcek` yazılır; `--olcek 1000` m'deki mesh'i mm'de yazar ki mm'deki referansla aynı kamera
kullanılabilsin.  **Bir görüntüleyicinin çokgenleri çizerken üçgenlemesi ve ışıklandırması mesh yüzleri
değildir:** bükülmüş çokgen ekranda katlanmış, düz yüz de yumuşatılmış normallerle kıvrık görünebilir.  Gerçek yüz
bükülmesi `duzlem_*` verisiyle okunmalı; düz gölgelendirme (flat shading) ve kenar çizimi önerilir.

## 17. BL → çekirdek temel ölçümleri

`docs/poly_denetim_temel/referans_bl_arayuz.md`: new3ar ile sahibin referans mesh'i yan yana (bütün mesh ve dar
kanal bölgesi).  Öne çıkan (yalnız ölçüm): arayüz R P50/P99 new3ar 2.84/17.6, referans 1.53/4.0; d_n/t_N P50
1.90 / 1.31; h1 halkası SC P50 7.38 / 3.17; çekirdek h_eq/h_cap (sqrtA) P50 1.90 / 1.55; prizma en-boy P50
3.41 / 3.46.  Referans sayıları tek bir mesh'in ölçümüdür, hedef değildir.  Referansın tam denetimi:
`referans_tam_denetim.{md,json}` (yalnız Fluent sırası nedeniyle `sahip_komsu` başarısız; diğer sert denetimler
geçer).

## 18. Sınırlar / doğrulanmamış

* Yalnız ASCII polyMesh okunur (`pmgui/meshio_poly.py`).
* BL tanıma sıkı prizma ölçütüdür (bölüm 6).
* checkMesh'in face-tets, concave-cells, face-volume-ratio, skewness, determinant ölçüleri yeniden üretilmedi.
* sec'te periyodik yüzlerin checkMesh ortalamasına katkısındaki 0.19° fark açıklanmadı; kutu'da checkMesh düzlük
  ortalamasındaki 6e-5 fark açıklanmadı.
* Sınır korunumunda "önce" yüzeyi yelpaze üçgenlemesidir; bükülmüş sınır yüzünde gerçek CAD yüzeyi değildir.
* Kesit dosyaları yalnız VTK okuyucuyla (sayılar, dizi adları, kesit alanı) denetlendi; bir görüntüleyicide çizilip
  gözle karşılaştırılmadı.  Çok eğrili (bir hücrede birden çok kapalı eğri) ve bükülmüş yüzlü kesitlerde kesişim
  çifti eşleştirmesi yüz sırasına göredir; belirsiz durumlarda çokgen sırası farklı olabilir.
* Arayüz tanımında 5 sütun (new3ar) iki arayüz yüzü verir (22767 son katman hücresi, 22772 arayüz yüzü); nedeni
  incelenmedi.

## 19. Feature çizgisi (CAD eğrisi) ihlali ölçümü (`tools/feat_ihlal.py`, `tools/feat_goster.py`)

Duvar poligonunun CAD yüz sınırını (CAD eğrisini) aşıp aşmadığını ölçen **bağımsız çapraz denetim**. Birincil kabul
ölçütü mesher'in kesin (topolojik) sayacıdır (`cad_siniri … asan_diger`); bu araç yalnız ağı ve `cad.vtk`'yı
(`polyMesher --tessellate geometry.step cad.vtk`) okur, mesher'in kararını / kayıtlarını kullanmaz (isteğe bağlı
`--kayit` yalnız birim ölçeği ve `igne_noktalari` için).

```
python3 tools/feat_ihlal.py --mesh <vaka|polyMesh> --cad cad.vtk [--haric-yuz 1,2,3,4,5,6] [--patch walls[,..]]
        [--olcek 1000] [--kayit polyMesher_kayit.json] [--json x.json] [--vtk ihlal.vtk] [--kapi]
        [--asama <PM_STAGE_DUMP dizini>] [--egri-nokta] [--feature-angle 40] [--esik 0.10] [--esik-bagimsiz 0.15] [--hmax r_cap]
python3 tools/feat_ihlal.py --yuzey surface.vtk --cad cad.vtk          # üçgen yüzey ağı, aynı ölçüt
python3 tools/feat_goster.py --mesh <vaka> --cad cad.vtk --merkez x,y,z --r 15 --json x.json --png a.png
python3 -m pytest -q tests/test_feat_ihlal.py
```

Çıkış kodu: `--kapi` ile `keskin + yumusak + teget > 0` → 1; mesh / CAD okunamazsa 2. scipy varsa `cKDTree`, yoksa numpy
ızgarası (aynı sonuç).

### 19.1 Ölçüt 1 — CAD yüz ataması
Poligonun her köşesi **kesin** en yakın CAD üçgenine (gerçek nokta–üçgen uzaklığı; poligon normaliyle ters bakan CAD
üçgenleri elenir) ve en yakın CAD eğrisine (gerçek nokta–doğru parçası uzaklığı) uzaklığı `dc` ile ilişkilendirilir.
`dc > max(0.05 h, 1e-6 × CAD kutu köşegeni)` olan köşe "iç nokta"dır (`h = √poligon alanı`). İki farklı CAD yüzünde iç
noktası olan poligon eğriyi aşar; derinlik = azınlık taraftaki en derin iç noktanın `dc`'si; **ihlal: derinlik > 0.10 h**.
Eski araçtaki ölçek bağımlılığı kalktı: CAD'in sabit 2.0 birimle inceltilmesi ve ağırlık merkezi KD-ağacı (k = 12) yerine
ilkel başına yarıçaplı (merkez + yarıçap) **sertifikalı arama** vardır: bir ilkel, en iyi uzaklık b iken yalnız
`|q − c| − r < b` ise daha yakın olabilir; her yarıçap seviyesinde bu top sorgulanır ve adayların hepsi gerçek uzaklıkla
değerlendirilir. Büyük üçgenler yalnız arama hızı için (düzlemsel → geometri aynı) ağın ortanca h'sinin 3 katı yarıçapa
parçalanır; `--hmax` bunu ezer ve **sonucu değiştirmez** (gen5: 1.5 → 40 hep aynı sayılar; CAD üçgenleri ×4 bölününce de aynı).
Eğri parçaları = her CAD yüzünün kendi sınır kenarlarından, komşu yüz üçgeni (başka yüzün en yakın üçgeni, ≤ 0.5 × kenar
boyu) bulunanlar (tek yüzün kendi dikişi eğri sayılmaz); eğrinin açısı = iki yandaki üçgen normalleri arası, çift başına medyan.

Sınıflar (CAD çifti açısı θ): `keskin` θ ≥ featureAngle · `yumusak` 5° ≤ θ < featureAngle · `teget` θ < 5° (eş düzlemli çift
`aci = 0.0`) · `igne` (poligon `--kayit` içindeki `igne_noktalari`ndan birine ≤ 2 h) · `olcum_belirsiz` (θ ≥ featureAngle ve
poligonun yelpaze-normal sapması < θ/4: neredeyse düzlemsel poligon büyük bir kırığı aşamaz → yüz ataması artefaktı) ·
`komsu_degil` (iki CAD yüzü ortak eğri paylaşmıyor). `dar` bayrağı (bilgi): poligonun dokunduğu ya da en yakın eğrisinin
yüzlerinden biri < 2 h genişlikte (genişlik ≈ 2A/çevre). Kapı yalnız `keskin + yumusak + teget` sayar.

### 19.2 Ölçüt 2 — CAD yüz atamasına hiç dayanmayan
* `cizgi_icinden`: CAD eğrisinden ≤ 0.25 × (p10 h) aralıkla alınan örnek noktalardan biri poligonun **iç kısmına** düşüyor
  (poligon ortalama düzlemine ≤ 0.3 h, sınıra > 0.15 h iç; poligon normali eğrinin iki yan üçgeninden en az biriyle aynı yöne
  bakmalı — ince levhanın ters yüzündeki eğriyi saymamak için). Sınıf: eğrinin kendi θ'sı.
* `bukulme`: `cizgi_icinden` poligonlarından θ ≥ 5° olup yelpaze-normal sapması ≥ θ/2 olanlar (kırığın üzerinde bükülmüş;
  teğeti yakalamaz). `bukulme_yakin`: planlayıcının tanımı (eğriye ≤ 0.5 h yakın tüm poligonlar) — yalnız yakınlık
  olduğundan eğri yüzeylerde de tetiklenir, **ayırt ediciliği düşük** (bilgi).
* `duzlemsellik`: köşelerin ortalama düzleme uzaklığı / h dağılımı (bilgi).
* `--egri-nokta`: eğriye ≤ 0.25 h yakın duvar noktalarının eğriye uzaklık / h dağılımı (p50/p90/p99/p100).
* `--asama`: `PM_STAGE_DUMP` altındaki her aşama dizini için ihlal tablosu (BLJOIN → … → PLANAR).

### 19.3 Doğrulanmış sayılar (2026-12-03)
| Ağ | Eski araç (hmax 2.0) | Planlayıcı ince ölçüm | `feat_ihlal.py` |
|---|---|---|---|
| swirler v33.1 | 2589 (230 / 1041 / 1318) | 2203 (0 / 1330 / 873) | **2203** (keskin 0 / 1496 / 707); bağımsız 2203 |
| swirler prototip (`sw_0`, `sw_g`) | 655 (230 / 123 / 302) | 0 | **0**; bağımsız 0 |
| gen5 kullanıcı ağı (v33.1) | 5511 (163 / 1878 / 3467) | 5472 (124 / 1947 / 3398) | 5371 (25 / 1948 / 3398) + 50 `olcum_belirsiz` + 2 `komsu_degil`; yumuşak + teğet **5346** |
| gen5 prototip (`g5_0`) | 88 (hepsi keskin) | 49 (hepsi 170°) | **0**, `olcum_belirsiz` 0 |
| gen5 iğne korumalı (`g5_g`) | – | 17 yumuşak | **17** yumuşak (`--kayit` iğne noktası yok) |
| `run/accept` 11 vaka (prototip kuralı) | – | – | **0** hepsi |
| `cad_dikis` mini vaka: ref / `b_new` / katmansız `n_new` | – | 139 / 0 / 139 | **139 / 0 / 139**; bağımsız aynı |

gen5 kullanıcı ağındaki 25 `keskin` ihlal 40.9–43.2° çiftlerindedir (40-46, 109-115, 42-48, 111-117, 29-148, 17-79): CAD'de ≥ 40°
ama ayrık yüzey normali yer yer 40° altında olduğu için v33.1'in açı kuralı bunları kaçırır; poligon sapması 10.4–18.6°
(> θ/4). Aynı çiftlerde 50 poligon `olcum_belirsiz` sınıfına düşer (θ/4 süzgeci, plan F4 adım 3): sapmaları 0–8°, yani
**PLANAR ile neredeyse düzlemsel** poligonlar; 170° çiftlerinde (g5_0 çözümsüz 49) bu süzgeç haklıdır ama 41–42° çiftlerinde düzlemsel
bir poligonun kırığın köşesini kesmesi geometrik olarak mümkündür, yani bunlar gerçek olabilir. Süzgeç yüzden ayrı raporlanır, saklanmaz;
`--belirsiz-oran 0` ile kapatılırsa gen5 kullanıcı ağı `keskin = 75` olur (yumuşak/teğet değişmez). Karar planlayıcıda.

Performans (2 çekirdek, makine ortak kullanımda olduğundan üst değerler yükte): gen5 kullanıcı ağı (1.16 M hücre, 112 138 duvar
poligonu, 80 k CAD üçgeni) **~6 s / tepe 0.9 GB**; CAD üçgenleri ×4 (320 k) **12 s / 1.0 GB**. Eski araç: 32 s / 1.75 GB (hmax 2.0);
ince inceltmede 13.5 M üçgen, ~4.5 GB.

### 19.4 Sınırlar
* Eğri açısı CAD tessellation'ına bağlıdır (uzun, tek parçalı eğri kenarlarında açı iki örnekten gelir; ör. 18-64: 8.3°, ayna
  çifti 98-133: 14.3°). Sınıf sınırına (5°, featureAngle) yakın çiftlerde yumuşak / teğet ayrımı kayabilir; toplam kayıt aynıdır.
* `cizgi_icinden` ince levhalarda (kalınlık < 0.3 h) yalnız taraf kapısıyla (iki yan üçgen normali) korunur.
* `igne_noktalari` CAD biriminde varsayılır; kayıt alanı F2 ile gelir (yoksa `igne` sınıfı boş kalır).
* Dikişsiz yüzeylerde (tek yüz) ihlal tanımsızdır; tek yüzün kendi dikişi (silindir, periyodik) eğri sayılmaz.
