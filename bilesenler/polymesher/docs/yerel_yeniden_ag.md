# Yerel yeniden ağ (tasarım bölgesi) — `pmyerel`

Durum: **v1, 2026-12-18** (periyodik yamayla kesişen arayüz ve Workbench Ağ hücresi ayarı dahil); **2026-12-23:** bölgeden bağımsız boyut alanı (bölüm 2.7, 4b, 4c). Tasarım yinelemesinde (CAD'de bir parametre değişir, STEP yeniden yazılır) önceki ağın değişmeyen
kısmı korunur, yalnız değişen bölge yeniden ağlanır ve uyumlu (conformal) tek OpenFOAM polyMesh'e birleştirilir.
Bölgeli ağ sözleşmesinin (`docs/bolgeli_ag_sozlesmesi.md`: `interfaceWrite` / `interfaceRead` / `.pmif`) üzerine kuruludur.

Paket: `bilesenler/polymesher/pmyerel/` — saf Python + numpy (Gmsh Python modülü ve PyQt gerekmez). polyMesher'da iki yeni
komut satırı kipi kullanır (`pm_yerel.hpp`, `mimesh/mm_yerel.hpp`): `--faces-json`, `--split`.

## 1. Akış

```
yeni STEP + cfg ──► yüz imzaları (--faces-json) ──► fark (eski ↔ yeni) ──► tasarım bölgesi (kesim düzlemleri)
      ──► kesim (--split) + bölge cfg'leri ──► parmak izi değişen bölgeler polyMesher ile ağlanır (diğerleri önbellekten)
      ──► N bölge birleştirme ──► bağımsız denetim ──► polyMesh + hucreEslesme + cellZones + yerel_yeniden_ag.json
```

| Kip | Ne zaman | Ne yapılır |
|---|---|---|
| `tam` | önceki durum yok; yerel ön koşul tutmadı; bölgeli koşu başarısız | tek parça ağ; STEP ve yüz imzaları durum dizinine yazılır |
| `bolgeli_ilk` | önceki ağ tek parçaydı ve yerel bir değişiklik bulundu; bölge sabitlendi; bölgeler yeniden seçildi; ayarlar değişti | bütün bölgeler ağlanır (tek seferlik kuruluş), birleştirilir |
| `yerel` | önceki durum bölgeli, değişiklik bir bölgenin içinde | yalnız parmak izi değişen bölge(ler); diğerleri önbellekten; hücre eşlemesi |
| `ayni` | geometri, ayarlar, program aynı ve çıktı yerinde | hiçbir şey; çıktıya dokunulmaz |

Başarısız her ön koşul ve her polyMesher / birleştirme / denetim hatası **nedeniyle birlikte tam ağa döner**
(`yerel=hayir neden=...`); eski ağ sessizce yerinde bırakılmaz. Başarısız bölgeli koşunun dosyaları (cfg, günlük, `.pmif`)
tanı için `<durum>/basarisiz/` altında saklanır (yalnız sonuncusu).

## 2. Parçalar

### 2.1 Yüz imzaları ve fark (`fark`)
`polyMesher --faces-json` her yüz için numara (`--list` ile aynı), tür, alan, merkez, sınır kutusu, çevre, sınır eğrileri ve
STEP `ADVANCED_FACE` adını (OCCT'li derleme), her eğri için tür / uzunluk / merkez / kutu verir. Eşleme:
1. tam imza (tür, alan, merkez, kutu, çevre, eğri sayısı; tolerans model köşegeninin 1e-6'sı) → **aynı**;
2. kalanlar: ad iki tarafta tekse ada göre, değilse ortak **değişmemiş sınır eğrilerine** göre → **değişen** çift;
3. gerisi **eklenen** / **silinen**.

Değişen kutu (eski ∪ yeni): eklenen / silinen yüzlerin kutuları + değişen çiftlerde **yalnız değişen eğrilerin** kutuları
(yüzeyi analitik — düzlem, silindir, koni, küre, torus — ve en az bir eğrisi korunmuş yüz: delik taşınan düz duvar gibi).
Analitik olmayan (B-spline) ya da hiçbir eğrisi korunmayan değişen yüz bütün kutusuyla sayılır (temkinli).
**Uzayan / kısalan doğru kenarlar** (`fark._egri_kutulari`): değişen eğrilerden biri eski, biri yeni geometride aynı doğru
üzerinde duran ve örtüşen iki doğru parçasıysa (komşu özelliğin kayması yüzünden bir ucu oynayan uzun kenar: ör. basamağı
eksenel kayan bir göbeğin ana doğrusu) yalnız **fark aralığı** (iki uçtaki oynayan kısımlar) kutuya girer; kenarın değişmeyen
uzun kısmı değişmiş sayılmaz. Eşleşmeyen eğriler (yay, spline, başka doğru üzerindeki kenar) bütün kutularıyla sayılır.
Yama ataması (cfg `patch ... faces`) imzanın parçasıdır: yama değişikliği de bölgeyi "değişmiş" yapar.

### 2.2 Tasarım bölgesi (`bolge`)
Koordinat eksenine dik düzlemler (v1). Değişen kutu `pay` kadar genişletilir:

    pay = k × en büyük hücre boyu (maxCellSize / maxSize) + toplam sınır tabakası kalınlığı (cfg `layers`) + ek_pay      (k vars. 2)

İki yanda en az `max(2 × hücre boyu, pay)` kalınlığında sabit bölge kalıyorsa düzlem konur: 3 bölge (dilim) ya da değişiklik
uçtaysa 2 bölge; birden çok eksen uygunsa tasarım bölgesinin payı en küçük olan seçilir. Kullanıcı düzlemleri sabitleyebilir
(`sabit_duzlemler`). Ret → tam ağ: değişen yüz yok; hiçbir eksende sabit bölge kalmıyor; tasarım bölgesi alanın
`en_cok_oran` (vars. 0.6) payından büyük; periyodiklik ekseni bırakmıyor (dönel: yalnız dönme ekseni; ötelemeli: öteleme
yönüne dik eksenler); kesim düzlemindeki kesit eski ve yeni CAD'de farklı; düzlem değişikliği kesiyor.
Sonraki koşularda değişiklik bir düzleme `yerel_k` (vars. 1) ile hesaplanan paydan yakınsa bölgeler **yeniden seçilir**
(yeni tek seferlik kuruluş).

### 2.3 Kesim (`kes`)
`polyMesher --split <step> <önek> plane px py pz nx ny nz [plane ...]` (OCCT `BRepAlgoAPI_Splitter`, Gmsh'siz): her bölge
`<önek>_<i>.step`, yüz kökenleri `<önek>.json` (asıl yüz numarası ya da kesim düzlemi; bölme geçmişinden). Asıl yüz adları
ve `arayuz_<k>` adları bölge STEP'ine `ADVANCED_FACE` adı olarak yazılır. Python tarafı bölge STEP'ini `--faces-json` ile
yeniden okur, yüzleri köken kaydına imzayla eşler ve bölge cfg'sini yazar:
* `patch` satırları yeni yüz numaralarıyla (asıl sırada), hiçbir yamada olmayan yüzler açıkça `defaultPatch` yamasında,
  kesim yüzleri `patch arayuz_<k> type patch`;
* `minSize` / `maxSize` **tam modelin** kutusundan açıkça yazılır (verilmemişse polyMesher bunları kutudan türetir; bölgenin
  küçük kutusu ağı inceltirdi — ölçüldü: 33 148 yerine 127 642 hücre);
* `layers ... patches`, `faceSize`, `gapCells ... patches`, `periodic` yalnız bölgede bulunan yamalarla;
* `regionName b<i>`, `interfaceWrite|interfaceRead arayuz_<k> ../arayuz_<k>.pmif`, `output openfoam vaka`;
* atlanır (uyarıyla): `surfaceImprove on`, `surfaceLoad`, `surfaceSave`; ret (tam ağ): `layerMethod legacy` + katman,
  `patch ... label|near`, `boiBody volume`, çok katılı geometri, `output fluent`, kesimden sonra parçalanan bölge.

Roller: ilk kuruluşta tasarım bölgesi bütün arayüzlerini **okur**, sabit bölgeler **yazar**. Yerel koşuda değişmeyen
bölgelerin rolleri (dolayısıyla cfg'leri ve parmak izleri) aynı kalır; değişen bölge değişmeyen komşusunun arayüzünü kayıttan
okur. Değişen bölge o arayüzü daha önce **kendisi yazmışsa** (tasarım bölgesinin dışındaki bir değişiklik) kaydın **ayna**
kopyasını okur (`arayuz_<k>.ayna.pmif`: `section poly` yüz döngüleri ters, SHA yeniden hesaplanır; `pmyerel/pmif.py`), çünkü
okuyan bölge kaydı karşı taraftan bakıyormuş gibi kurar. Ölçüm: 1596/1596 nokta bit aynı, 999/999 yüz eşleşti.

### 2.4 Önbellek (`onbellek`)
Parmak izi = polyMesher SHA-256 + çekirdek + bölge cfg'sinin etkin satırları (`patch` / `geometry` / `output` hariç) + bölgenin
**geometrik** imzası (yüz imzaları + yama adları; STEP baytları değil) + okunan `.pmif` SHA-256'ları. Değişmeyen ve artefaktı
(ağ dosyalarının boyutları, yazdığı `.pmif` SHA'sı) yerinde duran bölge yeniden ağlanmaz. Ayar değişikliği bütün parmak
izlerini değiştirir → bütün bölgeler yeniden ağlanır.

Durum dizini:
```
<durum>/durum.json            kip, plan, roller, bölge parmak izleri, birleştirme sırası
<durum>/geometri.step         son ağlanan STEP ve yüz imzaları (geometri.yuzler.json)
<durum>/boyut.pmb             tek parça modelin boyut kaydı, son ağlanan geometrinin yüz numaralarıyla (bölüm 2.7)
<durum>/bolgeler/b<i>/        bolge.step, bolge.cfg, boyut.pmb, gunluk.txt, parmakizi.json, vaka/ (bölge polyMesh + bolge_artefakt.json)
<durum>/bolgeler/arayuz_<k>.pmif [+ .ayna.pmif]
<durum>/yeni/                 son koşunun çalışma dosyaları (kesim çıktıları, tek parça koşu)
```

### 2.5 Birleştirme (`birlestir`) ve denetim (`denetim`)
Sözleşme bölüm 4–5 kuralları, N bölge, numpy ile vektörel: arayüz noktaları **bit bit** eşlenir (snap / tolerans yok; tutmazsa
hata → tam ağ), arayüz yüzleri iç yüz olur, iç yüzler üst üçgen sırada, sınır yamaları ada göre birleşir ve `type / nFaces /
startFace` dışındaki girdiler (cyclic: `neighbourPatch`, `transform`, `rotationAxis` ...) korunur. Cyclic çiftin iki yarısı aynı
bölgelerde eşit yüz sayısıyla bulunmalıdır (i. yüz eşleşmesi bölge sırasıyla art arda eklenerek korunur; denetlenir).
Okunan / yazılan biçimler: ikili (`label=32|64`, `faceCompactList`) ve ASCII.

Birleşik ağ her koşuda bağımsız denetlenir: sıra kuralları (owner < neighbour, üst üçgen), yama aralıkları, kullanılmayan
nokta, kapalı hücreler (alan vektörleri toplamı), pozitif hacim, cyclic i. yüz eşleşmesi, non-orthogonality / skewness
(cfg `maxNonOrtho` / `maxSkewness` aşılırsa uyarı), ve kenar-yüz topolojisi (her hücre kenarı tam iki yüzde) — varsayılan
`denetim="arayuz"` ile yalnız arayüze komşu hücrelerde (bölge ağları polyMesher'ın kendi CHECK aşamasından geçmiştir),
`"tam"` ile bütün hücrelerde. Denetim geçmezse tam ağa dönülür.

### 2.6 Çözücü için hücre eşlemesi (sözleşme)
Birleşik ağda her koşuda yazılır:

| Dosya | İçerik |
|---|---|
| `constant/polyMesh/hucreEslesme` | OpenFOAM `labelList`, uzunluk = yeni hücre sayısı; değer = **önceki** birleşik ağdaki hücre indisi, yeniden ağlanan hücrelerde `-1` (`tam` / `bolgeli_ilk`: hepsi `-1`) |
| `constant/polyMesh/cellZones` | `yenidenAglanan` bölgesi: yeni (eşlemesi `-1`) hücreler |
| `constant/polyMesh.onceki/` | üzerine yazılan önceki ağ (yeniden adlandırma; `onceki_sakla=False` ile kapatılır) |
| `yerel_yeniden_ag.json` | şema `pmyerel-yerel/1`: `kip`, `yerel`, `neden[]`, `uyarilar[]`, `onceki_ag`, `hucre{toplam, korunan, yeni}`, `fark{degisen, eklenen, silinen, degisen_kutu}`, `plan`, `kesim_duzlemleri[[px,py,pz,nx,ny,nz]]` (geometri birimi, `scale` öncesi), `bolgeler[{ad, yeniden_kullanildi, neden, hucre, ofset, sure_s, aralik, roller}]`, `sureler{}`, `denetim{}` |

Korunan bölgeler birleşik ağda **önce**, yeniden ağlananlar **sonda** yer alır: korunan hücreler öne toplanır (tasarım bölgesi
tekrar tekrar değişiyorsa indisleri hiç kaymaz). `python -m pmyerel eslesme <vaka> <vaka>/constant/polyMesh.onceki` korunan
hücrelerin merkez ve hacimlerini önceki ağla karşılaştırır.

### 2.7 Bölgeden bağımsız boyut alanı (`boyut`, 2026-12-23)

Sorun: `faceSizing auto` (varsayılan) ve `uniform` kiplerinde eğri bir CAD yüzünün boyu yüzün **tamamından** hesaplanır
(yüzey geçiş-1 düğüm boylarının alt çeyreği, sonra komşu yüzlerle `faceSizeRatio` yayılımı); düzlem yüzler ve hacim, eğri yüz /
eğri kaynaklarından `growthRate` ile büyür. Kesilmiş bir bölge yalnız kendi parçasını gördüğünde aynı yüzün parçaları bölgeden
bölgeye farklı boy alıyordu: eksenel swirler sektöründe göbek / kasa silindirleri kanatlı dilimde ince, komşu dilimlerde kaba
çıkıyor, bölünmüş ağ tek parça ağın 0.58'i kadar hücre içeriyor ve arayüzde boy bir hücrede sıçrıyordu (bölüm 4b).

Çözüm — bölgenin boyut alanı tek parça modeldeki ile **aynı kaynaklardan** kurulur:

1. **Kayıt.** Tek seferlik bölgeli kuruluşta polyMesher tek parça modelin yüzey geçiş-1 boyut alanını yazar
   (`sizeRecordWrite boyut_tam.pmb` + `sizeRecordOnly on`: yalnız geçiş-1, ağ üretilmez; ölçülen süre 0.12 s): her CAD yüzünün
   boyu (yayılımdan sonra) ve `auto` kipinde kademeli alanın kaynakları (nokta + boy). Biçim: `PMBOYUT 1` / `F <yüz> <h>` /
   `S <x> <y> <z> <h>` / `end` (metin, `%.17g`).
2. **Bölge kaydı.** `pmyerel/boyut.py` kaydı her bölgenin yüz numaralarına çevirir (`--split` köken kaydıyla) ve bölgenin
   **dışında** kalan kaynaklardan bölgeye etkisi olabilenleri ekler (`h + (growthRate - 1) × uzaklık < en büyük boy`). Bölge
   cfg'sine `sizeRecordRead boyut.pmb` yazılır; polyMesher kayıttaki yüz boylarını aynen kullanır (bölgenin kendi çeyreği ve
   komşuluk yayılımı o yüzleri değiştirmez; kayıtta olmayan yüzler — arayüz yüzleri, yeni yüzler — eskisi gibi hesaplanır ve
   yayılımla kayıtlı komşularına uyar) ve dış kaynakları kademeli alana ekler.
3. **Yerel koşu.** Kayıt durum dizininde saklanır (`<durum>/boyut.pmb`) ve her koşuda yeni geometrinin yüz numaralarına taşınır:
   aynı kalan yüzler ve **birden çok bölgeye yayılan (kesilen) değişen yüzler** eski boyunu korur; tümüyle tasarım bölgesinde
   kalan değişen / yeni yüzler boyunu bölgenin kendi geçiş-1'inden alır (yüzün tamamı bölgede olduğundan tek parça modelle aynı
   girdidir). Kaynaklar kuruluştaki haliyle kalır. Böylece korunan bölgelerin kaydı bayt bayt aynı kalır (parmak izi
   değişmez, yeniden ağlanmaz) ve yeniden ağlanan bölge, kesilen yüzlerde korunan komşusuyla aynı boyu kullanır; yerel koşuda
   tek parça model yeniden ağlanmaz. Kayıt, bölgenin parmak izine `boyut_sha256` olarak girer (yalnız kayıt varken).

Kapsam ve sınırlar: `faceSizing auto | uniform` (`graded` / `local` kiplerinde kayıt üretilmez; `local` zaten konuma göre
hesaplar). Kayıt üretilemezse (ör. `sizeRecord*` anahtarlarını bilmeyen eski polyMesher) uyarıyla eski davranışa dönülür.
Tümüyle tasarım bölgesinde kalan yeni bir yüz, kayıtlı (sabit) komşusunu `faceSizeRatio` ile inceltemez: komşu yüz korunan
bölgelere de yayıldığı için boyu bilerek sabit tutulur. **Kapatma:** `PMYEREL_BOYUT=0` ortam değişkeni ya da
`calistir(..., boyut=False)` / `--boyut-kapali` (kayıt üretilmez, bölge cfg'leri eskisiyle aynıdır); polyMesher tarafında
`PM_BOYUT_KAYDI=0` `sizeRecordRead` satırını yok sayar.

**Arayüzün gerçek kenar boyları (`interfaceSizing`, isteğe bağlı, varsayılan `off`).** Okuyan bölge dondurulmuş arayüz
kaydındaki (`.pmif`, `section surface`) düğümleri ve gerçek kenar boylarını (sınır eğrisi düğümünde eğri kenarları, iç düğümde
üçgen kenarları; iki kez komşu ortalaması) boyut kaynağı yapabilir: `on` = üst sınır (`h ≤ h_arayüz + (growthRate - 1) d`:
kademeli alanın kaynağı, "yüz / eğri başına tek boy"da kelepçe), `buffer` = ayrıca alt sınır / tampon halka
(`h ≥ h_arayüz - (growthRate - 1) d`: hacim, yüzler ve tek boylu eğriler). `calistir(..., arayuz_boyut="on" | "buffer")` /
`--arayuz-boyut`; `PM_ARAYUZ_BOYUT=0` her zaman kapatır. Ölçüm (bölüm 4b): boyut kaydı varken `on` / `buffer` ölçülebilir ek
kazanç vermedi (iki taraf zaten aynı alanı kullanıyor; gerçek yüzey kenarları hedef boydan sistematik kısa olduğundan `on`
okuyan tarafı hafifçe inceltiyor). `buffer` kayıtsız koşuda arayüz hacim oranı ortancasını 1.54'ten 1.19–1.23'e indirdi, ama
dar katmanlı bir tasarım bölgesinde (basamaklı sektör) eğri duvarı arayüz yakınında kabalaştırıp bölgeyi geçersiz yaptı
(→ tam ağa dönüş). Bu yüzden varsayılan kapalıdır; kayıt kullanılamayan durumlar için seçenek olarak durur.

## 3. Kullanım

Python (Workbench motoru bu çağrıyı yapar; hücre ayarı için bölüm 4a):
```python
from pmyerel.calistir import calistir          # paket düzeyinde: pmyerel.yerel_ag
r = calistir(exe, cfg, durum, step=None, cikis=None, sabit_duzlemler=None, eksenler=None, k=2.0, yerel_k=1.0, ek_pay=0.0,
             en_cok_oran=0.6, tolerans=1e-6, zorla_tam=False, onceki_sakla=True, denetim="arayuz", bicim=None, cekirdek=None,
             zaman_asimi=None, gunluk=None, iptal=None, boyut=True, arayuz_boyut=None)
# r["durum"] tamam | hata | iptal;  r["kip"] tam | bolgeli_ilk | yerel | ayni;  r["ozet"] "durum=... kip=... yerel=... neden=..."
```
`sabit_duzlemler = {"eksen": "x", "konumlar": [15.0, 36.0], "tasarim": 1}`; `gunluk(str)` ilerleme satırları; `iptal()`
True dönerse süreç öldürülür. Diğer işlevler: `pmyerel.yuzler_json`, `yuz_farki`, `bolge_sec`, `sabit_plan`, `step_kes`,
`bolgeleri_birlestir`, `denetle`, `eslesme_dogrula`, `polymesh_oku`, `polymesh_yaz`.

Komut satırı (`bilesenler/polymesher` dizininden; stdout JSON, çıkış 0 = tamam, 2 = hata / ret):
```
python -m pmyerel calistir --exe polyMesher --cfg vaka.cfg --durum durum [--step yeni.step] [--cikis vaka]
                           [--eksen x --duzlem 15 --duzlem 36 [--tasarim 1]] [--eksenler x] [--k 2] [--yerel-k 1]
                           [--ek-pay 0] [--en-cok-oran 0.6] [--tam] [--onceki-saklama] [--denetim arayuz|tam|yok] [--ascii]
                           [--boyut-kapali] [--arayuz-boyut on|buffer|off]
python -m pmyerel yuzler --exe polyMesher model.step
python -m pmyerel fark   --exe polyMesher --eski a.step --yeni b.step [--cfg-eski a.cfg --cfg-yeni b.cfg]
python -m pmyerel bolge  --exe polyMesher --eski a.step --yeni b.step --cfg b.cfg
python -m pmyerel birlestir --cikis vaka b1/vaka b2/vaka [...] [--arayuz arayuz_1:0:1 ...]
python -m pmyerel denetle vaka        python -m pmyerel eslesme vaka vaka/constant/polyMesh.onceki
python -m pmyerel durum --durum durum
```
polyMesher her zaman dosyaların dizininde ve göreli adlarla çalıştırılır: boşluklu / ASCII dışı yollar komut satırına ve cfg'ye
girmez.

polyMesher kipleri:
```
polyMesher --faces-json model.step [cikti.json]        (çekirdek: PM_MESHER=gmsh|mimesh, --list gibi; iki çekirdekte aynı numaralar)
polyMesher --split model.step onek plane px py pz nx ny nz [plane ...]     (yalnız OCCT'li derleme)
```

## 4. Ölçümler (2026-12-18, Linux, 4 çekirdek, `mesher mimesh`, 3 katman)

`python3 bench/e2e_yerel.py --pm <polyMesher> --is <dizin> [--L ..] [--maxsize ..]`: L × 20 × 20 kutu, z boyunca delik;
iterasyon 1 deliği 1.0 kaydırır (tek seferlik bölgeli kuruluş), iterasyon 2 0.5 kaydırıp yarıçapı 0.5 küçültür (yerel).

| Vaka | hücre (tam) | bölgeli ilk | yerel: yeniden ağlanan / toplam | korunan | yerel süre | tam süre | hızlanma | yalnız ağ süresi yerel / tam |
|---|---|---|---|---|---|---|---|---|
| L 120, maxSize 1.0 | 98 285 | 7.3 s | 13 677 / 100 126 | %86.3 | 2.4 s | 5.7 s | ×2.4 | 0.87 s / 5.6 s |
| L 240, maxSize 1.0 | 194 267 | 13.6 s | 13 635 / 188 197 | %92.8 | 3.2 s | 12.2 s | ×3.8 | 0.82 s / 12.1 s |
| L 120, maxSize 0.6 | 316 360 | 34.0 s | 38 688 / 313 356 | %87.6 | 6.4 s | 37.1 s | ×5.8 | 2.3 s / 37.0 s |

Yerel koşunun ağ dışı süresi (≈ %50–75'i) birleşik ağın bağımsız denetimidir (O(hücre); `--denetim yok` ile kapatılabilir).
Her vakada: birleşik ağ geçerli (pmyerel denetimi + `pmgui.meshio_poly.validate_mesh`), kapalılık ≤ 2.3e-16, kenar-yüz
ihlali 0, non-orthogonality en çok 65.4° (tam ağ 65.3°), skewness en çok 1.56 (tam ağ 1.63); kesim düzlemindeki yüzlerde
non-orthogonality en çok 18.0°; korunan hücrelerin merkez sapması 3.4e-16 × köşegen. Zaman ölçümleri paylaşılan makinede
±%30 oynar.

Testler: `python -m pytest -q tests/test_yerel_fark.py tests/test_yerel_birlestir.py` (polyMesher gerekmez),
`PM_BIN=<polyMesher> python -m pytest -q tests/test_yerel_e2e.py` (gmsh Python modülü yalnız test geometrisi için).
Workbench motoru: depo kökünden `python -m pytest -q tests/test_mesh_yerel.py` (`PM_BIN` verilirse gerçek polyMesher ile
motorun uçtan uca testi de koşar).

## 4b. Boyut sürekliliği ölçümü (2026-12-23, Linux, 4 çekirdek, `mesher mimesh`, 3 katman)

`python3 bench/yerel_boyut_olcum.py <polyMesher> <iş dizini> <vaka> [iş parçacığı] [ek cfg satırı ...]` — zincir: tek parça →
tek seferlik bölgeli kuruluş → yerel; adım 1 ve 2'nin geometrisi ayrıca tek parça ağlanır. Vakalar: **eksenel swirler** (45°
periyodik halka sektörü, göbek r 15 / kasa r 25, x 0..60, tek düz kanat; kanat 35° → 38° → 42°, x 30 → 30.5 → 31; `minSize 0.4`,
`maxSize 1.5`), **basamaklı sektör** (`tests/test_yerel_e2e.py::sektor_uret`; göbek basamağı r 12 → 12.8 → 13.5), **delikli kutu**
(60 × 20 × 20, delik x 25 → 26 → 26.5). "Arayüz oranı": arayüz yüzünün iki yanındaki hücrelerin hacim oranı (büyük / küçük), iki
arayüz için ayrı ayrı. "Önce" = boyut kaydı olmayan başlangıç ikilisi (`PMYEREL_BOYUT=0` ile bayt bayt aynı ağ), "sonra" = kayıtla.
Kalite sütunu: sınır dışı hücre; orthogonal quality en küçük; non-orthogonality en büyük (°).

| Vaka | Adım | tek parça hücre | bölünmüş hücre önce → sonra | bölünmüş / tek parça | korunan hücre | arayüz oranı ortanca | %95 | en büyük | kalite | süre s (tek parça) |
|---|---|---|---|---|---|---|---|---|---|---|
| eksenel swirler | bölgeli ilk | 26 214 | 15 281 → 27 044 | 0.583 → 1.032 | 0 | 1.54 / 1.54 → 1.09 / 1.08 | 2.19 / 2.33 → 1.36 / 1.37 | 3.04 / 2.66 → 1.76 / 1.76 | 0; 0.201; 65.4 → 0; 0.203; 65.4 | 5.6 → 7.0 (4.8) |
| eksenel swirler | yerel | 26 240 | 15 322 → 27 070 | 0.584 → 1.032 | 6 262 → 17 796 | 1.53 / 1.53 → 1.08 / 1.12 | 2.26 / 2.13 → 1.35 / 1.40 | 2.80 / 2.83 → 2.97 / 1.97 | 0; 0.201; 65.2 → 0; 0.201; 65.4 | 3.0 → 3.4 (5.1) |
| eksenel swirler, `faceSizing uniform` | bölgeli ilk | 26 865 | 16 473 → 27 629 | 0.613 → 1.028 | 0 | 1.43 / 1.42 → 1.08 / 1.09 | 2.14 / 2.34 → 1.43 / 1.43 | 2.67 / 2.68 → 2.85 / 2.46 | 0; 0.201; 65.9 → 0; 0.200; 65.1 | 4.9 → 8.1 (5.2) |
| eksenel swirler, `faceSizing uniform` | yerel | 26 814 | 16 470 → 27 634 | 0.614 → 1.031 | 6 382 → 17 354 | 1.43 / 1.46 → 1.08 / 1.11 | 2.54 / 2.30 → 1.38 / 1.46 | 2.90 / 3.25 → 2.51 / 2.23 | 0; 0.202; 65.9 → 0; 0.200; 65.4 | 2.9 → 3.5 (4.8) |
| basamaklı sektör | bölgeli ilk | 7 165 | 8 022 → 7 353 | 1.120 → 1.026 | 0 | 1.22 / 1.15 → 1.09 / 1.11 | 1.84 / 1.92 → 1.34 / 1.36 | 2.43 / 1.93 → 1.84 / 1.98 | 0; 0.201; 65.9 → 0; 0.201; 65.3 | 3.7 → 3.5 (2.4) |
| basamaklı sektör | yerel | 7 176 | 7 925 → 7 367 | 1.104 → 1.027 | 5 789 → 5 368 | 1.12 / 1.21 → 1.07 / 1.16 | 1.95 / 1.88 → 1.36 / 1.44 | 3.15 / 2.36 → 1.87 / 2.00 | 0; 0.201; 65.7 → 0; 0.201; 65.7 | 2.0 → 1.4 (3.4) |
| basamaklı sektör, `minSize 0.25` `maxSize 1` | bölgeli ilk | 16 166 | 16 645 → 16 466 | 1.030 → 1.019 | 0 | 1.09 / 1.10 → 1.15 / 1.11 | 1.46 / 1.47 → 1.48 / 1.49 | 1.80 / 1.93 → 2.63 / 1.74 | 2; 0.200; 76.8 → 0; 0.200; 65.2 | 6.6 → 5.4 (4.2) |
| basamaklı sektör, `minSize 0.25` `maxSize 1` | yerel | 16 229 | 16 749 → 16 442 | 1.032 → 1.013 | 13 050 → 12 958 | 1.11 / 1.14 → 1.14 / 1.10 | 1.53 / 2.07 → 1.56 / 1.62 | 2.04 / 3.01 → 2.00 / 2.90 | 0; 0.174; 67.3 → 0; 0.200; 66.2 | 3.0 → 2.5 (3.5) |
| delikli kutu | bölgeli ilk | 11 371 | 12 028 → 12 028 | 1.058 → 1.058 | 0 | 1.08 / 1.09 (aynı ağ) | 1.43 / 1.46 | 1.99 / 2.30 | 0; 0.201; 64.8 | 3.9 → 3.5 (2.1) |
| delikli kutu | yerel | 11 869 | 12 589 → 12 589 | 1.061 → 1.061 | 6 686 | 1.11 / 1.09 (aynı ağ) | 1.39 / 1.57 | 2.34 / 2.14 | 0; 0.201; 65.8 | 1.9 → 2.1 (1.8) |

Notlar:
* Aynı kesim düzleminin **tek parça ağdaki** değeri (düzlemi kesen iç yüzlerde, eksenel swirler yerel adımı): ortanca 1.21 / 1.21,
  %95 2.71 / 2.65. Kayıtla bölünmüş ağın arayüzü bu değerlerin altındadır (arayüz düzlemsel bir yüz katmanıdır).
* Delikli kutuda tek eğri yüz (delik) tümüyle tasarım bölgesindedir ve düzlem yüzlerin kaynakları düzlemlere uzaktır: kayıt ağı
  değiştirmez (polyMesh dosyaları bayt bayt aynı).
* Eksenel swirlerde süre artışı hücre sayısı artışındandır (sabit bölgeler artık tek parça ağın yoğunluğunda); kaydın kendi
  maliyeti 0.12 s'dir. Süreler paylaşılan makinede ±%30 oynar.
* Her satırda 1 ve 4 iş parçacığı aynı birleşik polyMesh'i verdi (SHA-256; `interfaceSizing on` / `buffer` ile de). Korunan
  hücreler önceki ağla aynıdır (`eslesme`: merkez sapması ≤ 3.4e-16 × köşegen).

`interfaceSizing` (isteğe bağlı; eksenel swirler, arayüz oranı ortanca; %95):

| Ayar | bölgeli ilk | yerel | bölünmüş / tek parça |
|---|---|---|---|
| kayıt, `off` (varsayılan) | 1.09 / 1.08; 1.36 / 1.37 | 1.08 / 1.12; 1.35 / 1.40 | 1.032 |
| kayıt, `on` | 1.09 / 1.08; 1.36 / 1.37 | 1.09 / 1.12; 1.36 / 1.36 | 1.030–1.032 |
| kayıt, `buffer` | 1.08 / 1.09; 1.38 / 1.43 | 1.12 / 1.12; 1.40 / 1.45 | 1.029–1.033 |
| kayıt yok (`PMYEREL_BOYUT=0`), `off` | 1.54 / 1.54; 2.19 / 2.33 | 1.53 / 1.53; 2.26 / 2.13 | 0.583 |
| kayıt yok, `on` | `off` ile aynı ağ (arayüz bölgeden kaba: üst sınır etkisiz) | | 0.583 |
| kayıt yok, `buffer` | 1.20 / 1.20; 1.65 / 1.53 | 1.19 / 1.23; 1.73 / 1.53 | 0.546–0.550 |

Basamaklı sektörde `on` kayıtla birlikte %95 değerini biraz büyüttü (bölgeli ilk 1.34 / 1.36 → 1.47 / 1.48), `buffer` ise bir
koşuda tasarım bölgesini geçersiz yaptı (dar basamak, 3 katman; tam ağa dönüldü). Sonuç: süreklilik için doğru araç iki
tarafın aynı boyut **alanını** kullanmasıdır (kayıt); gerçekleşmiş kenar boylarından türetilen kaynaklar yalnız kayıt
kullanılamadığında yararlıdır.

## 4c. Bölünmemiş ağda ilk değişikliğin maliyeti: seçenek ölçümü (2026-12-23; uygulanmadı)

Önceki ağ tek parçaysa ilk yerel değişiklik bütün bölgeleri bir kez ağlar (`bolgeli_ilk`). Ölçüm (4 çekirdek, boyut kaydı açık;
süreler duvar saati, paylaşılan makinede gürültülü):

| Vaka | hücre | değişiklikten sonra tek parça ağ | bugünkü `bolgeli_ilk` (toplam; yalnız ağ) | A: sabit bölgeler eşzamanlı (yalnız ağ) | B: baştan bölgeli — ilk ağ / ilk değişiklik |
|---|---|---|---|---|---|
| delikli kutu 120 × 20 × 20, `maxSize 1` | 99 804 | 10.7 s | 16.7 s; 14.6 s | 5.7 + 3.1 = 8.7 s | 14.6 s (tek parça ilk ağ 8.3 s) / 4.8 s |
| eksenel swirler | 27 044 | 5.8 s | 8.1 s; 7.2 s | 0.8 + 2.3 = 3.1 s | 6.7 s (5.8 s) / 3.0 s |
| eksenel swirler, `minSize 0.2` `maxSize 0.75` | 67 635 | 9.8 s | 13.5 s; 12.0 s | 3.6 + 4.9 = 8.4 s | 14.2 s (9.0 s) / 5.3 s |

* **A — sabit (yazan) bölgeleri eşzamanlı ağlamak.** Yazan bölgeler birbirinden bağımsızdır (yalnız tasarım bölgesi onların
  kayıtlarını okur). İki sabit bölge 2'şer iş parçacığıyla aynı anda, sonra tasarım bölgesi 4 iş parçacığıyla koşuldu: ağ süresi
  14.6 → 8.7 s, 7.2 → 3.1 s, 12.0 → 8.4 s; kuruluş tek parça ağın süresine iner. Ağ iş parçacığı sayısından bağımsız olduğundan
  sonuç aynı ağdır (bu ölçümde ayrıca karşılaştırılmadı). Değişiklik `calistir.bolgeli_kos` içindedir (yazanlar için süreç havuzu,
  iptal ve günlük akışı); bellek tepe değeri iki bölgenin toplamı olur.
* **B — ilk ağı baştan bölgeli kurmak** (`sabit_duzlemler` / Workbench `yerel_bolge_eksen` + `yerel_bolge_konumlar`; bugün de
  var). Kuruluş maliyeti ilk ağa taşınır (ilk ağ tek parçaya göre +%15–77), ilk değişiklik doğrudan `yerel` olur (4.8 s, 3.0 s,
  5.3 s). Tasarım bölgesini kullanıcı önceden bilmelidir; A ile birleşirse ilk ağın ek maliyeti de kalkar.
* **C — tek parça ağı hücre düzeyinde kesip korumak** (kesim düzleminin dışındaki eski hücreler kalır, basamaklı hücre sınırı
  arayüz olur): ölçülmedi. `.pmif` sözleşmesi arayüzü bir CAD yüzü (düzlem) olarak dondurur; çokyüzlü basamaklı bir sınıra karşı
  ağlama polyMesher'da yoktur (yeni bir sınır türü ve BL sütunlarının kesilmesi gerekir).
* Küçük vakalarda `bolgeli_ilk`in tek parçadan pahalı olmasının bir nedeni de üç ayrı süreç ve 4 iş parçacığının küçük bölgelerde
  verimsiz olmasıdır (eksenel swirlerde üç bölgenin ağ süresi 1 iş parçacığıyla 2.7 s, 4 iş parçacığıyla 5.8 s ölçüldü).

## 4a. MiHAD Workbench: Ağ hücresi ayarı "Yerel yeniden ağlama"

Ağ hücresinin (MiHAD Mesher, `workbench/engines/mesh_polymesher.py`) ayarları:

| Ayar | Değer | Anlam |
|---|---|---|
| `yerel_yeniden_ag` | `kapali` (varsayılan) \| `otomatik` | `kapali`: akış eskisiyle aynıdır (tek parça ağ). `otomatik`: güncelleme `pmyerel.yerel_ag` ile yapılır; değişen bölge önceki geometriyle karşılaştırılarak bulunur |
| `yerel_bolge_eksen` | `x` \| `y` \| `z` (isteğe bağlı) | sabit tasarım bölgesinin kesim ekseni (`sabit_duzlemler.eksen`) |
| `yerel_bolge_konumlar` | `[konum]` ya da `[konum1, konum2]` (isteğe bağlı) | kesim düzlemlerinin konumları, **geometri biriminde** (cfg `scale` öncesi). İkisi de geçerliyse bölge sabitlenir; biri eksik / hatalıysa uyarıyla otomatik seçime dönülür |

Akış (ayar `otomatik`, çalıştırma konumu bu bilgisayar):

1. Motor cfg'yi her zamanki gibi kurar, ama yamaları **yüz numarasıyla** yazar (`patch ... faces`; pmyerel `label` yamayı
   bölgelere taşıyamaz) ve `output fluent`, `surfaceLoad`, `surfaceSave` satırlarını yazmaz. cfg: `<hücre>/mesh.cfg`.
2. `pmyerel.yerel_ag(exe, <hücre>/mesh.cfg, <hücre>/yerel_durum, sabit_duzlemler=..., gunluk=..., iptal=...)` çağrılır.
   Durum dizini `<hücre>/yerel_durum/` güncellemeler arasında kalır (önceki STEP, yüz imzaları, bölge ağları, `.pmif`).
   pmyerel'in ilerleme satırları (`[yerel ağ] ...`) ve her polyMesher koşusunun günlüğü hücre günlüğüne ve
   `<hücre>/polyMesher.log`'a akar; hücrenin iptali polyMesher sürecini durdurur.
3. Birleşik ağ sahneleme olmadan doğrudan `<hücre>/foamCase` içine yazılır; önceki ağ ancak yenisi hazır olunca
   `constant/polyMesh.onceki`'ye taşınır (başarısız koşu önceki çıktıyı bozmaz).
4. Hücre çıktıları normal ağdaki gibidir (`foam_case`, `patches`, `cells`, `metrics`, `verdict` ...). Ölçüler: `tam` kipte tek
   parça koşunun günlüğünden; `bolgeli_ilk` / `yerel` kipte non-orthogonality ve skewness birleşik ağın pmyerel denetiminden
   (`denetim.sayilar`), orthogonal quality / tet kalitesi bölge günlüklerinin en küçüğünden; `ayni` kipte önceki çıktıdan.
5. Ek çıktı `yerel_ag`: `kip`, `yerel`, `neden[]`, `uyarilar[]`, `hucre{toplam, korunan, yeni}`, `kesim` (ör. `x = 15, 36`),
   `kesim_duzlemleri`, `bolgeler[]`, `sureler`, `hucre_eslesme` (`<foamCase>/constant/polyMesh/hucreEslesme`), `onceki_ag`
   (`<foamCase>/constant/polyMesh.onceki`), `kayit` (`<foamCase>/yerel_yeniden_ag.json`), `durum_dizini`, `notlar[]`.
   Çözüm tarafı (alan aktarımı: `workbench/engines/alan_aktarim.py`) eşlemeyi ve önceki ağı bu yollardan ya da doğrudan
   `foam_case` altından bulur. Kip, korunan / yeni hücre sayıları, kesim düzlemleri ve nedenler hücre mesajında ve günlükteki
   "Yerel yeniden ağlama özeti" bloğunda da yazar; Özellikler panelinde "Yerel yeniden ağlama" bölümü son sonucu gösterir.

Normal (tek parça) ağa dönülen durumlar — her biri günlükte `UYARI: yerel yeniden ağ yapılamıyor ...` satırı, hücre
mesajında neden ve `yerel_ag.neden` ile bildirilir, akış ayar kapalıykenki ile aynıdır:

* **polyMesher'da `--faces-json` / `--split` kipleri yok** (motor ikilide bu iki işaret dizesini arar, exe'yi çalıştırmaz).
  Depodaki Windows `polyMesher.exe` bu kipler eklenmeden önce derlenmiştir: yeniden derlenene kadar ayar açık olsa da
  her güncelleme tam ağdır.
* Çalıştırma konumu **HPC** (yerel yeniden ağ yalnız bu bilgisayarda koşar).
* `pmyerel` paketi mesher dizininde yok (eski bileşen kopyası) ya da yüklenemedi (numpy yok).
* pmyerel beklenmeyen bir hata verdi.

pmyerel'in kendi kararıyla tam ağ (`yerel_ag.kip = tam`, neden `yerel_ag.neden` içinde): ilk güncelleme, ön koşul tutmadı
(bölüm 2.2–2.3), bölgeli koşu başarısız. Bu durumda da `hucreEslesme` yazılır (hepsi `-1`).

Notlar:
* Ayar açıkken **Fluent `.msh` yazılmaz** (`fluent` ayarı yok sayılır, çıktı `fluent_msh` boş, eski `mesh.msh` silinir);
  Fluent çıktısı gerekiyorsa ayarı `kapali` yapın. Yüzey ağı yeniden kullanımı (`surface.pmsurf`) da bu kipte kullanılmaz.
* Yüz numarası bilinmeyen yamalar (`--list` STEP yüz adı vermediyse) `label` ile kalır; pmyerel bunu nedeniyle reddeder (tam ağ).
* Hücrenin ağı arada başka yolla yenilenirse (ayar kapatılıp güncelleme, MiHAD Mesher arayüzünde üretilip benimsenen ağ)
  durum dizini bayatlar: motor bunu `yerel_durum/wb_baglam.json` kimliğiyle (points SHA-256 + dosya boyutları) fark eder,
  durumu sıfırlar ve o güncellemede tam ağ yapar. Ayar kapalıyken durum dizinine dokunulmaz (disk: ≈ birleşik ağ kadar);
  hücreyi **Sıfırla** hücre klasörüyle birlikte onu da siler.
* Her tasarım noktasının hücre klasörü (dolayısıyla durumu) ayrıdır.

## 5. Sınırlar (v1)

* Kesim düzlemleri koordinat eksenine dik ve birbirine paraleldir; θ = sabit ya da eğik kesim yok.
* **Arayüz × periyodik yama: `mesher mimesh` ile DESTEKLENİR** (sözleşme `docs/bolgeli_ag_sozlesmesi.md` bölüm 7; 2026-12-18).
  Kesim düzlemi periyodik çifti kesebilir (dönel sektörde dönme eksenine dik düzlem); bölge cfg'lerine `periodic` satırları
  taşınır, birleştirmede cyclic girdileri ve i. yüz eşleşmesi korunur ve denetlenir. Uçtan uca doğrulama
  (`tests/test_yerel_e2e.py::test_periyodik_sektor_yerel`): 30° periyodik sektör, göbek basamağı yarıçapı 12.8 → 13.5 mm ve
  1 mm eksenel kayma; 7925 hücrenin 5789'u korundu, 2136'sı yeniden ağlandı; ağ geçerli, non-orthogonality en çok 64.8°,
  cyclic eşleşme sapması 8.0e-14. `mesher gmsh` ile bu kesişim hâlâ hatadır → nedeniyle tam ağa dönülür.
* Yerelleştirme sınır eğrilerine dayanır: değişen yüz B-spline ise ya da eğri kenarları (yay, spline) bütünüyle değişiyorsa
  değişen kutu bütün yüzü kaplar → çoğunlukla tam ağ. Aynı doğru üzerinde yalnız uzayan / kısalan doğru kenarlar bunun
  dışındadır (yalnız fark aralığı sayılır; bölüm 2.1).
* Bölgeli ağ tek parça ağla aynı ağ değildir (kesim düzleminde düzlemsel bir yüz katmanı olur). Boyut kaydıyla (bölüm 2.7)
  ölçülen bölünmüş / tek parça hücre sayısı oranı 1.01–1.06'dır (bölüm 4b); kayıt kapalıyken eğri yüzleri kesilen vakalarda
  0.58'e kadar düşer.
* Tek katı; `output fluent`, `surfaceImprove on`, `layerMethod legacy`, `patch label/near`, `boiBody volume` bölgeli yolda yok.
* Birleşik Fluent `.msh` yazılmaz; `bolgeler.json` (OSCAR bölgeli ayrıştırma) üretilmez; `bolge_artefakt.json`'daki
  `fingerprint` alanı polyMesher tarafında hâlâ `null` (parmak izi `parmakizi.json` / `durum.json`'dadır).
* Disk: durum dizini bölge ağlarını ayrıca tutar (≈ birleşik ağ kadar), vaka dizini `polyMesh.onceki`'yi.
* Aynı durum dizininde eşzamanlı iki koşu korunmaz (kilit yok). Windows (MinGW) çalışma zamanı denenmedi.
* A sınıfı bit-aynılık aynı ikili / platform için geçerlidir; önbellek başka makineye taşınırsa program SHA'sı değişir ve
  bütün bölgeler yeniden ağlanır.
