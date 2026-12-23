# PolyMesher 20 · geçiş yüzleri için güncelleme

Bu paket, 7.371.375 hücreli özgün 19 ağını kullanır. Kayıtlı topoloji ve nokta değişikliklerini yeni bir klasöre uygular. 19'un üzerine yazmaz. Ana ağ üreticisi ve Workbench kurulumu değişmez.

## Hazırlık

1. Önceki iki ağ arşivini (PolyMesher_19_Ag_1.zip ve PolyMesher_19_Ag_2.zip) aynı klasöre açın. Zaten 19/diagnostic/constant/polyMesh dizinindeki beş dosya elinizdeyse bu adımı atlayın.
2. PolyMesher_20.zip dosyasını ayrı bir konuma açın. Komutları bu OKU.md dosyasının bulunduğu klasörden çalıştırın. 64 bit Python 3.11 ve NumPy yeterlidir. Test edilen NumPy sürümü 1.26.4. Yeni ve boş bir hedef yolu seçin. Çıktı için 2 GB boş disk ve işlem için en az 6 GB kullanılabilir RAM ayırmanız önerilir.
3. İlk komut altı birim testini yürütür. İkinci komut dosya üretmeden bellekte doğrular. Üçüncü komut yeni ağı yazar. Yalnızca yeni ağı üretmek için üçüncü komut yeterlidir.

~~~text
python src/tests.py
python src/replay20.py C:\aglar\19
python src/replay20.py C:\aglar\19 C:\aglar\20
~~~

Betik giriş ve sonuç için beş ağ dosyasının bileşik SHA-256 değerlerini karşılaştırır. Girdi farklıysa veya çıktı yolu zaten varsa durur. Akış ayarları otomatik oluşturulur. Başka bir geometriye bu yamayı uygulamayın.

## OpenFOAM v2106

Etkin bir OpenFOAM ortamında sonuç üzerinde aşağıdaki komutlar çalışır. Linux'ta aynı dizinler için sisteminize uygun yolları kullanın.

~~~text
checkMesh -case C:\aglar\20\diagnostic -allGeometry
simpleFoam -case C:\aglar\20\diagnostic
~~~

Ayrıntılı kalite denetiminde açık kalan sorunlar raporda kayıtlı. Deneme koşusu beş iterasyonluk seri laminer SIMPLE akışıdır. Yazma aralığı 100 olduğundan beşinci adıma ait alanlar yazılmaz. Girdi debisi 10⁻⁵ m³/s ve kinematik viskozite 1,5×10⁻⁵ m²/s olarak seçildi. Çıkış kinematik basıncı sıfır, duvarlar kaymasız. Ayarlar sadece karşılaştırmalı deneme içindir.

## Dosya haritası

- 20/repair.npz yeniden üretim için gerekli sıkıştırılmış yüz halkalarını ve nokta koordinatlarını içerir.
- 20/targets.csv dosyasında her satır özgün bir hücreyi gösterir. Kimlikler sıfırdan başlar. Son dört ikili ölçütte 1 sorunun sürdüğünü, 0 eşiğin geçildiğini belirtir. mask20, tet ayrıştırması için 1, açı ≥65° için 2, determinant <0,001 için 4 ve içbükeylik için 8 değerlerinin toplamıdır. 15 dört sorunun da sürdüğünü gösterir. relVolumeChange oran olarak verilmiştir.
- 20/interfaces.csv yüz değişikliklerini 19 numaralarıyla kaydeder. start19 dahildir, stopExclusive19 hariçtir. owner ile neighbour hücre kimlikleri korunur.
- 20/after.json tam ağın yerel denetimidir. 20/openfoam.json ve work/geometry.log OpenFOAM sonuçlarıdır. 20/guard.json içindeki quality bölümü 27.096 hücrenin eski ve yeni durumlarını karşılaştırır. byMerge yalnızca ara adaylar arasındaki farkı gösterir.
- src/replay20.py ve bağımlılıkları taşınabilir uygulama yoludur. C++ derlemesi gerektirmez. Geliştirme için eklenen arama ve denetim kaynakları özgün proje klasör yapısını ve geçmiş aşamalardaki verileri kullanır. Bunları derlemek için Windows'ta MinGW 13 ve src/build.ps1 kullanıldı. Önceki aşamalardaki yerel denetim DLL'leri ile OpenFOAM dağıtımı pakete dahil değildir.
