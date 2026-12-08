# sprayFGMFoam — Aachen bomb FGM

OpenCFD OpenFOAM v2412 `sprayFoam/aachenBomb` tutorial'ından türetilmiştir.
Yeni `sprayFGMFoam` geçici PIMPLE çözücüsü, ortak `libfgmLagrangian.so`,
FGMCombustion ve FGMThermo kütüphanelerini kullanır. Bu sürüm sabit ağ içindir;
dinamik ağ, yüzey filmi ve transonik mod bağlanmamıştır. Bu tutorialda radyasyon
kapalıdır; isteğe bağlı gaz/damlacık P1 bağlantısı için [PARCEL_RADIATION.md](../../PARCEL_RADIATION.md) belgesine bakın.
Kaynaklar GPL-3.0-or-later kapsamındadır; [COPYING](../../COPYING).

## Korunan fiziksel koşullar

| Özellik | Değer |
|---|---|
| Hacim | 20 × 100 × 20 mm, kapalı duvarlar |
| Özgün ağ | 41 × 41 × 100 = 168100 hücre |
| Başlangıç gazı | 800 K, 5 MPa, hareketsiz |
| Oksitleyici | Kütlece O2=0.234, N2=0.766 |
| Yakıt | Saf sıvı C7H16, 320 K |
| Enjekte edilen toplam kütle | 6×10⁻⁶ kg |
| Enjeksiyon süresi | 1.25 ms |
| Enjektör | Özgün coneNozzleInjection, 0.19 mm dış çap |
| Damlacık modelleri | Özgün RanzMarshall, liquidEvaporationBoil, ReitzDiwakar |
| Enjeksiyon debi profili / boyut dağılımı | Özgün tablo / RosinRammler |
| Yerçekimi | (0, −9.81, 0) m/s² |
| Kontrol dosyası bitiş zamanı | 10 ms |

`reference/` değiştirilen özgün sözlükleri, `0.orig/` özgün başlangıç alanlarını
saklar. `fgm_case_report.json` FGM dönüşümündeki değişiklikleri listeler.

## Çözücü ve termodinamik

Zmean, Zvar, **normalize edilmemiş C** ve **mutlak ha** taşınır. C burada
`Y_CO2+Y_H2O`'dur; özgün beş tür mekanizmasında CO bulunmaz. Normalizasyon,
Favre beta(Z) / delta(c) / delta(eta) tablosundan kütüphane içinde yapılır.
ha oluşum entalpilerini içerir; enerji denkleminde ayrıca kimyasal Qdot yoktur.
Kinetik enerji ve basınç işi terimleri enerji denkleminde bulunur.

Damlacık kütle, momentum ve enerji kaynakları gaz denklemlerine girer.
`parcels.evolve()` her fiziksel zaman adımında **bir kez**, PIMPLE döngüsünün
dışında çağrılır. Aynı adımın buharlaşma kaynakları dış düzelticiler boyunca
yeniden kullanılır; yeni enjeksiyon yapılmaz. Basınç denklemi
ve rho/p güncelleme sırası OpenFOAM v2106 `sprayFoam` ile aynıdır
(`fvm::ddt(psi,p)`; psi'nin eski zaman değeri saklandığı için FGM bileşim/entalpi
değişiminin yoğunluğa etkisi bu terimde yer alır). PIMPLE `rhoMin`/`rhoMax`
okunur ve rho relaksasyonu uygulanır.

Basınç değişkeni mutlak `p`'dir; özgün solver'ın `p_rgh` ayrımı yerine
yerçekimi momentum denkleminde doğrudan yer alır. Gaz sınırları adyabatiktir:
ha için zeroGradient, T için tablo tarafından hesaplanan calculated kullanılır.

`cellValueSourceCorrection off` gereklidir. Yerel parcel düzeltmesi yerine gaz
durumu FGM kapanışından güncellenir. Sayısal ayarlar iki PIMPLE dış düzelticisi,
iki basınç düzelticisi ve en çok 2.5 µs zaman adımı kullanır.

## Mekanizma ve taşınım

Özgün tutorial'ın **5 tür / 1 geri dönüşsüz global reaksiyonu**, kesirli reaksiyon
mertebeleri ve NASA termodinamik katsayıları korunmuştur. `SPECIE` anahtar
sözcüğü Cantera dönüşümü için `SPECIES` olarak normalize edilir.
Bu mekanizma ayrıntılı heptan düşük sıcaklık kimyası değildir.

Özgün `chemkin/transportProperties`, bütün türlere aynı Sutherland katsayılarını
verir; Cantera flame çözücüsünün istediği moleküler çarpışma verisini içermez.
Bu nedenle FGM üretiminde C7H16 için
[LLNL n-heptane v3.1 NC7H16 taşıma kaydı](https://combustion.llnl.gov/sites/combustion/files/n_heptane_v3.1_transport.txt),
diğer dört tür için Cantera'nın paketindeki GRI taşıma verileri kullanılır.
Bu tercih özgün CFD tutorial'ıyla aynı taşınım modeli değildir.
Laminer tablo unity Lewis number varsayımıyla oluşturulur.

Hazırlanmış tablo: 5 MPa, yakıt 320 K, oksitleyici 800 K; eta ∈ [−1,1],
Tmin=250 K ve her Z için üst sıcaklık artışı 500 K. `config.smoke.json`
7 Z, 31 c ve 7 eta kullanır; PDF ekseni 26 Zmean ve 5 g içerir.
`config.production.json` daha sık ağ başlangıç önerisidir; adı doğrulanmış
bir üretim çözümü anlamına gelmez.

## Çalıştırma

Hazırlanmış tablo ve kaynaklar bu klasördedir. WSL/Linux, proje `openfoam`
klasöründen:

```bash
source /usr/lib/openfoam/openfoam2412/etc/bashrc
bash Allwmake
source env.sh
cd tutorials/aachenBombFGM
bash Allrun
```

`Allrun` ağı yeniden oluşturur. Mevcut çözümden devam için controlDict'te
`startFrom latestTime` seçip doğrudan `sprayFGMFoam` çalıştırın.

Tabloyu yeniden üretmek için proje kökünde:

```powershell
.venv\Scripts\python.exe openfoam/tools/prepare_aachen_mechanism.py openfoam/tutorials/aachenBombFGM
.venv\Scripts\python.exe fgm.py --config openfoam/tutorials/aachenBombFGM/config.smoke.json --output output/aachenBombFGM_manifold --overwrite
.venv\Scripts\python.exe pdf_table.py output/aachenBombFGM_manifold --output output/aachenBombFGM_pdf --mean-count 21 --segregations 0,0.01,0.1,0.5,1 --overwrite
.venv\Scripts\python.exe openfoam/tools/prepare_table.py output/aachenBombFGM_pdf openfoam/tutorials/aachenBombFGM/constant
.venv\Scripts\python.exe openfoam/tools/make_aachen_fgm_case.py openfoam/tutorials/aachenBombFGM
```

Son komut 0 alanlarını ve sayısal ayarları yeniden yazar; devam eden bir koşuda
kullanılmamalıdır. Mekanizma yolları bu komutlarda proje köküne göredir.
PDF'nin hazırlanması sırasında mekanizma erişilebilir olmalıdır; OpenFOAM
çalıştırması Python veya Cantera gerektirmez.

## Doğrulama ve kapsam

[Doğrulama kaydı](../../AACHEN_VALIDATION.md): özgün 168100 hücreli ağ checkMesh
kontrolünden geçti. Enjeksiyon testleri, aynı fiziksel ayarlarla ayrı **3630
hücreli** kopyalarda seri 100 µs, paralel 25 µs ve yeniden başlatılarak 125 µs'ye
kadar yapıldı. Tam ağda 10 ms koşu henüz doğrulanmadı.

Tablo tek basınçlıdır. Yerel basınç 5 MPa'dan ±%5'ten fazla uzaklaşırsa solver
açık hata verir; sınırı büyütmek kimyaya basınç bağımlılığı kazandırmaz. Kapalı
bombada güçlü yanma sonrasını güvenilir çözmek için basınç eksenli bir tablo
gerekebilir. Global mekanizma ve premixed FGM kapanışıyla tutuşma gecikmesinin,
sprey alevinin veya deneysel penetrasyonun doğrulandığı iddia edilmez.
