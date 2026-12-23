# PolyMesher Kalite 15

Bu sürüm, mevcut MiHAD dizin yapısında çalışan yerel OpenFOAM sürümüdür. Orijinal PolyMesher kaynakları ve review7 korunur. Üst dizindeki run.bat başlatıcısı review15 sürümünü seçer. Eski başlatıcı run_Orijinal.bat adıyla durur.

## Başlatma ve geri dönüş

- PolyMesher için üst dizinden run.bat veya bu klasörden PolyMesher_Kalite.cmd çalıştırılır. Proje dosyası ve STEP yolu argüman olarak verilebilir.
- Workbench için bu klasörde Workbench_Kalite.cmd kullanılır. Ayrı çalışan hücre işçisi de bu sürümün run_workbench.py dosyasını kullanır.
- Ana Workbench dizinindeki run_windows.bat ve polyMesher_ac.bat güncellenmedi. Mevcut harici kısayollar ve doğrudan çağrılan EXE dosyaları eski akışı kullanabilir.
- Yerel başlatıcının varsayılanını geri almak için bu dizinde Python 3 ile `python switch.py off` çalıştırılır. Tekrar etkinleştirmek için `python switch.py on` kullanılır. Araç kullanıcı tarafından değiştirilmiş bir başlatıcıyı ezmez.
- Başka bir kurulumda arşiv, polyMesher.exe ile aynı klasörün altında review15 dizini olacak biçimde açılır. İki CMD dosyası doğrudan çalışır. Mevcut çalışma ortamında yönlendirme zaten açık.
- Paket, proje içindeki pmgui, Gmsh, OCCT, MiHAD bileşenleri ve mihad_corrected/openfoam altındaki Windows v2106 kurulumunu kullanır. Tek başına bir kurulum paketi değildir. Başlatıcılar Python ortamını denetler. Test bilgisayarında gömülü Python 3.11 ve Workbench ortamının PySide6 modülleri kullanıldı. PyQt5, VTK, NumPy ve MSVC OpenMP çalışma zamanı gerekir.

## Kabul ve düzeltme

Yerel hacim üretiminden sonra standart checkMesh ve checkMesh -allGeometry -allTopology çalışır. Başarı için iki kontrol de Mesh OK vermeli ve proje eşikleri sağlanmalıdır. En fazla 70° diklik sapması ve 4 skewness, en az 0,05 yüz interpolasyon ağırlığı, en az 0,001 determinant ve pozitif hücre hacmi gerekir. concaveCells ve lowQualityTetFaces kümeleri boş olmalıdır.

65° ve 3, otomatik düzeltmenin daha sıkı hedefleridir. Kabul eşiğini geçen bir ağ bu hedefleri kaçırırsa ek düzeltme denenir. Başarısız bir aday önceki geçerli ağın yerini alamaz. İçeri aktarılan hazır ağlarda doğrulama yapılır ve dosyalar otomatik değiştirilmez. Tek bölgeli, ikili, 32 bit indis ve 64 bit koordinatlı, wall ve patch tipli, zone içermeyen yerel çıktılar otomatik onarıma uygundur. Periyodik, eşlenik arayüzlü, uzak HPC ve Fluent çıktılarına yaygınlaştırma doğrulanmadı.

Kenar ve hücre bağlantıları sıkıştırılmış dizilerle işlenir. Bağımsız kontroller altı OpenMP iş parçacığına kadar paraleldir. Birbirini etkileyen nokta güncellemeleri sıralıdır. Açı ve skewness için doğrudan yerel optimizasyonda 256 sorunlu yüz, artık hücre optimizasyonunda 256 hücre sınırı kullanılır. Her iki durumda da son kararı gerçek checkMesh verir.

Sınır tabakası sütunlarının duvardaki başlangıcı sabittir. İlk basamağın uzunluk değişimi en fazla %5, diğerlerinde en fazla %12 olabilir. Adımların başlangıç doğrultusundaki izdüşümü de denetlenir. Bunlar ham ağ ile onarılan ağ arasındaki sınırlardır. CAD üzerinde istenen ilk yüksekliğe veya y+ hedefine erişim anlamına gelmez. En fazla 768 bozulmuş sütun başlangıç aralığına yaklaştırılır. 6 ile 100 katman arasında sütun eşleştirmesi C++ ile yapılır. Eşleştirme eksikse aday reddedilir.

Kalan çekirdek hücrelerde kapalı bir kenar halkası boyunca ikiye bölme denenir. Sınırdaki yüzler ve düğüm koordinatları korunur. Çocuk hücrelerin hacimleri, komşuluğu, yüz piramitleri ve tetra ayrıştırması denetlenir. Çok derin ve yaygın bozulmada bütün katman alt dizilerini denemek aşırı pahalıdır. Sekizden çok katman ve ilk düzeltme sonunda 256'dan fazla artık içbükey hücre varsa pahalı topoloji taraması atlanır. Bu durum repair.json içinde deepSearchSkipped alanında gösterilir. Aday iki checkMesh kontrolüne girer ve başarısızsa yayımlanmaz.

## Yeniden üretme

- Kaynak koddan dört düzeltme DLL'sini MSVC 2022 ile üretmek için build.cmd kullanılır. Önceki yüzey ve hacim motoru aynen korunur. Yeniden derleme gerekirse build_engine.ps1 MinGW, Gmsh ve OCCT ortamını kullanır.
- Her iki başlatıcının --self-test seçeneği bağımlılıkları ve yolları denetler. Gerçek ana pencereler `python -B test_windows.py mesh` ve `python -B test_windows.py wb` ile ayrı süreçlerde oluşturulabilir.
- `python -B -X utf8 regression.py yeni_sonuclar` kutu, boru ve swirler için altı STEP vakasını üretir. Var olmayan bir sonuç klasörü adı seçilir. Sonuçlar önceki referanslarla karşılaştırılır. tetThreads 1 tekrarlanabilirlik içindir.
- `python -B -X utf8 test_core.py`, `python -B -X utf8 test_release.py` ve `python -B -X utf8 test_worker.py` yerel bölmeyi, güvenli geri dönüşü ve ayrık Workbench işini sınar. test_gate.py, test_gui_gate.py ve test_workbench.py için aynı komutta test adından önce run_test.py yazılır.
- `python -B scale.py 1M 5M 10M` bağlı düzenli kontrol ağlarını üretir. Sonuç klasörleri boş bir kopyada çalıştırılır. `python -B bench.py poly1 .22` kutuyu STEP'ten üretir. `python -B pipe_scale.py pipe5 .18 100` ve `python -B pipe_scale.py pipe10 .1285 100` yüksek katman sayılı boru yük testleridir. Bu son iki ayar CFD önerisi değildir.
- `python -B benchcheck.py poly1/boxCase poly1/raw` ve `python -B benchrepair.py poly1/boxCase polyfixed` örnek ölçüm komutlarıdır. Karşılaştırma için `python -B compare.py yeni_kiyas` komutu komşu review7 dizinindeki test girdilerini kullanır. Çalıştırmalar geçici dizin ve yeterli boş bellek gerektirir. Yük testlerinde zaman ve bellek sınırına ulaşılırsa ölçüm süreci durdurulur.
- Swirler arşivleri yalnızca ağı, kalite denetim dosyalarını ve ParaView girişini içerir. Akış çözümü için fiziksel sınır koşulları eklenmemiştir. Değişen hücre ve yüz sıralarına önceden hesaplanan çözüm alanları doğrudan taşınmamalıdır.


Ek boru testini çalıştırmak için `python -B -X utf8 regression.py yeni_boru boru12` kullanılır. `python -B -X utf8 test_deep.py 1.2` ilk, başarısız ayarı sınar. Aynı betikte 0.7 değeri doğrulanan boyuttur. Büyük boruda yalnızca geometri tanısı için `python -B geometry_only.py pipe10/boruCase pipe10/diag` kullanılabilir. Bu betik ağ kabulü yapmaz.
