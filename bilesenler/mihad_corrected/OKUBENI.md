# MiHAD Corrected · WB-025

Workbench'i kapatın. bilesenler/oscar içindeki MiHAD_Corrected_Kur.bat dosyasını çalıştırın. Yönetici yetkisi istemez. Workbench köküne yazma izni gerekir. Kurucu dosya özetlerini kontrol eder, yeni bileşen klasörünü aynı diskte bilesenler/mihad_corrected konumuna taşır ve altı Workbench dosyasını günceller. Sonradan değiştirilmiş dosyaları ezmez. İlk sürümlerin yedeği bu bileşenin backup klasöründedir.

Araç Kutusu → Bileşen Sistemleri → MiHAD Corrected ile mevcut bir ağa bağlantı kurabilirsiniz. Tam zincir için Analiz Sistemleri → Akış Analizi (MiHAD Corrected) seçin. Mevcut MiHAD CFD ve OSCAR Private projelerinin kimlikleri korunur. Yeni şablon kullanan projeleri bu bileşeni barındıran Workbench ile açın.

MiHAD_Corrected_Ac.bat, kurulumdan önce yeni şablonun bulunduğu ayrı Workbench kopyasını çalıştırır. Normal kurulumdan sonra Workbench Python ortamı kullanılabilirse standart girişe yönelir. Ayrı başlatıcının Python 3.12 seçeneği bilesenler/oscar/output/DEN-001/src/output altındaki DEV-001/qtdeps ve deps paketlerini kullanır.

Geri alma için Workbench'i kapatıp MiHAD_Corrected_Geri_Al.bat dosyasını çalıştırın. Yeni şablonları kullanan projeler diskte korunur. Geri alma sonrasında bu projeleri ayrı başlatıcı ile açın.

## Sürüm

Windows OpenCFD v2106 DP Int32 MS-MPI. DEV-021 FGM, HPC-022 CHT1 ve HPC-024 oscarCellPoint. OpenFOAM programları, DLL'ler ve kaynaklar bileşen içinde ayrı kopyadır. DEV-021 GUI ayarları ayrı saklanır. Eski arayüze eklenmiş canlı MCP modülleri bu sürüme taşınmadı.

oscarCellPoint isteğe bağlıdır. Windows'ta ilgili vakanın controlDict üst düzey libs listesine "liboscarCellPoint.dll" ekleyin. Kesit fonksiyonunda interpolationScheme oscarCellPoint ve kesit yüzeyinde interpolate true seçin. Sprey bulutunun interpolationSchemes ayarını değiştirmeyin. Linux HPC paketleri hpc altında ayrı ZIP dosyalarıdır. HPC kümesine otomatik kurulum yapılmaz.
