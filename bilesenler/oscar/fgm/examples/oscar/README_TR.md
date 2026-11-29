# OSCAR CFD — OpenFOAM v2106 tutorial vakaları

Bu klasördeki dört vaka ağları, başlangıç alanları, sınır koşulları ve
`foamstudio.json` proje ayarları ile hazırlanmıştır. Ana vakalar başlangıç
halindedir; kısa test sonuçları repo içindeki `output/tutorial-checks/` altındadır.

| Klasör | Geometri / fizik | Solver | Normal koşu |
|---|---|---|---|
| `01_pipeFlow` | 500 mm uzunluk, 20 mm çap; hava, 10 m/s; SST k-omega | simpleFoam | 500 iterasyon |
| `02_teePipe` | 20 mm çaplı T boru; ana kol x=-150…300 mm, yan kol y=0…150 mm; hava, 10 m/s | simpleFoam | 500 iterasyon |
| `03_sandiaD` | 5 derece eksenel simetri dilimi; metan/hava jet + pilot + coflow; k-epsilon FGM | reactingFGMFoam | 0.01 s |
| `04_canCombustor` | 80 mm çaplı gövde, merkez yakıt girişi, halka hava girişi ve konik çıkış; k-epsilon FGM | reactingFGMFoam | 0.01 s |

## OSCAR CFD ile açma

1. **File > Open Case** ile tablodaki vaka klasörünü seçin.
2. Ağ, malzeme, sınır koşulları ve solver ayarları `foamstudio.json` üzerinden yüklenir.
3. Ağ zaten hazırdır. **Run Calculation** üzerinden koşuyu başlatın.
4. Sonuçlarda borular için hız, basınç ve yPlus; yanma örneklerinde sıcaklık,
   Zmean, C ve cNorm alanlarını inceleyin. `Centre plane` orta düzlemi tanımlıdır.

Yanma vakalarının `0/U` dosyalarında 0–0.002 s arasında hız rampası vardır.
Mevcut başlangıç alanlarıyla doğrudan çalıştırın. GUI'de **Initialize** veya giriş
sınır koşulunu yeniden uygulamak bu rampayı sabit giriş değeriyle değiştirebilir.
Rampayı yeniden kurmak için aşağıdaki üreticiyi ilgili `--case` seçeneğiyle çalıştırın.

Windows komut satırından, vaka klasöründe:

```powershell
powershell -ExecutionPolicy Bypass -File .\Allrun.ps1
```

Linux'ta OpenFOAM **v2106** ve özel FGM solverları ortamda yüklüyken `sh Allrun`
kullanın. Hazır `constant/polyMesh` ve kimya tablolarını da kopyalayın.

## Yanma modellerinin kapsamı

- İki yanma vakası aynı saf CH4 / kuru hava referanslı GRI-Mech 3.0 FGM tablosunu
  kullanır. Referans basınç 100615.725 Pa'dır. Tablo her vakanın `constant/`
  klasöründe bulunur; çalışırken başka vaka klasörüne bağımlılık yoktur.
- Başlangıç zaman adımı 1e-6 s, uyarlanabilir adım, maxCo=0.3,
  maxDeltaT=1e-5 s, PIMPLE dış tekrar sayısı 2'dir.
- Tablo eğitim amaçlı kabadır: 7 Z, 21 c, 5 entalpi seviyesi;
  PDF tablosuna jet ve pilot Z noktaları eklenmiştir.
- Sandia girişleri [TNF/Sandia deney belgesinin](https://tnfworkshop.org/wp-content/uploads/2019/02/SandiaPilotDoc21.pdf)
  nominal değerlerine dayanır. Ölçülmüş hız/türbülans profilleri yerine düz
  profiller ve yüzde 5 türbülans kullanılır; nem ihmal edilir. Deneysel mixture
  fraction ile buradaki saf metan bazlı Z aynı koordinat değildir.
- Can odası sadeleştirilmiş gaz yakıtlı, adyabatik örnektir. Kanatlı swirler,
  seyreltme delikleri, sprey, radyasyon ve katı duvar/CHT bulunmaz. Başlangıçta
  odada 1800 K yanmış karışım tanımlıdır; yakıt/hava girişleri 300 K'dir.
- Ağ ve kısa başlangıç testleri, gelişmiş/istatistiksel kararlı alev veya deneysel
  doğrulama anlamına gelmez. Ağ/tablo bağımsızlığı ve daha uzun koşu ayrıca gerekir.

## Yeniden üretme

Repo kökünde, FoamStudio Python ortamıyla (Cantera, NumPy, SciPy ve Gmsh gerekir):

```powershell
$py = '..\FoamStudio\.venv\Scripts\python.exe'
& $py -m pip install gmsh
& $py openfoam\tools\prepare_sandia.py --generate-config openfoam\tutorials\SandiaD\config.smoke.json --manifold output\tutorial-methane-manifold --pdf output\tutorial-methane-pdf --case examples\oscar\03_sandiaD --mean-count 11 --nx 60 --overwrite
& $py openfoam\tools\build_oscar_tutorials.py --smoke
```

İlk komutlar tabloyu ve Sandia temel ağ sözlüğünü, son komut dört vakayı üretir.
Üretici Sandia ağını 180 eksenel bölmeye iyileştirir. `--case pipe`, `tee`,
`sandia` veya `can` ile tek vaka üretilebilir; can için Sandia tablosu hazır olmalıdır.
Üretim başlangıç dosyalarını yeniden yazar; kendi çözümünüzü ayrı vaka kopyasında tutun.
Gmsh ağları doğrudan OpenFOAM polyMesh biçiminde dışa aktarılır; Windows
`gmshToFoam` dönüştürücüsüne bağımlılık yoktur.

Hazır ağlar, Gmsh geometrileri ve büyük tablo dosyaları yerelde mevcuttur ve
Git dışında tutulur. `validation.json` gerçekleştirilen kontrolleri ve log yollarını içerir.
