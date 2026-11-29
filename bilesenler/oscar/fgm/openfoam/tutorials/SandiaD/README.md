# Sandia D — saf CH4 tablosuyla FGM tutorial

Kurulum ve model açıklaması: [../../README.md](../../README.md).
Test sonuçları: [../../VALIDATION.md](../../VALIDATION.md).

Bu klasör çalıştırılabilir case'i içerir. `constant/fgmTable` hazırlanmışsa:

```bash
source /usr/lib/openfoam/openfoam2412/etc/bashrc
cd /mnt/c/Users/hasret/Downloads/fgm/openfoam
bash Allwmake
cd tutorials/SandiaD
bash Allrun
```

`Allrun` başlangıç ağını tekrar oluşturur; sıfırdan çalışma içindir. Daha önceki
çözümden devam ederken ağı yeniden oluşturmayın; `startFrom latestTime` ayarıyla
solver'ı doğrudan başlatın.

Varsayılan 0.2 s bitiş zamanı, test edilen 3 ms başlangıç koşusundan uzundur.
Çözüm boyunca tablo sınırlandırma mesajlarını, `FGM_hResidual` ve
`FGM_CResidual` alanlarını izleyin. Giriş hızı ilk 2 ms'de hedefe yükselir.

Taşınan alanlar: `Zmean`, `Zvar`, `C`, `ha`. Normalize çıktılar: `g`, `cNorm`, `eta`.
Saf CH4 bazında jet Z değeri **0.15637226482558783** olup PDF ekseninde tam düğümdür.
Pilot değeri **0.042726023454730824**. Deneysel Sandia mixture fraction koordinatına
geçişte bu farklı referans akımlarını dikkate alın.

Tablo dosyaları sürüm kontrolünde tutulmaz; yeniden üretmek için proje kökünden:

```powershell
.\.venv\Scripts\python.exe openfoam/tools/prepare_sandia.py --generate-config openfoam/tutorials/SandiaD/config.smoke.json --manifold output/sandiaD_pureCH4_manifold --pdf output/sandiaD_pureCH4_pdf --case openfoam/tutorials/SandiaD --mean-count 11 --nx 60 --overwrite
```

Bu komut 0 alanlarını ve case ayarlarını yeniden yazar. `config.production.json`
daha sık tablo üretimi için başlangıç ayarıdır; bağımsızlık doğrulaması gerektirir.
