# C alanının tablo aralığından çıkması

**Güncel durum:** Kullanıcı talebiyle [C kırpma ve kaynak sınırlaması kaldırıldı](NO_C_CLIPPING.md).
Bu sayfadaki sınırlı kaynak ve projeksiyon sonuçları eski deneylerin kaydıdır.

Güncelleme: [C denklemi ve flamelet/PDF denetimi](C_EQUATION_AUDIT.md) sonrasında
`projectProgress` varsayılanı `false` yapıldı. Aşağıdaki 50 adımlık sonuçlar
önceki, alan projeksiyonu açık deneyin tarihsel kaydıdır. Yeni 100 adımlık NIST
deneyinde alan projeksiyonu kapalıdır; bu yeni deney de fiziksel yakınsama
veya alev validasyonu olarak yorumlanmamalıdır.

NIST methanol case'inin eski 300 adımında taşınan C maksimumu 1.78313469247 idi.
Aynı hücrede tablodan alınan Y_CO + Y_CO2 + Y_H2O = 0.122673089712,
ham kimyasal kaynak ise +5.18191429164 kg/m3/s idi. Tablo sorgusunda c=1'e
sınırlama yapılması, taşınan C alanını sınırlamıyordu.

## Yeni sayısal işlem

- Ham tablo değiştirilmez. c=0 ucunda dışarı yönlü negatif, c=1 ucunda
  dışarı yönlü pozitif kaynak kapatılır. Düzeltme sadece ilk/son c aralığında
  doğrusal olarak sıfıra iner. İç düğümlerdeki ve uçlardan içeri yönlü kaynaklar korunur.
- Etkin kimyasal kaynak Su - Sp*C olarak örtük işlenir. Pozitif kaynak C_b'ye,
  negatif kaynak C_u'ya yaklaşır. Bu, büyük zaman adımında açık kaynak taşmasını önler.
- Z ve varyansın ayrı taşınması nedeniyle yerel C_u/C_b sınırları, C taşıma
  denkleminin kendiliğinden koruduğu sınırlar değildir. Çözüm sonrasında kalan
  aralık ihlalleri yerel [C_u,C_b] aralığına yansıtılır ve ayrıca raporlanır.
  Bu son işlem **korunumlu değildir**; küçük olduğu ayrıca doğrulanmalıdır.
  Düzeltme C<=1 gibi genel bir kesme değildir.

## İzlenecek alanlar

| Alan | Anlam |
|---|---|
| fgm_omega_C_kg_m3_s | Ham tablodaki kaynak; teşhis için korunur |
| FGM_omegaCUsed | Uç koşulu uygulanmış, mevcut durumda değerlendirilen kaynak |
| FGM_CSourceSu / FGM_CSourceSp | Su-Sp lineerleştirmesi; her thermo güncellemesinde yenilenir |
| FGM_CCorrection | Son C çözümünden sonra uygulanan delta C |
| FGM_CResidual | Taşınan C ile tablo sorgusunun temsil ettiği C farkı |

Logdaki `FGM progress projection` satırları değişen hücre sayısını, en büyük
delta C'yi, işaretli ve mutlak toplam rho*V*deltaC miktarını verir (kg).
Kararlı çözücüde bunlar iterasyon başına düzeltmelerdir; fiziksel kg/s değildir.
Sınır şartlarındaki sabit C değerleri bu işlemle değiştirilmez; kullanıcı
sınır koşullarının da tablo aralığıyla uyumunu sağlamalıdır.

Bu politika sonlu manifold için sayısal bir uç kapanışıdır. Özellikle sabit Y
ile entalpi değiştirilerek oluşturulmuş dallarda gerçek sönme/yeniden tutuşma
kinetiğinin doğrulandığı anlamına gelmez. Düzeltme miktarı, ağ ve yakınsama
duyarlılığı fiziksel sonuçlar kullanılmadan önce incelenmelidir.

## Derleme ve tekrar çalıştırma

FGMCombustion sınıfının alanları değiştiği için yalnız tek DLL/so güncellenmez.
`openfoam/Allwmake` ile bağımlı kütüphaneler ve beş çözücü birlikte derlenir.
WSL oturumunda OpenFOAM v2412 ortamından sonra `source openfoam/env.sh`
kullanılarak bu projedeki güncel çözücü seçilmelidir. Tabloyu yeniden üretmek gerekmez.

Eski `output/NISTmethanolSpray/reacting-coarse-wsl` sonuçları korunur.
Deneme `reacting-coarse-wsl-Cfix` içinde özgün 0 alanlarından başlatılır;
aralık dışına çıkmış eski 300 alanından devam edilmez.

Bağımsız test: `openfoam/tests/progressSource/verify.py prepare`, ardından
`fgmProgressSourceTest <fgmTable> <input.txt> <output.txt>` ve `verify.py verify`.
Test, gerçek tablo üzerinde SciPy referansını ve çok büyük/küçük zaman
adımlarında homojen reaksiyon güncellemesinin sınırlarını kontrol eder.

## 26 Ekim 2026 kontrol sonucu

- Gerçek PDF tablosuyla 2100 sorgu (1194 pozitif, 396 negatif etkin kaynak),
  1e-6–1e6 s homojen reaksiyon adımları: referans ve sınır testleri geçti.
- WSL v2412, 58274 hücreli ayrı NIST case'i, özgün 0'dan 50 iterasyon: normal çıkış.
- Kaydedilen 10/20/30/40/50 alanlarında C ile ürün türleri toplamı farkı <9.1e-11.
  50'de C maksimumu 0.29726756762; son düzeltme sıfır.
- Tüm koşuda en büyük yerel delta C 0.0288141; iterasyonlar boyunca mutlak
  rho*V*deltaC toplamı 5.19965e-7 kg. Bu değer fiziksel debi değildir.
- 30, 40 ve 50'de kaydedilen düzeltme alanları sıfırdır. İlk iterasyonlardaki
  müdahale saklanmıştır; korunum veya fiziksel alev doğrulaması iddia edilmez.
- Windows'ta altı DLL, beş çözücü ve iki mevcut test aracı güncellendi;
  13 dosyanın derleme çıktısıyla SHA-256 eşitliği kontrol edildi. Ayrı küçük
  tablo case'inde checkMesh ve iki çözüm adımı başarılı; C/tür toplamı farkı
  <2.2e-9. `output/progress-fix-windows-smoke` raporları korunmuştur.

Makine tarafından okunabilir sonuçlar: `output/progress-source-test/report.json`
ve `output/NISTmethanolSpray/reacting-coarse-wsl-Cfix/progress-fix-report.json`.
