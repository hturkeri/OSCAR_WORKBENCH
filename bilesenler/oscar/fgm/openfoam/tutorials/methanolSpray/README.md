# Metanol spreyi: FGM bağlantı örneği

`simpleSprayFGMFOAM` / `fgmLagrangian` için küçük buharlaşma testi.
Model ve kaynak denklemleri: [fgmLagrangian](../../src/fgmLagrangian/README.md).
Süreli ateşleme, steady FV + transient spray ve dört bölge seçeneği için
[methanolSprayIgnition](../methanolSprayIgnition/README.md) örneğini kullanın.
Temel buharlaşma örneği ateşleme olmadan çalışmaya devam eder.
Sandia D'nin saf metan tablosundan ayrı, saf CH3OH–hava tablosu kullanır.

- Gaz girişi: 600 K kuru hava, 10 m/s, 101325 Pa.
- Sıvı: 300 K metanol, 20 µm damlacık, 10 m/s, 10⁻⁷ kg/s.
- Alan: 0.1 × 0.01 × 0.01 m, 320 hücre; yan yüzler kaymalı ve adyabatik.
- Ranz–Marshall ısı aktarımı, küresel sürükleme, liquidEvaporation;
  parçalanma, çarpışma ve radyasyon kapalı.
- k–epsilon ve giriş k=0.01 m²/s², epsilon=0.1 m²/s³ örnek varsayımlarıdır.
- Varsayılan 20 SIMPLE iterasyonu, her iterasyonda 20 parcel akımı.
  Bu sayı istatistiksel veya kararlı çözüm yakınsaması garantisi değildir.

Tablo ve case hazırlamak için proje kökünde:

```powershell
.venv\Scripts\python.exe fgm.py --config openfoam/tutorials/methanolSpray/config.smoke.json --output output/methanolSpray_manifold --overwrite
.venv\Scripts\python.exe pdf_table.py output/methanolSpray_manifold --output output/methanolSpray_pdf --mean-count 11 --segregations 0,0.01,0.1,0.5,1 --overwrite
.venv\Scripts\python.exe openfoam/tools/prepare_table.py output/methanolSpray_pdf openfoam/tutorials/methanolSpray/constant
.venv\Scripts\python.exe openfoam/tools/make_spray_case.py openfoam/tutorials/methanolSpray
```

Son komut 0 alanlarını ve case ayarlarını yeniden yazar. Hazırlama, tablo
oluşturma ve çalıştırma ayrı adımlardır. `config.smoke.json` yalnız beş Z
noktası kullanır; araştırma amaçlı kullanım için tablo ve ağ yakınsaması gerekir.

WSL/Linux altında, `openfoam` klasöründen:

```bash
source /usr/lib/openfoam/openfoam2412/etc/bashrc
bash Allwmake
source env.sh
cd tutorials/methanolSpray
bash Allrun
```

`Allrun` ağı yeniden kurar ve `startFrom startTime` ile çalıştırır. Mevcut
çözümden devam için uygun `startFrom latestTime` ayarından sonra solver'ı
doğrudan çalıştırın. Z/C/ha tablo sınırı artıkları ve kütle kaynaklarını izleyin.
Sıvı modeli, yakıt mekanizması, ağ ve parçacık sayısı için fiziksel doğrulama
bu örneğin kapsamı dışındadır.
