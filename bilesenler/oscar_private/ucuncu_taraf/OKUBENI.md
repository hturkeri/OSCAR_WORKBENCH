# Üçüncü taraf kütüphaneler — HDF5 ve zlib (tek istisna)

OSCAR Private'ın sıfır bağımlılık kuralının **tek istisnası** HDF5'tir (kullanıcı kararı, 2026-12-11: Fluent benzeri
HDF5 tabanlı vaka/veri dosyaları). zlib yalnız HDF5'in içinden (deflate sıkıştırma) kullanılır. İkisi de **statik**
bağlanır: çalıştırılabilir dosya kurulumda ayrı DLL / .so istemez.

| kütüphane | sürüm | kaynak | SHA-256 | lisans |
|---|---|---|---|---|
| HDF5 | 1.14.6 | github.com/HDFGroup/hdf5 releases `hdf5_1.14.6/hdf5-1.14.6.tar.gz` | `e4defbac30f50d64e1556374aa49e574417c9e72c6b1de7a4ff88c4b1bea6e9b` | BSD tarzı (HDF Group) — `lisanslar/HDF5_COPYING.txt`, `lisanslar/HDF5_COPYING_LBNL.txt` |
| zlib | 1.3.1 | github.com/madler/zlib releases `v1.3.1/zlib-1.3.1.tar.gz` | `9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23` | zlib lisansı — `lisanslar/zlib_LICENSE.txt` |

İkisi de GPL değildir; kapalı kaynak dağıtıma izin verir. Dağıtımda (kurulum paketi) **lisans metinleri ve telif
bildirimleri** ikiliyle birlikte verilmelidir: `lisanslar/` klasörü kuruluma kopyalanır.

## Derleme

```
bash ucuncu_taraf/hdf5_derle.sh                 # Linux:   $HOME/op_build/hdf5-linux  (~30 s, 4 çekirdek)
bash ucuncu_taraf/hdf5_derle.sh --hedef mingw   # Windows: $HOME/op_build/hdf5-mingw  (MinGW-w64 çapraz)
bash ucuncu_taraf/hdf5_derle.sh --hedef mpi     # küme:    $HOME/op_build/hdf5-mpi    (paralel HDF5, mpicc)
```

Betik resmi paketleri indirir, SHA-256'yı doğrular ve yalnız C kütüphanesini (araçsız, testsiz, Fortran/C++/Java
bağlayıcısız, iş parçacığı güvenliği kapalı) statik derler. Sonra `derle.sh` / `derle_windows.sh` / `derle_mpi.sh`
kütüphaneyi kendiliğinden bulur (`OSCAR_HDF5=auto`; `on` bulunamazsa derlemeyi düşürür, `off` HDF5'siz derler).
HDF5'siz ikili çalışır; yalnız `output.hdf5`, `restart` ve `mesh.type = "ocas"` açık bir hata verir.

## Kodda sınır

`<hdf5.h>` yalnız `src/io/output/hdf5/H5File.cpp` içinde ve `OSCAR_WITH_HDF5` koşulu altında içerilir; çözücünün geri
kalanı HDF5'ten habersizdir. `tests/lisans_denetimi.py` (4. denetim) ve `tests/denetim.sh` bu kuralı zorlar.
