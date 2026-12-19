# Yerel yeniden ağ (tasarım bölgesi) — `pmyerel`

Durum: **v1, 2026-12-18** (periyodik yamayla kesişen arayüz ve Workbench Ağ hücresi ayarı dahil). Tasarım yinelemesinde (CAD'de bir parametre değişir, STEP yeniden yazılır) önceki ağın değişmeyen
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
<durum>/bolgeler/b<i>/        bolge.step, bolge.cfg, gunluk.txt, parmakizi.json, vaka/ (bölge polyMesh + bolge_artefakt.json)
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

## 3. Kullanım

Python (Workbench motoru bu çağrıyı yapar; hücre ayarı için bölüm 4a):
```python
from pmyerel.calistir import calistir          # paket düzeyinde: pmyerel.yerel_ag
r = calistir(exe, cfg, durum, step=None, cikis=None, sabit_duzlemler=None, eksenler=None, k=2.0, yerel_k=1.0, ek_pay=0.0,
             en_cok_oran=0.6, tolerans=1e-6, zorla_tam=False, onceki_sakla=True, denetim="arayuz", bicim=None, cekirdek=None,
             zaman_asimi=None, gunluk=None, iptal=None)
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
* Bölgeli ağ tek parça ağla aynı ağ değildir (kesim düzleminde düzlemsel bir yüz katmanı olur; hücre sayısı ±%2 oynadı).
* Tek katı; `output fluent`, `surfaceImprove on`, `layerMethod legacy`, `patch label/near`, `boiBody volume` bölgeli yolda yok.
* Birleşik Fluent `.msh` yazılmaz; `bolgeler.json` (OSCAR bölgeli ayrıştırma) üretilmez; `bolge_artefakt.json`'daki
  `fingerprint` alanı polyMesher tarafında hâlâ `null` (parmak izi `parmakizi.json` / `durum.json`'dadır).
* Disk: durum dizini bölge ağlarını ayrıca tutar (≈ birleşik ağ kadar), vaka dizini `polyMesh.onceki`'yi.
* Aynı durum dizininde eşzamanlı iki koşu korunmaz (kilit yok). Windows (MinGW) çalışma zamanı denenmedi.
* A sınıfı bit-aynılık aynı ikili / platform için geçerlidir; önbellek başka makineye taşınırsa program SHA'sı değişir ve
  bütün bölgeler yeniden ağlanır.
