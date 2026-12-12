// OSCAR Private — türbülans modeli arayüzü (RANS, girdap viskozitesi modelleri).
//
// Bir türbülans modeli, çözücünün her SIMPLE iterasyonunda bir kez çağırdığı bir nesnedir. Modelin işi:
//   * kendi taşınım denklemlerini kurup çözmek (k-ω SST'de k ve ω),
//   * girdap viskozitesini (mut = ρ ν_t) güncellemek,
//   * duvar yüzlerinde duvar işlemini yapmak (duvar yüz değerleri, duvar ν_t'si, y+).
// Duvar dışı sınır yüzleri (giriş, geri akış, simetri) ve denklemlerin sınır katkıları sınır koşulu sınıflarındadır
// (discretisation/boundaryConditions/turbulence/); model bunlara dokunmaz.
//
// Modeller adla kayıtlıdır: vakadaki physics.turbulence değeri (örn. "k-omega-sst") kayıt adıdır. Yeni model eklemek
// için bkz. docs/MODEL_EKLEME.md ("Türbülans modeli" bölümü) ve docs/sablon/sablonTurbulansModeli.cpp.
//
// Çözücüye erişim: model, kurulduğu Solver'ın alanlarına (U, k, omega, mut, ...) ve ortak altyapısına (gradyanlar,
// solveTurbScalar, duvar fonksiyonları, paralel bağlam) S üzerinden erişir; bunlar solver.hpp'de "Model API"
// başlığı altındadır.
#pragma once

#include <cmath>

#include <vector>

#include "core/ModelRegistry.hpp"
#include "core/core.hpp"
#include "discretisation/fields/CellField.hpp"

namespace oscar {

class Solver;
class Mesh;
struct CaseSpec;

// Girdap viskozitesi modellerinde ortak sabit: C_μ = 0.09 (k-ω ailesinde β* ile aynı) ve C_μ^¼
namespace turbulenceConstants {
constexpr scalar Cmu = 0.09;
inline const scalar Cmu25 = std::pow(Cmu, 0.25);
}  // namespace turbulenceConstants

class TurbulenceModel {
public:
    using Args = ModelArgs<Solver&>;
    static const char* kindName() { return "Türbülans modeli"; }

    explicit TurbulenceModel(Solver& solver);
    virtual ~TurbulenceModel() = default;
    TurbulenceModel(const TurbulenceModel&) = delete;
    TurbulenceModel& operator=(const TurbulenceModel&) = delete;

    // kayıt adı (vakadaki physics.turbulence değeri)
    virtual const char* typeName() const = 0;

    // Başlangıç: çözücü k ve ω'yı giriş koşullarından doldurduktan sonra bir kez çağrılır; mut'u başlatır.
    virtual void initialise() = 0;

    // Bir iterasyon: model denklemlerini çöz, mut'u güncelle. (Sınır değerlerinin tazelenmesi ve mut halosu
    // çağıran Solver::turbulenceCorrect'tedir.)
    virtual void correct() = 0;

    // Duvar yüzleri: kb, omegab, mutb (duvar ν_t'si) ve yPlusb. Duvar dışı yüzler bu çağrıdan önce çözücü tarafından
    // doldurulmuştur (mutb = mut_P, yPlusb = 0).
    virtual void updateWallValues() = 0;

    // Duvarlarda ısıl duvar fonksiyonu kullanılsın mı? Duvara kadar çözümlü işlemde false.
    virtual bool thermalWallFunction() const { return true; }

    // Isıl duvar fonksiyonu: duvar ile duvar hücresi arasındaki efektif ısıl iletkenlik k_eff [W/m/K],
    // q_w = k_eff (T_w - T_P) / y. yStar = C_μ^¼ √k y / ν. Varsayılan: Jayatilleke T+ ile k_eff = k Pr y*/T+
    // (ısıl alt tabakada, y* <= y+_T: akışkan k'si).
    virtual scalar wallHeatConductivity(scalar yStar, scalar Pr) const;

    // Kayıt / restart (io/output/OscarH5): modelin çözücü alanları (k, ω, mut) dışında tuttuğu ve iterasyonlar arasında
    // taşıdığı ek alanlar (örn. k-ε'nin ε'si). Her alanın hücre ve fiziksel sınır değerleri adıyla kaydedilir ve
    // restart'ta geri yüklenir. Varsayılan: yok.
    virtual std::vector<CellField<scalar>*> restartFields() { return {}; }

protected:
    Solver& S;              // modelin bağlı olduğu çözücü (alanlar ve ortak altyapı)
    const Mesh& mesh;       // S.mesh()
    const CaseSpec& cs;     // vaka ayarları
};

}  // namespace oscar
