// OSCAR Private — duvar işlemi arayüzü (ε tabanlı modeller için: standart k-ε, realizable k-ε, ...).
//
// Duvar işlemi, türbülans modelinin duvara yakın bölgede ne yapacağını söyler:
//   * duvar yasası u+(y*): duvar yüzünün türbülans viskozitesi ν_t,w = ν (y*/u+ - 1) (duvar kayma gerilmesi buradan),
//   * duvar hücresinin k üretimi G_P (duvar yasasının eğimiyle),
//   * ε'nin cebirsel verildiği hücreler (duvar hücreleri ya da iki katmanlı bölge),
//   * isteğe bağlı: iki katmanlı bölgede ν_t harmanı, ısıl duvar fonksiyonu.
// y* = C_μ^¼ √k_P y / ν (k tabanlı duvar birimi; ayrılma ve yeniden tutunma noktalarında da tanımlı).
//
// Adla kayıtlıdır: vakada turbulence.wall_treatment (varsayılan "standard-wall-functions"; ayrıca
// "enhanced-wall-treatment"). Yeni duvar işlemi eklemek için bu sınıftan türetip OSCAR_REGISTER_MODEL(WallTreatment, ...)
// yazmak yeterlidir.
#pragma once

#include <vector>

#include "core/ModelRegistry.hpp"
#include "core/core.hpp"

namespace oscar {

class Solver;
class Mesh;
struct CaseSpec;

class WallTreatment {
public:
    using Args = ModelArgs<Solver&>;
    static const char* kindName() { return "Duvar işlemi"; }

    explicit WallTreatment(Solver& solver);
    virtual ~WallTreatment() = default;
    WallTreatment(const WallTreatment&) = delete;
    WallTreatment& operator=(const WallTreatment&) = delete;

    virtual const char* typeName() const = 0;

    // Duvar yasası u+(y*) (duvar yüzü ν_t'si için)
    virtual scalar uPlus(scalar yStar) const = 0;

    // Duvar hücresi üretimi için çarpan f(y*): G_P = (τ_w/ρ) (u*²/ν) f(y*), u* = C_μ^¼ √k_P.
    // Log bölgesinde f = du+/dy+ = 1/(κ y*) (G_P = (τ_w/ρ) u*/(κ y)).
    virtual scalar productionFactor(scalar yStar) const = 0;

    // ε'nin cebirsel verildiği hücreler: fixed[c] = 1 ve val[c] = ε_c (diğer hücrelere dokunmaz; diziler nCells boyutlu,
    // sıfırlanmış gelir)
    virtual void constrainEpsilon(const std::vector<scalar>& k, std::vector<char>& fixed,
                                  std::vector<scalar>& val) const = 0;

    // Duvara yakın bölgede ε denklemine ek kaynak (varsayılan: yok). aP: hücrenin taşınım + yayınım + batak köşegen
    // katsayısı tahmini [kg/s]; su, sp ε denkleminin (ρV ile çarpılmış) kaynakları, bu çağrı üzerlerine ekler.
    // Kullanım: ε'yi cebirsel bir değere doğru düzgün harmanlamak, W = aP (1-λ)/λ ile
    // ε ≈ λ ε_denklem + (1-λ) ε_cebirsel.
    virtual void epsilonNearWallSource(const std::vector<scalar>& /*k*/, const std::vector<scalar>& /*aP*/,
                                       std::vector<scalar>& /*su*/, std::vector<scalar>& /*sp*/) const {}

    // İki katmanlı bölgede mut harmanı (varsayılan: yok)
    virtual void blendViscosity(const std::vector<scalar>& /*k*/, std::vector<scalar>& /*mut*/) const {}

    // Isıl duvar fonksiyonu k_eff [W/m/K] (varsayılan: Jayatilleke, bkz. TurbulenceModel::wallHeatConductivity)
    virtual scalar heatConductivity(scalar yStar, scalar Pr) const;

    // Duvar hücrelerinin üretimini G'ye yazar (birden çok duvar yüzü olan hücrede yüz ortalaması). mutb: duvar ν_t'si
    // (ρ ν_t,w), U/Ub: hız. Ortak yardımcı; productionFactor'ı kullanır.
    void wallCellProduction(const std::vector<scalar>& k, std::vector<scalar>& G) const;

protected:
    Solver& S;
    const Mesh& mesh;
    const CaseSpec& cs;
    // duvar hücreleri: wallCount[c] = hücrenin duvar yüzü sayısı (0: duvar hücresi değil)
    std::vector<scalar> wallCount_;
};

}  // namespace oscar
