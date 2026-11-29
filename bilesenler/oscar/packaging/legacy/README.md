# Windows kurulum paketi

Dağıtılacak dosya: `release/FGMStudio-1.1.0-Setup-x64.exe`.
Windows 10/11 x64 hedeflenir. Kurulum çevrimdışıdır ve yönetici yetkisi istemez.
Python, Cantera (standart mekanizmalar dahil), NumPy, SciPy, Matplotlib,
Tcl/Tk ve gereken yerel çalışma zamanı dosyaları uygulama içinde bulunur.
OpenFOAM Linux çözücüleri bu Windows GUI paketinin kapsamına dahil değildir.
OpenFOAM case hazırlama sekmesi ve gereken Python dışa aktarım kodları/şablonları
pakete dahildir. Solver `.so` dosyaları Linux/WSL üzerinde ayrı derlenir.

Kurulum: `%LOCALAPPDATA%\Programs\FGM Studio`.
Çalışma ve çıktı klasörü: `%LOCALAPPDATA%\FGM Studio`.
Masaüstü ve Başlat menüsündeki **FGM Studio** simgeleri GUI'yi açar.
Kaldırma işlemi üretilen sonuçları silmez.
Örnek JSON ayarları kurulumdaki `_internal\examples` klasöründedir.
Kullanıcı kendi mekanizmasını kullanacaksa ayarlarda YAML dosyasının tam yolunu vermelidir.

## Yeniden derleme

1. Windows x64 Python ortamında `packaging/build-requirements.txt` paketlerini kurun.
2. Resmi Inno Setup 6 derleyicisini `packaging/inno` klasörüne kurun.
3. Proje kökünden `powershell -ExecutionPolicy Bypass -File packaging/build.ps1` çalıştırın.

Derleme önce bağımsız uygulamayı oluşturur, ardından paket içindeki Python ile
Tk, Cantera mekanizma/DLL, iki işlemli counterflow uç durumları, PDF integrasyonu
ve PNG çizim testlerini çalıştırır. Başarılı olursa kurulum EXE'sini üretir.
`FGMWorker.exe --self-test` ile kurulumdan sonra aynı kontrol tekrarlanabilir.
GUI konsol açmaz; hesaplamalar ayrı yardımcı EXE'de yürür ve logları GUI'de gösterilir.
Başlangıç hataları çalışma klasöründeki `application.log` dosyasına yazılır.

Kurulum `PrivilegesRequired=lowest` kullanır:
https://jrsoftware.org/ishelp/topic_setup_privilegesrequired.htm
Paketlenmiş paralel hesaplarda PyInstaller `freeze_support()` kullanılır:
https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html
