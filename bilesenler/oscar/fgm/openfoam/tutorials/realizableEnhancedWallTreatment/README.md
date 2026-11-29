# Realizable EWT kanal testleri

OpenCFD OpenFOAM v2412 ve Python (NumPy, Matplotlib) gerektirir.
Proje kökünden:

```bash
source /usr/lib/openfoam/openfoam2412/etc/bashrc
bash openfoam/Allwmake
bash openfoam/tutorials/realizableEnhancedWallTreatment/Allrun
```

- `fine`: 6400 hücreli, duvarı çözen FGM kanal; 2400 iterasyon.
- `coarse`: 480 hücreli FGM kanal; 2400 iterasyon.
- `coarseReference`: aynı ağ ve termo özelliklerle rhoSimpleFoam; 2400 iterasyon.
- `outerEWT` / `outerNative`: realizableKE dış bölge limiti; 20 iterasyon.
- `standardRegression`: mevcut fgmEWTKEpsilon modeli; 20 iterasyon.

Testler 300 K giriş, 350 K duvar ve 20 m/s üniform girişle başlar.
İnce ağın p=0.3, U=0.7, nutRelaxation=0.2 ayarlarını birlikte koruyun.
`Allrun` sonunda `openfoam/tests/check_realizable_ewt.py` alanların
pozitifliğini, korunumunu, yakınsamayı ve model karşılaştırmalarını denetler.

Küçük inert FGM tablosu, sabit taşıma özellikleriyle yazılım kontrolü içindir;
gerçek yanma tablosu veya deneysel doğrulama değildir.
Model seçimi ve denklemler: [REALIZABLE.md](../../src/fgmEnhancedWallTreatment/REALIZABLE.md).
