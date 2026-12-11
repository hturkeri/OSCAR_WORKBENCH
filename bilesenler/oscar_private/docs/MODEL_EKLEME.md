# OSCAR Private'a elle model ekleme

Bu rehber, çözücü koduna dokunmadan yeni bir model eklemeyi anlatır. Şu an bu yolla eklenebilen model türleri
**sıcaklık sınır koşulu** (`BoundaryCondition<scalar>`, `temperature/`) ve **hız sınır koşulu**dur
(`BoundaryCondition<Vec3>`, `velocity/`; vakada `velocity_bc` + `velocity_bc_params`, aynı adımlarla); türbülans modelleri, diğer alanların sınır koşulları ve kaynak terimleri mimari geçişin
sonraki adımlarında aynı düzene katılacak (bkz. [MIMARI.md](MIMARI.md)).

## Kısa yol (5 adım)

1. Şablonu kopyalayın:
   `docs/sablon/sablonDuvarSicakligi.cpp` → `src/discretisation/boundaryConditions/temperature/benimModelim.cpp`
2. Sınıf adını (`SablonDuvarSicakligi`) ve kayıt adını (`"sablonDuvarSicakligi"`) değiştirin. Kayıt adı, vaka
   dosyasında yazacağınız addır; `typeName()` aynı adı döndürmelidir.
3. `updateValues` ve `matrixCoeffs` gövdelerini kendi fiziğinize göre yazın (aşağıda).
4. Derleyin: `bash derle.sh $HOME/op_build/oscar_private` (yeni `.cpp` dosyası kendiliğinden bulunur; 0 uyarı şart).
5. Vaka dosyasında seçin:

```json
"boundaries": {
  "walls": {"type": "wall",
            "temperature_bc": "benimModelim",
            "temperature_bc_params": {"T0": 300, "dTdx": 50}}
}
```

`temperature_bc_params` serbest bir JSON nesnesidir; modeliniz kurucuda `spec.temperatureBcParams.num("T0", 300)`
gibi okur. Bilinmeyen bir ad verilirse çözücü açılışta durur ve kayıtlı bütün adları listeler.

Test: `bash tests/model_ekleme_testi.sh` şablonun bu yolla derlenip seçilebildiğini ve (eğim 0 iken) yerleşik
`fixedWallTemperature` ile bayt bayt aynı sonucu verdiğini sınar.

## Bir sınır koşulu ne yapar?

Her alanın (şimdilik sıcaklık `T`) her fiziksel yamasında bir `BoundaryCondition<scalar>` nesnesi vardır
(`src/discretisation/boundaryConditions/BoundaryCondition.hpp`). İki görevi vardır:

| Yöntem | Ne zaman çağrılır | Yazdığı |
|---|---|---|
| `updateValues(ctx, Tb, q)` | her iterasyonda sınır değerleri güncellenirken | `Tb[bf]` yüz sıcaklığı [K], `q[bf]` duvardan akışkana ısı akısı [W/m², akışkana doğru +] |
| `matrixCoeffs(ctx, a)` | enerji denklemi kurulurken | `a[bf].diag` (köşegene eklenir), `a[bf].source` (sağ tarafa eklenir) ve `hasDiag` / `hasSource` bayrakları |

Enerji denklemi `cp` ile bölünmüş biçimde kurulur: yayınım katsayısı Γ = k/cp, taşınım katsayısı kütle akısı φ [kg/s].
Bu yüzden ısı akısından gelen kaynak `q |S| / cp` olarak yazılır (bkz. `wallHeatFlux.cpp`).

Yüz döngüsü `forFaces(ctx, [&](label f, size_t bf) { ... })` ile yapılır: `f` yerel ağdaki yüz numarası,
`bf = f - nInternalFaces` sınır dizilerinin indisidir. Gövde YALNIZ `bf` indisine yazmalıdır (başka yüzün değerine
`+=` yapılmaz); bu kural ileride aynı kodun çok çekirdekte ve GPU'da değiştirilmeden çalışmasını sağlar.

### Bağlam (`ctx`) içinde neler var?

| Ad | Anlamı |
|---|---|
| `ctx.mesh` | ağ: `owner[f]`, `Cf[f]` yüz merkezi, `Sf[f]`, `magSf[f]` yüz alanı, `deltaCoeff[f]` = 1/(n·d), `wallDist[f]` hücre merkezinden yüze normal uzaklık |
| `ctx.cellValues[c]` | hücre sıcaklığı |
| `ctx.massFlux[f]` | yüz kütle akısı φ [kg/s] (dışarı +) |
| `ctx.conductivity`, `ctx.cp` | akışkan k [W/m/K], cp [J/kg/K] |
| `ctx.wallConductivity[bf]` | duvar efektif iletkenliği (laminerde k, türbülanslıda ısıl duvar fonksiyonundan) |
| `ctx.gammaFluid(bf)` | akışkan tarafı Γ = k/cp + μt/Prt (giriş, basınç sınırı) |
| `ctx.gammaWall(bf)` | duvar Γ = k_duvar/cp |

### Yerleşik sıcaklık sınır koşulları

| Ad | Varsayılan olarak nerede seçilir | Davranış |
|---|---|---|
| `inflowTemperature` | velocity-inlet, mass-flow-inlet | giriş sıcaklığı sabit; taşınım upwind |
| `backflowTemperature` | basınç sınırı (outlet / opening) | dışarı akışta hücre değeri, geri akışta `temperature` |
| `zeroFlux` | yalıtılmış duvar, symmetry, empty | ısı geçmez |
| `fixedWallTemperature` | wall + `thermal: temperature` | duvar sıcaklığı sabit |
| `wallHeatFlux` | wall + `thermal: heat-flux` | sabit ısı akısı |
| `wallConvection` | wall + `thermal: convection` | dış ortama taşınım (h, T∞) |

### Yerleşik hız sınır koşulları

| Ad | Varsayılan olarak nerede seçilir | Davranış |
|---|---|---|
| `wallVelocity` | wall | kaymaz duvar; `wall_velocity`'nin teğetsel bileşeni (hareketli duvar) |
| `inflowVelocity` | velocity-inlet | `velocity_magnitude` (yüze dik) ya da `velocity` vektörü |
| `massFlowInflowVelocity` | mass-flow-inlet | yüze dik, \|U\| = ṁ/(ρA) |
| `openingVelocity` | basınç sınırı | sıfır gradyan; geri akışta hücre hızı açık taşınır |
| `slipVelocity` | symmetry | hücre hızının teğetsel bileşeni |
| `emptyPlane` | empty | 2B çözümde çözülmeyen yön |

Hız koşulları ayrıca `initValues(ctx, Ub, patchArea)` ile başlangıç değerini yazar (ör. kütle debisinden hız).
Hız koşulları ayrıca `boundaryMassFlux(ctx, hücreHızı, phi)` ile sınır kütle akısını verir (giriş: ρ U_giriş·S,
açıklık: ρ U_P·S, duvar/simetri/empty: 0); basınç denklemi aynı yöntemi H/A alanıyla çağırır.

### Yerleşik basınç sınır koşulları (`pressure/`, vakada `pressure_bc` + `pressure_bc_params`)

| Ad | Varsayılan olarak nerede seçilir | Davranış |
|---|---|---|
| `fixedPressure` | basınç sınırı (outlet / inlet / opening) | `pressure` değeri; `fixesValue() = true`: basınç denklemi Dirichlet katkısı alır |
| `extrapolatedPressure` | diğer tüm yamalar | yüz basıncı = hücre basıncı |

Basınç denklemi yalnız `fixesValue()` ve yüz değerini (`pb`) okur; zamanla değişen bir çıkış basıncı modeli
`updateValues` içinde yüz değerini yazıp `fixesValue()` için `true` döndürür.

`temperature_bc` verilmezse ad, tip ve `thermal` anahtarından yukarıdaki tabloya göre seçilir; eski vaka dosyaları
değişmeden çalışır.

## Kurallar

* **Temiz oda:** OpenFOAM (veya başka GPL) kaynak kodu açılıp kopyalanmaz, çevrilmez. Model, makaledeki denklemden
  kendi adlarımızla yazılır. `python3 -B tests/lisans_denetimi.py` her PR'da (CI) çalışır.
* Yalnız C++17 standart kütüphanesi; 0 derleyici uyarısı.
* Sınıf adları İngilizce, açıklamalar Türkçe.
