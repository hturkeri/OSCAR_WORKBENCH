# MiHAD Corrected · WB-025

Workbench'i kapatın. bilesenler/oscar içindeki MiHAD_Corrected_Kur.bat dosyasını çalıştırın. Yönetici yetkisi istemez. Workbench köküne yazma izni gerekir. Kurucu dosya özetlerini kontrol eder, yeni bileşen klasörünü aynı diskte bilesenler/mihad_corrected konumuna taşır ve altı Workbench dosyasını günceller. Sonradan değiştirilmiş dosyaları ezmez. İlk sürümlerin yedeği bu bileşenin backup klasöründedir.

Araç Kutusu → Bileşen Sistemleri → MiHAD Corrected ile mevcut bir ağa bağlantı kurabilirsiniz. Tam zincir için Analiz Sistemleri → Akış Analizi (MiHAD Corrected) seçin. Mevcut MiHAD CFD ve OSCAR Private projelerinin kimlikleri korunur. Yeni şablon kullanan projeleri bu bileşeni barındıran Workbench ile açın.

MiHAD_Corrected_Ac.bat, kurulumdan önce yeni şablonun bulunduğu ayrı Workbench kopyasını çalıştırır. Normal kurulumdan sonra Workbench Python ortamı kullanılabilirse standart girişe yönelir. Ayrı başlatıcının Python 3.12 seçeneği bilesenler/oscar/output/DEN-001/src/output altındaki DEV-001/qtdeps ve deps paketlerini kullanır.

Geri alma için Workbench'i kapatıp MiHAD_Corrected_Geri_Al.bat dosyasını çalıştırın. Yeni şablonları kullanan projeler diskte korunur. Geri alma sonrasında bu projeleri ayrı başlatıcı ile açın.

## Sürüm

Windows OpenCFD v2106 DP Int32 MS-MPI. DEV-021 FGM, HPC-022 CHT1 ve HPC-024 oscarCellPoint. OpenFOAM programları, DLL'ler ve kaynaklar bileşen içinde ayrı kopyadır. DEV-021 GUI ayarları ayrı saklanır. Eski arayüze eklenmiş canlı MCP modülleri bu sürüme taşınmadı.

oscarCellPoint isteğe bağlıdır. Windows'ta ilgili vakanın controlDict üst düzey libs listesine "liboscarCellPoint.dll" ekleyin. Kesit fonksiyonunda interpolationScheme oscarCellPoint ve kesit yüzeyinde interpolate true seçin. Sprey bulutunun interpolationSchemes ayarını değiştirmeyin. Linux HPC paketleri hpc altında ayrı ZIP dosyalarıdır. HPC kümesine otomatik kurulum yapılmaz.

## Depodaki kopya

Bu klasör depoda yalnız Python kaynağını (GUI/foamstudio, GUI/tests), çalışma zamanı manifestini ve
`openfoam/bin/liboscarLive.dll` dosyasını ve FGM çözücülerinin C++ kaynağını (`fgm/openfoam`; öğreticiler ve ikililer
hariç) taşır. OpenFOAM v2106 ikilileri, `fgm` klasörünün geri kalanı, `hpc`, `packaging`, `Workbench` ve `backup`
klasörleri yalnız kurulu bilgisayardadır. `fgm/openfoam` değişikliği, çözücüler yeniden derlenip kurulmadan etkili olmaz. Kayıt değişiklikleri (şablonlar, `oscar_corrected_*` motorları)
depodaki `workbench/` içine doğrudan alınmıştır; `wb025_register.py` gerekmez.

## Canlı alan (Results > Live Field)

MiHAD CFD'deki canlı alan kanalı bu sürüme de eklendi: çözücü seçilen alanları seçilen kesit ya da yamalarda her
`interval` iterasyonda belleğe kopyalar, MiHAD Corrected grafiği oradan okur (dosya yazılmaz). Kitaplık
`openfoam/bin/liboscarLive.dll`; MiHAD CFD'deki dosyayla aynıdır (iki çalışma zamanının libOpenFOAM, libfiniteVolume,
libsampling, libsurfMesh, libmeshTools, libPstream DLL'leri birebir aynı). Kullanım: MiHAD Corrected penceresinde
Results > Live Field ile alan ve kesit seçilir. Workbench Çözüm hücresinin ayarları modeldeki değerleri ezer:
`live_enabled`, `live_interval`, `live_fields` ("U p T"), `live_plane` ("px py pz nx ny nz"), `live_patches`.
Yalnız yerel (seri / paralel) koşuda çalışır; HPC koşusunda kapalıdır.

## Önceki tasarım iterasyonundan başlatma

Corrected Çözüm hücresi MiHAD CFD ile aynı motoru kullandığı için alan aktarımı (`workbench/engines/alan_aktarim.py`)
burada da çalışır: Workbench araç çubuğundaki **Yerel Güncelleme** anahtarı ya da hücrede sağ tık ▸
**Başlangıç Alanı** (`init_source = auto | self | linked | none`) ve **Geometriyi Takip Et**
(`init_geometry_follow = auto | off`). Geometri değişip ağ yeniden üretildiğinde önceki sonuç yeni ağa aktarılır,
taşınan delik / duvar saptanırsa alan geometriyle birlikte taşınır.
