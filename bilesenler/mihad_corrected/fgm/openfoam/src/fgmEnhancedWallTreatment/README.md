# FGM enhanced wall treatment

OpenCFD OpenFOAM v2412 iÃ§in `libfgmEnhancedWallTreatment.so`.
Fluent Theory Guide'da yayÄ±mlanan iki katmanlÄ± model ve Kader harmanlama
yaklaÅŸÄ±mÄ±nÄ± temel alan, aÃ§Ä±k kaynaklÄ± bir uygulamadÄ±r. Fluent'in kaynak kodunun
kopyasÄ± veya bÃ¼tÃ¼n seÃ§eneklerinin birebir karÅŸÄ±lÄ±ÄŸÄ± deÄŸildir.

## BileÅŸenler

- `fgmEWTRealizableKEpsilon`: OpenFOAM `realizableKE` dÄ±ÅŸ bÃ¶lgesi; deÄŸiÅŸken
  Cmu ve realizable epsilon denklemi, iki katmanlÄ± EWT iÃ§ bÃ¶lgesiyle birleÅŸir.
  [SeÃ§im, denklemler ve testler](REALIZABLE.md).
- `fgmEWTKEpsilon`: standart kâ€“epsilon dÄ±ÅŸ bÃ¶lgesi, Wolfstein iÃ§ bÃ¶lgesi,
  Chenâ€“Patel uzunluk Ã¶lÃ§ekleri ve sÃ¼rekli geÃ§iÅŸ.
- `fgmEWTNutWallFunction`: hÄ±zdan sÃ¼rtÃ¼nme hÄ±zÄ±nÄ± deterministik, aralÄ±ÄŸÄ±
  daraltan bir Ã§Ã¶zÃ¼mle bulur; viskoz, tampon ve logaritmik bÃ¶lgeleri harmanlar.
- `fgmEWTAlphatWallFunction`: aynÄ± sÃ¼rtÃ¼nme hÄ±zÄ±nÄ± kullanarak Ä±sÄ±l duvar
  yasasÄ±nÄ± uygular. OpenFOAM compressible `alphat` birimi **kg/(m s)**'dir.
- `ewtLaws.H`: ortak skaler baÄŸÄ±ntÄ±lar; baÄŸÄ±msÄ±z C++ limit testinde de kullanÄ±lÄ±r.

Model ve iki sÄ±nÄ±r koÅŸulu birlikte kullanÄ±lmalÄ±dÄ±r. `k` ve `epsilon` iÃ§in
duvarda `zeroGradient`, `U` iÃ§in kaymama koÅŸulu kullanÄ±lÄ±r. Bu modelle birlikte
`epsilonWallFunction` eklemeyin; yakÄ±n duvar kapanÄ±ÅŸÄ±nÄ± model zaten uygular.
KÃ¼tÃ¼phane compressible `fluidThermo` tÃ¼rbÃ¼lans arayÃ¼zÃ¼ne kayÄ±tlÄ±dÄ±r; projenin
FGM, spray FGM ve CHT akÄ±ÅŸkan bÃ¶lgelerinde aynÄ± sÃ¶zlÃ¼klerle seÃ§ilebilir.
CHT katÄ± bÃ¶lgelerinde tÃ¼rbÃ¼lans modeli seÃ§ilmez.

## Uygulanan denklemler

`Re_y = y sqrt(k)/nu`, `C_l = kappa Cmu^(-3/4)`.

```
l_mu = C_l y (1 - exp(-Re_y/70))
l_epsilon = C_l y (1 - exp(-Re_y/(2 C_l)))
epsilon_inner = k^(3/2)/l_epsilon
nu_t_inner = Cmu l_mu sqrt(k)
w = 0.5 [1 + tanh((Re_y - ReYStar) atanh(0.98)/deltaReY)]
nu_t = w Cmu kÂ²/epsilon + (1-w) nu_t_inner
```

VarsayÄ±lan `ReYStar=200`, `deltaReY=20`, `kappaEWT=0.41`, `Cmu=0.09`.
`deltaReY`, geÃ§iÅŸ merkezinden aÄŸÄ±rlÄ±ÄŸÄ±n 0.01/0.99 olduÄŸu noktalara uzaklÄ±ktÄ±r.
Epsilon taÅŸÄ±nÄ±m denklemi Ã§Ã¶zÃ¼lÃ¼r, ardÄ±ndan iÃ§ bÃ¶lge cebirsel deÄŸeriyle
harmanlanÄ±r; bu deÄŸer k denklemindeki daÄŸÄ±lÄ±m teriminde kullanÄ±lÄ±r.
Bu sayÄ±sal uygulamada epsilon denklemi bÃ¼tÃ¼n hÃ¼crelerde kurulur. DolayÄ±sÄ±yla
yazdÄ±rÄ±lan **ham epsilon taÅŸÄ±nÄ±m artÄ±ÄŸÄ±**, cebirsel iÃ§ bÃ¶lge kapanÄ±ÅŸÄ± nedeniyle
sÄ±fÄ±ra inmeyebilir; nihai alanlarÄ±n duraÄŸanlÄ±ÄŸÄ±, k/h/U artÄ±klarÄ± ve korunum da
izlenmelidir. Bu, Fluent'in aÃ§Ä±klanmayan ayrÄ±klaÅŸtÄ±rma ayrÄ±ntÄ±larÄ±nÄ±n yeniden
Ã¼retildiÄŸi anlamÄ±na gelmez.

```
Gamma_u = -0.01 (y+)^4/(1+5 y+)
u+ = exp(Gamma_u) y+ + exp(1/Gamma_u) ln(E y+)/kappa
Gamma_T = -0.01 (Pr y+)^4/(1+5 PrÂ³ y+)
T+ = exp(Gamma_T) Pr y+ + exp(1/Gamma_T) Prt [ln(E y+)/kappa + P]
P = 9.24 [(Pr/Prt)^0.75-1] [1+0.28 exp(-0.007 Pr/Prt)]
```

`E=9.8`, `kappa=0.41`, `Prt=0.85`. SÄ±fÄ±r hÄ±z limiti analitik olarak ele
alÄ±nÄ±r; Ã§ok kÃ¼Ã§Ã¼k y+ iÃ§in sÃ¶nÃ¼mlenen logaritmik terim gÃ¼venli biÃ§imde sÄ±nÄ±rlanÄ±r.
`nut = max(uTauÂ²/|dUt/dn| - nu, 0)` ve
`alphat = max(mu y+/T+ - alpha, 0)` kullanÄ±lÄ±r.
`alpha=kappa_thermal/Cp`, `Pr=mu/alpha` deÄŸerleri mevcut thermo modelinden gelir;
FGM Ã§alÄ±ÅŸmasÄ±nda bu Ã¶zellikler tablodan alÄ±nÄ±r. Pozitiflik sÄ±nÄ±rlamasÄ±, bazÄ±
geÃ§iÅŸ koÅŸullarÄ±nda negatif ek taÅŸÄ±nÄ±m katsayÄ±sÄ±na izin vermez.

Duvara komÅŸu hÃ¼crelerin tÃ¼rbÃ¼lans Ã¼retimi, Kader'in harmanlanmÄ±ÅŸ hÄ±z
**tÃ¼revi** ile hesaplanÄ±r; kaba aÄŸda doÄŸrudan `U_cell/y` kullanÄ±larak aÅŸÄ±rÄ±
Ã¼retim oluÅŸturulmaz. Birden fazla duvar yÃ¼zÃ¼ne komÅŸu hÃ¼crede katkÄ±lar ortalanÄ±r.
Duvar dÄ±ÅŸÄ±ndaki Ã¼retim, standart kâ€“epsilon hÄ±z gradyanÄ± ifadesidir.

## SeÃ§im

`system/controlDict`:
```
libs ("libfgmEnhancedWallTreatment.so");
```

`constant/turbulenceProperties` (CHT iÃ§in `constant/<fluid>/...`):
```
simulationType RAS;
RAS
{
    RASModel fgmEWTKEpsilon;
    turbulence on;
    fgmEWTKEpsilonCoeffs
    {
        Prt 0.85;
        ReYStar 200;
        deltaReY 20;
        kappaEWT 0.41;
    }
}
```

Duvar `nut` koÅŸulu: `type fgmEWTNutWallFunction; value uniform 0;`.
Duvar `alphat` koÅŸulu:
`type fgmEWTAlphatWallFunction; Prt 0.85; value uniform 0;`.
Hacim ve duvar Prt deÄŸerlerini aynÄ± seÃ§in. Kappa deÄŸiÅŸtirilecekse modeldeki
`kappaEWT` ile nut duvarÄ±ndaki `kappa` birlikte deÄŸiÅŸtirilmelidir.
`fvSchemes` iÃ§inde `wallDist { method meshWave; }` bulunmalÄ±dÄ±r.

FGM enerji denklemi mutlak entalpi Ã§Ã¶zer. Verilen tutorial'da duvar `ha`
sabit, `T` calculated'dÄ±r. GerÃ§ek mekanizmada `ha=Cp*T` varsaymayÄ±n;
istenen duvar sÄ±caklÄ±ÄŸÄ±nÄ±n tablodaki mutlak entalpisini kullanÄ±n. CHT'de
mevcut `fgmCoupledTemperature` / `fgmCoupledEnthalpy` koÅŸullarÄ± korunur;
akÄ±ÅŸkanÄ±n nut/alphat sÄ±nÄ±r koÅŸullarÄ± bu kÃ¼tÃ¼phaneden seÃ§ilir.

## Kapsam ve doÄŸrulama

DÃ¼zgÃ¼n, geÃ§irimsiz duvarlar; dengeye yakÄ±n, dÃ¼ÅŸÃ¼k Mach akÄ±ÅŸlarÄ± iÃ§in baÅŸlangÄ±Ã§
uygulamasÄ±dÄ±r. PÃ¼rÃ¼zlÃ¼lÃ¼k, duvar enjeksiyonu/emmesi, Fluent'in basÄ±nÃ§ gradyanÄ±
ve sÄ±kÄ±ÅŸtÄ±rÄ±labilirlik/viskoz Ä±sÄ±nma dÃ¼zeltmeleri, RSM/SST ve scalable wall
function seÃ§enekleri uygulanmamÄ±ÅŸtÄ±r. AyrÄ±lmalÄ±/kuvvetli basÄ±nÃ§ gradyanlÄ±
akÄ±ÅŸlarda ayrÄ±ca fiziksel validasyon gerekir. Hareketli duvarlarda gÃ¶reli
teÄŸetsel hÄ±z kullanÄ±lÄ±r. AÄŸ hareketi ve paralel Ã§alÄ±ÅŸtÄ±rma iÃ§in deneysel bir
validasyon bu tutorial kapsamÄ±nda sunulmamaktadÄ±r.

`../../tutorials/enhancedWallTreatment` iÃ§inde ince/kaba Ä±sÄ±tÄ±lmÄ±ÅŸ kanal ve
eÅŸleÅŸtirilmiÅŸ standart thermo referansÄ± vardÄ±r. Bu testler sayÄ±sal doÄŸrulama
ve entegrasyon testidir; Fluent sonuÃ§larÄ± veya deneylerle doÄŸrulama deÄŸildir.

Kaynaklar:
- [Ansys Fluent Theory Guide: Enhanced Wall Treatment](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_th/ch04s18s02.html)
- [Fluent 12 Theory Guide, denklemlerin eriÅŸilebilir sÃ¼rÃ¼mÃ¼](https://www.afs.enea.it/project/neptunius/docs/fluent/html/th/node101.htm)
- Epsilon/k taÅŸÄ±nÄ±mÄ± OpenFOAM v2412 `kEpsilon` modelinden uyarlanmÄ±ÅŸtÄ±r;
  ilgili dosyada telif bilgileri korunmuÅŸtur. KÃ¼tÃ¼phane GPL-3.0-or-later'dÄ±r.

**Güncelleme (25 Aralık 2026):** Yukarıdaki "epsilon çözülür, ardından harmanlanır" ve
"ham epsilon artığı sıfıra inmeyebilir" açıklamaları eski sürüm içindir. Epsilon artık
denklem satırında harmanlanır; ayrıntı: [REALIZABLE.md](REALIZABLE.md).
