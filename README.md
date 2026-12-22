# MiHAD — Milli Hesaplamalı Akışkanlar Dinamiği Yazılımı

ANSYS Workbench benzeri, proje şeması tabanlı mühendislik iş akışı uygulaması (Python 3.11+, PySide6).
Kurum içi bileşenleri tek şemada bağlar:

| Bileşen | Klasör | Rol |
|---|---|---|
| persistCAD | `bilesenler/persistcad` | Parametrik katı modelleyici (C++17, Qt 6, OpenCASCADE) — Geometri hücresi |
| MiHAD Mesher | `bilesenler/polymesher` | Polihedral / sınır katmanlı hacim ağı (C++, Gmsh) + PyQt5 arayüzü — Ağ hücresi |
| MiHAD (Corrected) | `bilesenler/mihad_corrected` | **Etkin tek CFD çözücüsü**: OpenCFD v2106, FGM, CHT, arayüz — Kurulum/Çözüm/Sonuçlar |
| MiHAD CFD (OSCAR) | `bilesenler/oscar` | Emekli: yalnız eski projeler; ortak dosyalar (FGM belgeleri, öğreticiler) |
| OSCAR Private | `bilesenler/oscar_private` | Emekli: yalnız eski projeler |
| Swirler Designer | `bilesenler/swirler` | Radial–radial swirler tasarım aracı (Python, OCP) — Tasarım Araçları |
| MitCad | `bilesenler/mitcad` | MIT lisanslı parametrik CAD (Rust model, C++ OCCT, Qt 6) — ikinci Geometri motoru: **Geometri (MitCad)** |

Workbench çekirdeği `workbench/` altında: proje modeli, hücre durumları, parametreler, tasarım noktaları,
Tasarım Keşfi (DOE / optimizasyon + canlı izleme), İsterler sistemi, journal/batch.

**Bu depo tüm kaynak kodun tek yeridir.** Workbench bileşenleri yalnız `bilesenler/` altından kullanır;
dış geliştirme klasörlerinden (Downloads\designLoop …) kendiliğinden eşitleme varsayılan olarak kapalıdır
(açmak için `MTAGWB_SYNC_EXTERNAL=1` ya da Seçenekler ▸ Ek seçenekler `{"sync_external": true}`).

## Hızlı başlangıç (Windows)

```bat
install_windows.bat     :: .venv kurar (PySide6, numpy, scipy, PyQt5, vtk, cadquery-ocp, openpyxl ...)
run_windows.bat         :: Workbench'i açar
run_windows_demo.bat    :: sahte motorlarla (bileşen ikilileri olmadan) deneme
```

Derlenmiş Windows ikilileri depoda hazırdır: persistCAD (+ Qt6/OpenCASCADE/OpenCV/Tesseract çalışma zamanı
DLL'leri ve Qt eklentileri, `bilesenler/persistcad/bin`), MiHAD Mesher + Gmsh, OpenFOAM v2106 çalışma zamanı + MS-MPI.
MSYS2 gerekmez. Yönetici yetkisiz tek dosya kurulum: GitHub Releases ([kurulum/OKUBENI.md](kurulum/OKUBENI.md)). Kaynaktan yeniden derleme:
[docs/DERLEME.md](docs/DERLEME.md).

## Testler

```bash
QT_QPA_PLATFORM=offscreen MTAGWB_NO_SYNC=1 python -m pytest -q
```

## Belgeler

- [docs/KULLANIM.md](docs/KULLANIM.md) — kullanım kılavuzu
- [docs/SPEC.md](docs/SPEC.md), [docs/SPEC_NOTES.md](docs/SPEC_NOTES.md) — mimari ve tasarım notları
- [docs/BAGLANTI_YONTEMLERI.md](docs/BAGLANTI_YONTEMLERI.md) — hücre/sistem bağlama yöntemleri
- [docs/DX_IZLEME.md](docs/DX_IZLEME.md) — optimizasyon canlı izleme
- [docs/SWIRLER_ENTEGRASYON.md](docs/SWIRLER_ENTEGRASYON.md), [docs/ISTERLER.md](docs/ISTERLER.md)
- [docs/MITCAD_ENTEGRASYON.md](docs/MITCAD_ENTEGRASYON.md) — MitCad bileşeni ve geliştirme yol haritası
- [bilesenler/OKUBENI.md](bilesenler/OKUBENI.md) — gömülü bileşenler
- Oturum ve çökme günlükleri: `logs/` (çalışma sırasında oluşur)
