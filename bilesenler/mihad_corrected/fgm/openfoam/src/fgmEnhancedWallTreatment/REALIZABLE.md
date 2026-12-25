# Realizable k–epsilon + enhanced wall treatment

OpenCFD OpenFOAM v2412 için `fgmEWTRealizableKEpsilon`, mevcut
`libfgmEnhancedWallTreatment.so` içine kayıtlı ayrı bir RAS modelidir.
Standart `fgmEWTKEpsilon` değiştirilmemiştir. İki model arasında seçim yapılır.

## Kullanım

controlDict: `libs ("libfgmEnhancedWallTreatment.so");`

```foam
simulationType RAS;
RAS
{
    RASModel fgmEWTRealizableKEpsilon;
    turbulence on;
    fgmEWTRealizableKEpsilonCoeffs
    {
        A0 4;
        C2 1.9;
        sigmak 1;
        sigmaEps 1.2;
        Prt 0.85;
        ReYStar 200;
        deltaReY 20;
        kappaEWT 0.41;
        CmuInner 0.09;
        nutRelaxation 1;
        writeEWTDiagnostics false;
    }
}
```

Duvarlarda `nut: fgmEWTNutWallFunction`, `alphat: fgmEWTAlphatWallFunction`,
`k` ve `epsilon: zeroGradient`, hız için noSlip kullanılır. Epsilon duvar
kapanışı modelin içindedir; ayrıca epsilonWallFunction eklemeyin.
fvSchemes içinde `wallDist { method meshWave; }` bulunmalıdır. Compressible
fluidThermo arayüzündeki FGM/spray/CHT akışkan çözücüleriyle kullanılabilir.

## Model ayrımı

Dış bölgenin Cmu hesabı OpenFOAM realizableKE::rCmu fonksiyonundan alınır;
sabit 0.09 ile değiştirilmez. Realizable epsilon denklemindeki üretim
`C1*S*epsilon`, `C1=max(eta/(5+eta),0.43)`, `eta=S*k/epsilon` ve dağılım
`C2*epsilon²/(k+sqrt(nu*epsilon))` korunur. Standart k–epsilon'in C1/C3
sıkışma düzeltmesi bu denkleme eklenmez. K denkleminin dilatasyon terimi
özgün realizable modeldeki gibi korunur.

İç bölgede mevcut Wolfstein/Chen–Patel kapanışı kullanılır:

```
Cl = kappaEWT * CmuInner^(-3/4)
ReY = y*sqrt(k)/nu
l_mu = Cl*y*(1-exp(-ReY/70))
l_epsilon = Cl*y*(1-exp(-ReY/(2*Cl)))
epsilon_inner = k^(3/2)/l_epsilon
nut_inner = CmuInner*l_mu*sqrt(k)
nut = w*Cmu_realizable*k²/epsilon + (1-w)*nut_inner
```

Buradaki **CmuInner=0.09 yalnız iç bölge uzunluk/viskozite kapanışına aittir**.
Dış bölge Cmu'su değildir. `w` mevcut tanh geçiş fonksiyonudur. Epsilon,
iç bölge kapanışıyla **denklem satırında, çözümden önce** harmanlanır. Nut tüm alanda realizable değerle
güncellenir, ardından iç hücrelerde ve bağlı olmayan sınır yüzlerinde
harmanlanır; son olarak duvar koşulları uygulanır. Böylece girişin duvara
yakın yüzlerinde de aynı kapanış kullanılır.
Duvar komşuluğunda k üretimi mevcut harmanlanmış hız yasasının türevini kullanır.

### Epsilon eşleştirmesi, üretim ve pozitiflik (iki EWT modelinde de)

Eskiden taşınım denklemi çözülüyor, ardından iç hücrelerin epsilon'u cebirsel
değerle değiştiriliyordu. Komşu hücreler çözüm sırasında başka bir epsilon
gördüğü için ham epsilon artığı bir tabanda takılıyordu. Şimdi her satır
`w (A eps - b) + (1-w) D (eps - eps_inner) = 0` olarak kuruluyor ve artık
sıfıra iniyor. Kaynak: r11 paketi (r7–r10 düzeltmeleri).

- Standart modelde epsilon üretimi `C1 G epsilon/k`: G, harmanlanmış gerçek
  `nut` ile hesaplanır. Eski `C1 Cmu k` biçimi yalnız harmanlanmamış
  `nut = Cmu k²/epsilon` için doğruydu.
- Realizable modelde C1 ve epsilon üretimi, k üretimiyle aynı duvar kaymasını kullanır.
- `positiveTransport` (varsayılan true): negatif k/epsilon üretebilecek matris
  katsayıları önceki iterasyona ertelenir; yakınsamış çözüm değişmez.
- `implicitEpsilonBlending` (varsayılan true): false yalnız eski harmanlama
  sırasını açar, karşılaştırma içindir; üretim düzeltmeleri açık kalır.
- Epsilon matrisi asimetriktir: `smoothSolver`/`symGaussSeidel` ya da `PBiCGStab`
  kullanın, `PCG` kullanmayın. Arayüz smoothSolver yazar.
- Sonlu olmayan k/epsilon/nu ya da sıfır duvar mesafesinde çözücü hücreyi yazıp durur.

`writeEWTDiagnostics true`, çıktı zamanlarında boyutsuz `ewtCmu` alanını yazar:
bu, iç/dış ağırlıkla harmanlanmış katsayı değil, dış bölgenin değişken Cmu'sudur.

`nutRelaxation` (0,1] aralığında sayısal iterasyon gevşetmesidir, varsayılan 1
ile kapalıdır. İlk viskozite kurulumu tam kapanışla yapılır; sonraki
güncellemeler önceki iterasyonla gevşetilebilir. Yakınsamış bağıntı değişmez.
Zamana bağlı çözümde 1'den küçük değerlerin zaman adımı/iterasyon duyarlılığı
ayrıca incelenmelidir. İnce/kaba ağ ve eş termo steady tutorial'ları 0.2 kullanır.

Bu, projenin açık kaynaklı realizable + iki katmanlı EWT uygulamasıdır;
Fluent'in bütün iç ayrıklaştırma ayrıntılarının birebir kopyası değildir.
Mevcut modelin düzgün duvar ve dengeye yakın akış kapsamı geçerlidir.

## Testler

`openfoam/tools/make_realizable_ewt_tutorial.py` yeni
`openfoam/tutorials/realizableEnhancedWallTreatment` girdilerini üretir.
İnce ve kaba (FGM) ısıtılmış kanallar, kaba ağda aynı termo
özellikli rhoSimpleFoam referansı,
özgün realizableKE ile dış bölge limiti karşılaştırması ve eski standart
model regresyonu bulunur. Dış bölge limiti testinde w=1 ve her iki tarafta
aynı native nutkWallFunction kullanılır; bu bir fiziksel duvar önerisi değil,
realizable denklemlerinin korunmasını kontrol eden sayısal testtir.

İnce ağ, üniform başlangıçtan 2400 iterasyon çalışır. SIMPLE gevşetmesi
p=0.3, U=0.7, k/epsilon=0.5, ha=0.9 ve nutRelaxation=0.2'dir. Önceki
basınç/momentum gevşetmesi kombinasyonları ince ağda kararsızdı; tutorial'ın
bu ayarlarını birlikte koruyun. Tek basınçlı FGM tablosunun %5 basınç
kontrolü değiştirilmemiştir. Geliştirme sırasındaki başarısız başlangıç
denemeleri output altında korunmuştur.

`openfoam/tests/check_realizable_ewt.py` korunum, alan pozitifliği, yakınsama,
y+, değişken Cmu ve native dış bölge eşdeğerliğini denetler.
Ölçülen sonuçlar: [test raporu](../../tutorials/realizableEnhancedWallTreatment/VERIFICATION.md).
