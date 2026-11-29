# FGM Studio

## FoamStudio Windows arayüzü

FoamStudio kaynakları `FoamStudio/` klasöründedir. Windows v2106 çalışma paketini depo kökündeki `runtime/windows/` klasörüne yerleştirin. Python bağımlılıklarını `FoamStudio/install.bat` ile kurduktan sonra `FoamStudio/FoamStudio.bat` ile açın. Farklı bir paket konumu için `FOAMSTUDIO_FOAM_ROOT` kullanılabilir.

Laminar flamelet manifoldları ve Favre beta–delta–delta PDF tabloları üretmek,
OpenFOAM case dosyaları hazırlamak ve FGM yanma çözücülerini geliştirmek için
Python/Qt ve OpenCFD OpenFOAM v2106 tabanlı çalışma projesi.

Bu depo **kaynak kod** içerir. Hazır kurulum EXE'si, Python sanal ortamı,
OpenFOAM binary/runtime, büyük üretim tabloları ve kişisel simülasyon sonuçları
depoya yüklenmez. GUI, Windows'ta OpenFOAM veya WSL olmadan tablo üretir;
Linux CFD çözücüleri için OpenCFD OpenFOAM v2106 gerekir.

## Ubuntu üzerinde tam derleme

Linux dosya sistemindeki depo kökünde çalıştırın:

```bash
source /usr/lib/openfoam/openfoam2106/etc/bashrc
bash openfoam/Allwmake
source openfoam/env.sh
reactingFGMFoam -help
```

Tam derleme beş çözücüyü, sprey ve ısıl eşleme kütüphanelerini, gelişmiş duvar modellerini ve üç test programını üretir. Yalnız gaz çözücüsü için `bash openfoam/Allwmake --gas` kullanılabilir. Eski v2412 doğrulama raporları ve Windows dağıtım paketleri kendi sürümlerine aittir.

## Windows'ta GUI'yi açma

Python 3.12 kurulu bir terminalde, bu klasörde:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.\baslat.bat
```

Proje oluşturun/açın; YAML mekanizması seçin veya CHEMKIN dosyalarından YAML
oluşturun. Ardından sınır şartları, laminar flame, PDF tablosu ve OpenFOAM
dosyaları adımlarıyla ilerleyin. Örnek SK54 mekanizması `examples/SK54` altındadır;
kaynak ve kullanım bilgilerini aynı klasörde okuyun.

## Linux / WSL OpenFOAM derlemesi

```bash
source /usr/lib/openfoam/openfoam2106/etc/bashrc
bash openfoam/Allwmake
source openfoam/env.sh
```

Hedef sürüm **OpenCFD v2106**'dir; OpenFOAM Foundation sürümleriyle doğrudan
uyumluluk iddia edilmez. Derlenen dosyalar proje içindeki `openfoam/platforms`
altına yazılır. Hibrit spray uyumluluk derlemesi için OpenFOAM kaynakları da
kurulu olmalıdır. [OpenFOAM ayrıntıları](openfoam/README.md).

| Alan | Dosya / klasör |
|---|---|
| GUI başlangıcı | `baslat.bat`, `generator_entry.py` |
| Laminar manifold | `fgm.py` |
| PDF tablosu | `pdf_table.py` |
| Case dışa aktarımı | `openfoam_case.py`, `case_initial_files.py`, `case_boundary.py` |
| Çözücüler | `openfoam/applications` |
| FGM, thermo, Lagrangian, EWT kütüphaneleri | `openfoam/src` |
| Tutorial / benchmark girdileri | `openfoam/tutorials` |
| Testler | `test_*.py`, `openfoam/tests` |
| Paketleme kodları | `packaging` |

## Çözücüler ve modeller

- `reactingFGMFoam`
- `simpleSprayFGMFOAM`
- `sprayFGMFoam`
- `chtMultiRegionSimpleSprayFGMFoam`
- `chtMultiRegionReactingFGMFoam`

Ortak kütüphaneler: FGMTable, FGMCombustion, FGMThermo, fgmLagrangian,
fgmThermalCoupling ve fgmEnhancedWallTreatment.

- [Steady gaz / transient spray](openfoam/HYBRID_SPRAY.md)
- [Realizable k–epsilon + EWT](openfoam/src/fgmEnhancedWallTreatment/REALIZABLE.md)
- [Realizable EWT test sonuçları ve sınırları](openfoam/tutorials/realizableEnhancedWallTreatment/VERIFICATION.md)
- [Boundary dosyası ve GUI](BOUNDARY_GUI.md)

## Doğrulama durumu

Numerik kontroller ve kısa entegrasyon testleri, tam deneysel doğrulama veya
Fluent ile eşdeğerlik anlamına gelmez. Realizable EWT'nin çok kaba/ince ağları
arasında yaklaşık %30 duvar ısısı farkı vardır; ağ bağımsızlığı gösterilmemiştir.
Bazı eski tutorial/test betikleri geliştirme bilgisayarındaki çıktı yollarını
veya Windows çalıştırıcısını kullanır; önce ilgili README'yi okuyun ve gerekli
tabloları üretin. Yeni realizable EWT testlerinin küçük sentetik tabloları dahildir.

## GitHub'a yeni başlayanlar

[İlk kullanım rehberi](docs/GITHUB_BASLANGIC.md): depo, commit, push, branch ve
güncellemelerin nasıl kaydedileceği.

Önceki sürümlere ait ayrıntılı geliştirme notları:
[Geliştirme geçmişi](docs/DEVELOPMENT_HISTORY.md). Buradaki eski kurulum yolları
ve sürüm açıklamaları güncel depo içeriğiyle aynı olmayabilir.

## Lisans ve üçüncü taraf kaynaklar

OpenFOAM'dan türetilen kodların GPL bildirimleri ve `openfoam/COPYING` korunmuştur.
Kimyasal mekanizmaların ve deney verilerinin kendi kaynak/kullanım bildirimleri
geçerlidir. Depoya bütünü için yeni bir dağıtım lisansı atanmadı. Özel depoyu
herkese açmadan veya yeniden dağıtmadan önce bileşenlerin lisansları değerlendirilmelidir.
