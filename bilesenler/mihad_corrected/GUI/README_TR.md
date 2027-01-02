# OSCAR CFD — OpenFOAM v2106 için Fluent tarzı arayüz

FoamStudio, bu klasördeki **OpenFOAM v2106 Windows x64 (MinGW) derlemesinin** `.exe`/`.dll`
dosyalarını kullanan, iş akışı ve görünümü ANSYS Fluent'e benzeyen bir masaüstü arayüzüdür.
Fluent kullanan bir mühendis; ribbon, Outline View ağacı, task page'ler, grafik penceresi ve
konsoldan oluşan tanıdık düzende, OpenFOAM sözlüklerini elle yazmadan analiz kurup koşturabilir.

**OpenFOAM v2106 FGM** paketiyle (FGM kütüphaneleri ve solverları)
Fluent'teki gibi **kısmi ön karışımlı yanma — Flamelet Generated Manifold (FGM)**: Species
diyaloğundan Cantera ile flamelet ve Favre-PDF tablosu üretme, FGM solverlarını seçme
(reactingFGMFoam, simpleSprayFGMFOAM, sprayFGMFoam) ve **Discrete Phase (sprey) enjeksiyonları**,
spark ignition. Ayrıntılar: [Bölüm 4: FGM yanma ve sprey](#4-fgm-yanma-ve-sprey-partially-premixed-combustion).

![Ana pencere](docs/ana-pencere-2d.png)

| | |
|---|---|
| ![3B kontur](docs/kontur-3d.png) | ![Residual](docs/residuals.png) |
| ![Velocity inlet](docs/velocity-inlet.png) | ![Wall thermal](docs/wall-thermal.png) |

---

## 1. Windows kurulumu

Kaynak ağaçta yalnız bu projenin `openfoam` dizini kullanılır. Kurulu uygulamada karşılığı `runtime/windows` dizinidir. OpenFOAM v2106 dışında bir sürüm seçmeyin. Sürüm bilgisi okunamazsa uygulama bu dizini kabul etmez.

Python 3.12 x64, kilitli paketler ve Inno Setup 6 gereklidir. Proje kökünde önce `powershell -NoProfile -ExecutionPolicy Bypass -File packaging/build_oscar_installer.ps1 -CheckOnly` ile dosyaları denetleyin. `build/oscar-runtime-diff.json` içindeki farkları inceleyin. Güncel derleme adımları [ana kılavuzda](../README.md) yer alır.

## 2. Başlatıcı

Çalışma ayarları v2106, çift hassasiyet ve 32 bit hücre indeksleridir. MS-MPI için aynı dağıtımın `bin/msmpi.dll` ve `mpi/bin/mpiexec.exe` dosyaları gerekir. Seri ve MPI testleri ayrı yapılır.

## 3. İş akışı — Fluent'teki adımlar ve karşılıkları

| Fluent adımı | FoamStudio | Arka planda OpenFOAM |
|---|---|---|
| File > Read > Mesh (.msh) | File > Import > Mesh > Fluent Mesh | `fluent3DMeshToFoam` (2D ise `fluentMeshToFoam -2D`). **Fluent zone tipleri (velocity-inlet, pressure-outlet, wall, symmetry) .msh içinden okunup otomatik atanır.** |
| Diğer ağlar | Gmsh, I-DEAS UNV, ANSYS, CFX-4, STAR-CD, Plot3D, Netgen, VTK, blockMeshDict, OpenFOAM polyMesh | `gmshToFoam`, `ideasUnvToFoam`, ... |
| — | Domain > Box Mesh | `blockMesh` (hızlı kanal/kavite çalışmaları) |
| Domain > Check / Quality | Check / Quality | `checkMesh -allGeometry -allTopology` + Fluent tarzı özet (ortogonal kalite ≈ cos(non-ortho)) |
| Domain > Scale / Transform | Scale... / Transform... | `transformPoints -scale / -translate / -rotate-angle` |
| General: Pressure-/Density-Based, Steady/Transient, Gravity | General task page | Çözücü seçimi (aşağıdaki tablo) |
| Models > Energy, Viscous | Models | `turbulenceProperties`, thermo seçimi |
| Materials (Fluent Database) | Materials | `transportProperties` veya `thermophysicalProperties` |
| Cell Zone Conditions > Source Terms | Cell Zone (enerji kaynağı W/m³) | `fvOptions` `scalarSemiImplicitSource` |
| Boundary Conditions | Boundary Conditions (Fluent diyalogları) | `0/` alanları + `polyMesh/boundary` patch tipleri |
| Operating Conditions | Operating Conditions | Mutlak basınç = işletme + gauge; `constant/g` |
| Solution Methods | Methods | `fvSchemes` |
| Solution Controls | Controls (+ Advanced) | `fvSolution` relaxationFactors, lineer çözücüler |
| Report Definitions | Report Definitions | `surfaceFieldValue`, `volFieldValue`, `forces` function object'leri |
| Monitors > Residuals | Residual | `residualControl`; canlı residual grafiği |
| Initialization (Standard / Hybrid / Patch) | Initialization | `0/` uniform alanlar / `potentialFoam -writep` / `setFields` |
| Calculation Activities > Autosave | Calculation Activities; Run Calculation > Result Files | `writeInterval`, `writeFormat` (varsayılan `binary`), `purgeWrite`; varsayılan yalnız son 2 sonuç, `keep all` hepsini saklar (`core/retention.py`) |
| Run Calculation > Calculate / Interrupt | Calculate / Interrupt | Çözücü süreci; interrupt = `abort` function object (veriyi yazıp durur) |
| Results: Contours, Vectors, Pathlines, XY Plot | Results | VTK ile doğrudan OpenFOAM sonuçları |
| Reports: Fluxes, Forces, Surface/Volume Integrals | Reports | Konsola Fluent formatında tablo |

### Çözücü seçimi

| Fluent ayarı | OpenFOAM uygulaması |
|---|---|
| Pressure-Based, Steady, Energy kapalı | `simpleFoam` (kinematik p = p_gauge/ρ) |
| Pressure-Based, Transient, Energy kapalı | `pimpleFoam` |
| Energy açık | `rhoSimpleFoam` / `rhoPimpleFoam` (heRhoThermo, mutlak p) |
| Energy + Gravity | `buoyantSimpleFoam` / `buoyantPimpleFoam` (p_rgh) |
| Density-Based | `rhoCentralFoam` (hePsiThermo, ideal gaz) |
| Radiation > WSGG (P1) | çözücü değişmez; `radiationProperties` (`wsggP1`), `G` ve `libfgmRadiation` yazılır (`core/radiation.py`, ayrıntı `docs/KULLANIM.md` 5i) |
| Soot > Moss-Brookes | çözücü değişmez; `controlDict` içine `fgmSoot` fonksiyon nesnesi ve `libfgmSoot` yazılır (`core/soot.py`, ayrıntı `docs/KULLANIM.md` 5j) |
| Sprey duvar filmi (DPM: wall-film) | `sprayCloudProperties` içine `surfaceFilmModel fgmWallFilm` yazılır (`core/wallfilm.py`, ayrıntı `docs/KULLANIM.md` 5l) |
| Emissions (NOx, CO) | çözücü değişmez; `controlDict` içine `fgmEmissions` ve `libfgmEmissions` yazılır (`core/emissions.py`, ayrıntı `docs/KULLANIM.md` 5k) |
| Multiphase > Volume of Fluid | `interFoam` (zamana bağlı, sıvı + gaz, p_rgh; `core/vof.py`, ayrıntı `docs/KULLANIM.md` 5h) |

Yoğunluk: constant → `rhoConst`, ideal-gas → `perfectGas`, incompressible-ideal-gas →
`incompressiblePerfectGas`, boussinesq → `Boussinesq`. Viskozite: constant (`const`, Pr = cp·μ/k)
veya sutherland. Çözücü ailesi değişince, Fluent'in yaptığı gibi önerilen under-relaxation
değerleri otomatik ayarlanır ve konsolda yazılır.

### Sınır şartları

| Fluent tipi | OpenFOAM |
|---|---|
| velocity-inlet (magnitude normal / components) | `surfaceNormalFixedValue` / `fixedValue` |
| mass-flow-inlet | `flowRateInletVelocity massFlowRate` |
| pressure-inlet (gauge total) | `totalPressure` (+ `prghTotalPressure` buoyant), U `pressureInletOutletVelocity` |
| pressure-outlet (gauge, backflow) | p `fixedValue`, U/T/k/ε/ω `inletOutlet` |
| wall: stationary / moving / zero shear | `noSlip` / `fixedValue` / `slip` |
| wall thermal: heat flux / temperature / convection (+ wall thickness) | `externalWallHeatFluxTemperature` (flux / coefficient, `thicknessLayers/kappaLayers`) / `fixedValue`; q = 0 → adyabatik |
| symmetry | `symmetry` (patch tipi de değiştirilir) |
| Türbülans: Intensity + Viscosity Ratio / Length Scale / Hydraulic Diameter / K-Epsilon | k = 1.5(UI)², ε = Cμk²/(ν·oran); `turbulentIntensityKineticEnergyInlet`, `turbulentMixingLength...Inlet` (ℓ = 0.07·Dh) |
| Near-wall: Standard WF / All-y+ / Low-Re | `nutkWallFunction` / `nutUSpaldingWallFunction` / `nutLowReWallFunction`; `kqRWallFunction`, `epsilonWallFunction`, `omegaWallFunction`, `compressible::alphatWallFunction` |

Hesap sürerken BC değiştirip tekrar **Calculate** derseniz (Fluent'teki gibi) değişiklik son zaman
adımındaki alanların `boundaryField` bloğuna uygulanır, çözüm korunur. Methods/Controls
değişiklikleri çalışan çözücüye anında yazılır (`runTimeModifiable`).

### Şemalar

Gradient: Least Squares → `leastSquares`, Green-Gauss Cell → `Gauss linear`, Node → `Gauss pointLinear`.
Konveksiyon: First Order Upwind → `upwind`, Second Order Upwind → `linearUpwind grad(X)`,
QUICK → `QUICK`, Bounded Central → `limitedLinear 1` (steady'de `bounded` önekiyle).
SIMPLE / SIMPLEC (`consistent yes`), transient'te PISO (`nOuterCorrectors 1`) veya
SIMPLE/PIMPLE (Max Iterations/Time Step = `nOuterCorrectors`). Euler / backward.

## 4. FGM yanma ve sprey (Partially Premixed Combustion)

Gerekenler: OpenFOAM klasörü olarak **OpenFOAM v2106 FGM Windows x64 MPI** paketi (FGM solverları
ve `libFGM*.dll`) ve tablo üretimi için **cantera, numpy, scipy** kurulu bir Python.

* **Tablo üreteci (fgm-studio):** FoamStudio, fgm-studio'nun `fgm.py` (laminer flamelet manifoldu)
  ve `pdf_table.py` (Favre β(Z)·δ(c)·δ(η) PDF integrasyonu) kodlarını ayrı bir süreç olarak
  çalıştırır; çıktı canlı olarak konsola akar. Kodun bir kopyası `foamstudio/fgmengine` içindedir.
  `Downloads`, `Desktop`, `Documents` ya da FoamStudio'nun yanındaki bir **fgm-studio-main**
  klasörü bulunursa otomatik olarak o kullanılır (kendi geliştirdiğiniz güncel kod).
  File > Preferences > *FGM Table Generator* ile klasör ve Python elle seçilebilir, **Test**
  düğmesi Cantera/SciPy sürümlerini gösterir.
* **Python otomatik bulma sırası:** Preferences'taki yorumlayıcı → FoamStudio'nun kendi Python'u
  (kaynak koddan çalışırken `install.bat` artık cantera ve scipy'yi de kurar) → fgm-studio'nun
  `.venv\Scripts\python.exe`'si → `py -3.12` / `py -3` → PATH'teki python.

| | |
|---|---|
| ![Species - FGM](docs/fgm-species.png) | ![PDF tablosu](docs/fgm-pdf-tablo.png) |
| ![CO2 konturu](docs/fgm-co2-kontur.png) | ![Enjeksiyon](docs/fgm-enjeksiyon.png) |

### İş akışı — Fluent karşılıkları

| Fluent | FoamStudio | Arka planda |
|---|---|---|
| Models > Species > **Partially Premixed Combustion**, PDF Options: **FGM** | Physics > Species... (veya Combustion (FGM) > FGM...) | `models.species = fgm`; Energy otomatik açılır |
| Chemistry sekmesi: mekanizma, yakıt/oksitleyici bileşimi ve sıcaklıkları | Chemistry sekmesi (Load Species, Edit Stream Compositions...) | Cantera YAML (gri30.yaml yerleşik) |
| Flamelet sekmesi: Calculate FGM | Flamelet sekmesi: Z/c/η nokta sayıları, sıcaklık artışı, strain rate, CPU... **Calculate FGM** | `fgm.py --config` → `<vaka>\fgm\manifold` |
| Table sekmesi: Calculate PDF Table | Table sekmesi: ortalama Z ve normalize varyans noktaları... **Calculate PDF Table** | `pdf_table.py` → `<vaka>\fgm\pdf` |
| Display FGM / PDF Table | Display FGM... / Display PDF Table... | `manifold.npz` / `table.npz` eğrileri (değişken, eksen, sabit eksen kaydırıcıları) |
| File > Read > PDF | Import PDF Table... (PDF ya da manifold klasörü) | Hazır tabloyu kullanır |
| Premix sekmesi: progress variable tanımı | Premix: C = Σ wᵢYᵢ (Define...), Sct, varyans yıkım sabiti, basınç toleransı | `fgmProperties` (Sct, varianceDissipation) |
| Boundary Conditions > **Species** sekmesi | Giriş/çıkışlarda Mean Mixture Fraction, Mixture Fraction Variance, Progress Variable (normalize c) | Tablodan fiziksel **C** ve sıcaklıktan mutlak **ha** hesaplanır |
| Initialization: fmean, fvar, progress | Initialization sayfasında aynı alanlar | `0/Zmean, Zvar, C, ha, T` |
| Patch: progress variable = 1 (ateşleme) | Patch... > Progress Variable | `setFields` (c → C dönüşümü) |
| Models > Discrete Phase, Injections | Physics > Discrete Phase... (Create/Set Injection Properties) | `constant/sprayCloudProperties` (coneInjection) |
| Spark Ignition | Combustion (FGM) > Spark Ignition... | `constant/fgmIgnitionProperties` |
| Viscous > Enhanced Wall Treatment | Viscous > Near-Wall: Enhanced Wall Treatment (FGM EWT) | `fgmEWTKEpsilon` / `fgmEWTRealizableKEpsilon` + EWT duvar fonksiyonları |

Tablo hesaplandıktan (veya içe aktarıldıktan) sonra **otomatik** olarak
`constant/fgmTable`, `table.npz`, `tableMetadata.json` ve spreyde `fgmCarrierThermo` yazılır
(fgm-studio'nun `prepare_table.py` / `prepare_spray_thermo.py`). PDF tablosu değişirse ya da
sprey sıvısı değişirse bu adım Initialize/Calculate'ten önce kendiliğinden yinelenir.
Tablo, **Operating Pressure**'da üretilir; farklı basınçlı bir tablo içe aktarılırsa işletme
basıncını tabloya eşitlemek önerilir (FGM thermo tek basınçlı tablo kullanır, ±%5 tolerans).

### FGM solver seçimi

General sayfasında (FGM açıkken) ve Species diyaloğunda **OpenFOAM FGM Solver** listesi vardır:

| Seçim | Uygulama | Zaman | Sprey |
|---|---|---|---|
| Auto | Steady → `simpleSprayFGMFOAM`; Transient + DPM → `sprayFGMFoam`; Transient → `reactingFGMFoam` | | |
| reactingFGMFoam | geçici, PIMPLE | Transient | yok |
| simpleSprayFGMFOAM | kararlı SIMPLE (DPM kapalıysa gaz yanması; spark ignition burada) | Steady | var |
| rhoSimpleSprayFGMFOAM | `simpleSprayFGMFOAM` ile aynı döngü ve denklemler; yoğunluk rhoThermo içinde tutulur (`correctRho`). `SIMPLE` içine `pMin` / `pMax` yazılırsa basıncı sınırlar | Steady | var |
| sprayFGMFoam | geçici PIMPLE + sprey | Transient | var |
| chtMultiRegionSimpleSprayFGMFoam | gaz + metal (CHT); spark ignition gaz bölgesinde | Steady | var |
| chtMultiRegionReactingFGMFoam | gaz + metal (CHT); spark ignition gaz bölgesinde | Transient | yok |

Solver seçilince Time (steady/transient) ona göre ayarlanır ve önerilen under-relaxation
değerleri yazılır (steady FGM: p 0.3, U 0.5, ha 0.5, ρ 0.7, Zmean/Zvar/C 0.5).
Konsoldaki residual tablosu Fluent adlarını kullanır: `fmean`, `fvar`, `premixc`, `energy`.

### Discrete Phase (sprey)

* **Interaction with Continuous Phase** (iki yönlü kütle, momentum, enerji, Z, C, varyans kaynakları),
  **Unsteady Particle Tracking**: steady çözücüde hibrit mod (`allowSteadyCarrierTransient`),
  her SIMPLE iterasyonu sprey zamanını *Particle Time Step Size* kadar ilerletir.
* Fiziksel modeller: küresel sürükleme, Ranz-Marshall ısı transferi, buharlaşma
  (`liquidEvaporation` / `liquidEvaporationBoil`), parçalanma (Reitz-Diwakar, KHRT, TAB,
  Pilch-Erdman, çapraz akımdaki sıvı jeti için Madabhushi: `docs/KULLANIM.md` 5m), duvar: escape / reflect (rebound) / trap (stick).
* Enjeksiyon (Set Injection Properties): cone (dolu / içi boş koni), konum, eksen, hız, iç/dış yarı
  açı, sıcaklık, toplam debi, başlangıç/bitiş zamanı, uniform ya da Rosin-Rammler çap dağılımı,
  parsel sayısı. Malzeme OpenFOAM `liquidProperties` adıdır (C7H16, C12H26, CH3OH, C2H5OH, ...).
* **Uyum kuralı:** enjekte edilen sıvının buharı tablonun yakıt/oksitleyici doğrusu üzerinde
  olmalı (örn. metanol spreyi için CH3OH–hava tablosu). Check Case, `fgmCarrierThermo`'daki uyumlu
  buharları listeler. Bir parselin kütlesi tek damlacıktan küçükse OpenFOAM enjekte etmez —
  Check Case bunun için uyarı verir.

### Sınır şartı eşlemesi (FGM)

| Fluent | Zmean / Zvar / C | ha | T |
|---|---|---|---|
| Inlet | fixedValue (c → fiziksel C) | fixedValue (T'den tablo) | fixedValue |
| Pressure outlet | inletOutlet (backflow değerleri) | inletOutlet | calculated |
| Wall, q = 0 | zeroGradient | zeroGradient | calculated |
| Wall, temperature | zeroGradient | fixedValue (FGMThermo yerel bileşimle yeniler) | fixedValue |

Sıfırdan farklı ısı akısı ve convection duvarları FGM thermo ile desteklenmez (Check Case hata verir).

---

## 5. Sonuçlar ve raporlar

* **Graphics**: Mesh (zone tipine göre Fluent renkleri, seçili zone vurgusu), Contours (filled /
  line, node values, global range, banded, 8 renk haritası), Vectors, Pathlines (inlet'ten akım
  çizgileri). 2B vakalarda `interior` yüzeyi 2B alanın kendisidir. Ortografik kamera, Y-yukarı
  izometrik, sağ tık = **probe** (değer okuma), resim kaydetme.
* **FGM büyüklükleri:** Pdf (Mean Mixture Fraction, Mixture Fraction Variance, normalize varyans,
  mutlak entalpi, heat loss/gain η), Premixed Combustion (Progress Variable, fiziksel C,
  ω_C kaynağı), **Species** (tablodaki tüm türlerin kütle kesirleri, `fgm_Y_*`), DPM Mass Source.
* **Türetilmiş büyüklükler (Fluent adlarıyla)**: Static/Total/Dynamic/Absolute Pressure (Pa,
  gauge), Velocity Magnitude/bileşenler, Static Temperature, k, ε, ω, Turbulent Viscosity,
  Turbulent Viscosity Ratio, Wall Yplus, Total Surface Heat Flux (W/m², pozitif = akışkana).
* **Surfaces**: Plane (nokta+normal), Line (XY plot için), Point.
* **XY Plot**: konuma veya eğri uzunluğuna karşı; CSV olarak yazılabilir.
* **Reports**: Mass flow (Fluent işaret kuralı: domain'e giren pozitif), Total Heat Transfer Rate
  (duvar ısı akısı integrali + giriş/çıkış entalpi akısı, T_ref = 298.15 K), basınç kuvvetleri,
  yüzey/hacim integralleri — konsolda Fluent tablosu biçiminde.
* **Report Plots**: Report Definition'lar hesap sırasında canlı çizilir ve konsoldaki iterasyon
  tablosuna sütun olarak eklenir.
* **Export**: ParaView (`.foam` dosyasıyla açar), `foamToVTK`, `foamMeshToFluent`.

## 6. Konsol

Hesap sırasında konsol Fluent'teki gibi `iter continuity x-velocity ... time/iter` tablosu
gösterir. "Solver output" düğmesi ham OpenFOAM çıktısına geçer (her koşu ayrıca `log.<solver>`
dosyasına yazılır). Komutlar: `it 200`, `init`, `stop`, `check`, `info`, `write`, `case`, `apps`,
`help` veya doğrudan bir OpenFOAM yardımcı programı (`checkMesh -allGeometry`,
`foamToVTK -latestTime` ...).

## 7. Geçmiş sürümlerin doğrulama kayıtları

Bu bölüm arşiv niteliğindedir. v2106 çalışma kanıtları için [proje doğrulama kaydına](../VALIDATION.md) bakın.

Testler bu paketteki **gerçek Windows ikilileriyle**, Linux üzerinde **Wine 9.0** kullanılarak
yapıldı (paketin kendi doğrulaması gibi). **Yerel Windows 11 üzerinde çalıştırılmadı.**

* GUI'nin ürettiği vakalar hatasız koştu: simpleFoam (SA, k-ε standard/RNG/realizable, k-ω
  standard/SST), pimpleFoam (laminer PISO/PIMPLE, LES WALE ve kEqn), rhoSimpleFoam (ısı akısı,
  konveksiyon + ince duvar, hacimsel kaynak, SIMPLEC + QUICK + incompressible-ideal-gas),
  rhoPimpleFoam (Sutherland, kütle debisi girişi), buoyantSimpleFoam (kapalı kavite),
  buoyantPimpleFoam (Boussinesq), rhoCentralFoam; pressure-inlet + simetri + hareketli duvar.
* Arayüz akışları (Xvfb'de): yeni vaka → box mesh / Fluent .msh içe aktarma (zone tipleri
  doğru alındı) → kurulum → standard ve hybrid (potentialFoam) init → calculate → interrupt
  (0,1 s'de durup yazdı) → devam → patch (setFields) → kontur/vektör → raporlar → vakayı
  kapatıp yeniden açma ve BC değişikliğiyle devam.
* Kontroller: 2B kanalda giriş debisi 0.0012245 kg/s (= ρ·U·A, elle hesapla aynı), ısıtılan
  duvarda 2000 W/m² × 0.005 m² = 9.96 W.
* **FGM (1.2.0):** `OpenFOAM-v2412-FGM-Windows-x64-MPI` paketinin gerçek Windows ikilileriyle (Wine):
  - Arayüzden tablo üretimi (CH4–hava, gri30, 5 Z × 21 c × 5 η flamelet + 14 × 5 PDF): ~50 s;
    `constant/fgmTable` otomatik hazırlandı; Display FGM / PDF Table çalıştı.
  - FoamStudio'nun yazdığı vakalar hatasız koştu: reactingFGMFoam (laminer; realizable k-ε +
    Enhanced Wall Treatment + sabit sıcaklıklı duvar), simpleSprayFGMFOAM (k-ε gaz, DPM kapalı;
    CH3OH spreyi, steady takip, 20 parsel/iterasyon; hibrit takip + Reitz-Diwakar + Rosin-Rammler +
    spark ignition: çekirdekte T ≈ 1900 K), sprayFGMFoam (KHRT, rebound duvar, parseller enjekte edildi).
  - Python tarafındaki tablo okuyucusu (numpy) fgm-studio'nun SciPy referansıyla 1e-9 içinde aynı
    sonucu verdi (ha(T) ters sorgusu dahil).
  - Arayüz senaryosu (Xvfb): Species diyaloğu → Calculate FGM & PDF → sınır şartları/başlatma →
    reactingFGMFoam → T, CO2, Mean Mixture Fraction konturları → CH3OH tablosunu içe aktarma →
    DPM + enjeksiyon → simpleSprayFGMFOAM.
  - Çok bölgeli CHT FGM solverları bu sürümde FoamStudio'dan koşturulmadı.
  - `FoamStudio-Setup-1.2.0.exe` derlendi (paketlenen Python'da cantera 3.2, scipy 1.18, numpy 2.5)
    ancak Wine'da sınanamadı (Wine 9'da numpy 2.5'in kullandığı bir `ucrtbase` işlevi yok); kurulum
    Windows'ta henüz denenmedi.
  - `FoamStudio-Setup-1.2.0-OpenFOAM-FGM.exe` aynı yükle + FGM paketiyle derlendi; içerik listesi
    kaynak paketle karşılaştırıldı (413 bin dosyası, boyutlar birebir). Windows'ta kurulumu henüz denenmedi.
* Bunlar arayüzün doğru dosya ürettiğini gösterir; hiçbir fiziksel modelin doğruluk
  sertifikası değildir. Kısa koşular yakınsamış çözüm değildir.

## 8. Bilinen sınırlar (bu sürüm)

* Radiation yalnız FGM ile, `simpleSprayFGMFOAM`, `rhoSimpleSprayFGMFOAM` ve `sprayFGMFoam` çözücülerindedir (CO2 + H2O).
* MRF, porous zone, dinamik ağ arayüzde yok (ağaçta "Off" ve gri görünür). Yanma yalnız FGM ile;
  species transport / non-premixed / premixed modelleri yok.
* FGM: tek basınçlı tablo (±%5), sıfırdan farklı ısı akısı/convection duvarı yok, sprey tek bileşenli
  sıvı ve yalnız cone enjeksiyonu; spark ignition `simpleSprayFGMFOAM`, `rhoSimpleSprayFGMFOAM` ve iki CHT FGM çözücüsünde
  (`sprayFGMFoam` ve `reactingFGMFoam`'da yok). Steady FGM'de sıcak
  başlangıç alanı ile soğuk giriş ilk iterasyonlarda basınç toleransını aşabilir: soğuk başlatıp
  Patch > Progress Variable ile ateşleyin ya da transient (reactingFGMFoam) başlayın.
* FoamStudio içinden paralel çözüm yok (MS-MPI'li pakette Run-FGM.bat kullanılabilir). Ağ üretimi
  için yalnızca Box Mesh var; snappyHexMesh arayüzü yok.
* Residual'lar OpenFOAM'un normalize edilmiş **ilk residual**'larıdır, Fluent'in "scaled
  residual" tanımıyla birebir aynı değildir.
* Çok yüzeyli ortalama raporlar yüzey başına ayrı eğri çizer (toplam tipindekiler toplanır).
* Kuvvet diyaloğu basınç kuvvetini hesaplar; viskoz kuvvet için Force Report Definition kullanın.
* Çok büyük ağlarda grafik için sonuçların tamamı belleğe okunur (VTK OpenFOAM reader).

## 9. Geliştiriciler için yapı

```
foamstudio/
  app.py                 giriş noktası (launcher -> ana pencere)
  config.py              ayarlar (QSettings), OpenFOAM otomatik bulma
  core/                  Qt'siz çekirdek (test edilebilir)
    foamenv.py           kurulum algılama, openfoam-env.bat eşdeğeri ortam, Wine desteği
    model.py             vaka modeli (Fluent kavramları, JSON: foamstudio.json)
    casewriter.py        model -> OpenFOAM sözlükleri (çözücü seçimi, BC, şemalar, FO'lar)
    dictio.py            sözlük yazma/okuma (atomik yazım)
    polymesh.py          boundary dosyası okuma/yazma, ağ bilgisi
    fluentmsh.py         Fluent .msh zone tiplerini okuma
    logparse.py          çözücü logu -> iterasyon/residual/rapor olayları, Fluent tablosu
    runner.py            QProcess ile OpenFOAM uygulamalarını çalıştırma
    postfields.py        Fluent adlı türetilmiş büyüklükler (FGM ve tür alanları dahil)
    integrals.py         yüzey/hacim integralleri
    fgmtable.py          FGM tablosu (numpy): T -> ha, c -> C dönüşümleri, özet bilgi
    fgmlink.py           tablo üreteci bağlantısı: Python/fgm-studio bulma, fgm.py/pdf_table.py komutları
  fgmengine/             fgm-studio kodunun kopyası (fgm.py, pdf_table.py, openfoam/tools/prepare_*.py)
    foamstudio_fgm.py    yardımcı: check / species / prepare (constant/fgmTable, fgmCarrierThermo)
  ui/                    PySide6 arayüz (ribbon, outline, task pages, dialogs, graphics, plots)
    fgm_actions.py       FGM/DPM ana pencere eylemleri (hesaplama kuyruğu, hazırlık, görüntüleme)
    dialogs/fgm_dialogs.py  Species (FGM), Discrete Phase, Injection, Spark Ignition, tablo görüntüleyici
tests/
  core_run.py            çekirdek + gerçek ikililerle test matrisi (python tests/core_run.py matrix)
  fgm_core_run.py        FGM solver matrisi (reacting, EWT, steady gaz, sprey, ignition, transient sprey)
  gui_*.py               Xvfb'de arayüz senaryoları (gui_fgm.py: FGM uçtan uca)
```

Yeni bir sınır şartı/model eklemek için: `core/model.py`'ye alan ekleyin,
`core/casewriter.py`'de `_bc_<alan>` / ilgili sözlük üreticisini genişletin,
`ui/dialogs/setup_dialogs.py`'de diyaloğa giriş ekleyin, `tests/core_run.py` matrisine bir vaka
ekleyip gerçek ikililerle koşun. Linux'ta Windows ikilileriyle test için:
`FOAMSTUDIO_WINE=1 FOAM_ROOT=<paket> python tests/core_run.py matrix` (Wine 9 gerekir).

OpenFOAM® OpenCFD Ltd.'nin tescilli markasıdır; bu program OpenCFD Ltd. veya ANSYS, Inc.
tarafından onaylanmamıştır. "Fluent" yalnızca tanıdık iş akışını tarif etmek için kullanılmıştır.
