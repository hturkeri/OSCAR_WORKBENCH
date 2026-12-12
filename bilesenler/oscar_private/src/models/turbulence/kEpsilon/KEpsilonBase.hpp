// OSCAR Private — k-ε model ailesinin ortak gövdesi (standart k-ε, realizable k-ε).
//
//   ∂(ρk)/∂t + ∇·(ρUk) = ∇·[(μ + μ_t/σ_k)∇k] + G - ρε
//   ∂(ρε)/∂t + ∇·(ρUε) = ∇·[(μ + μ_t/σ_ε)∇ε] + (model kaynağı)          μ_t = ρ C_μ k² / ε
//   G = μ_t (2 S_ij S_ij - ⅔ (∇·U)²),  isteğe bağlı sınırlayıcı G <= 10 ρ ε (turbulence.production_limiter, varsayılan açık)
// Türetilen sınıf σ_k, σ_ε'yi (kurucuda), ε kaynağını ve C_μ'yü verir. Duvara yakın bölge adla seçilen duvar işlemindedir
// (turbulence.wall_treatment; bkz. turbulence/wallTreatments/).
//
// Alanlar: k çözücünün KField'idir; ε bu modelin kendi alanıdır (CellField "epsilon", sınır koşulları epsilon_bc ya da
// k ile aynı varsayılanlar). Giriş / geri akış ε değerleri, çözücünün k ve ω giriş değerlerinden ε = C_μ k ω ile
// türetilir (uzunluk ölçeğinden: ε = C_μ^¾ k^{3/2}/L; viskozite oranından: ε = C_μ ρ k²/(μ r) — ikisi de bilinen
// k-ε giriş formülleridir). Çıktı için ω = ε / (C_μ k) her iterasyonda yazılır; ε kalıntısı "omega" sütunundadır.
#pragma once

#include <memory>
#include <vector>

#include "discretisation/fields/CellField.hpp"
#include "models/turbulence/TurbulenceModel.hpp"
#include "models/turbulence/wallTreatments/WallTreatment.hpp"

namespace oscar {

class KEpsilonBase : public TurbulenceModel {
public:
    explicit KEpsilonBase(Solver& solver);

    void initialise() override;
    void correct() override;
    void updateWallValues() override;
    scalar wallHeatConductivity(scalar yStar, scalar Pr) const override;

    const CellField<scalar>& epsilon() const { return eps_; }
    std::vector<CellField<scalar>*> restartFields() override { return {&eps_}; }

protected:
    // Hücre başına ε kaynağı (ρ V ile çarpılmadan): su (açık) ve sp (örtük batak, ≥ 0).
    // G: k üretimi / ρ [m²/s³], S2 = 2 S_ij S_ij, kk = max(k, kMin), e = max(ε, εMin), nu: kinematik viskozite.
    virtual void epsilonSource(scalar G, scalar S2, scalar kk, scalar e, scalar nu, scalar& su, scalar& sp) const = 0;
    // Hücre başına C_μ (gU[i][c] = ∇U_i)
    virtual scalar cmu(const std::vector<Vec3> (&gU)[3], size_t c, scalar kk, scalar e) const = 0;

    scalar sigmaK_ = 1.0, sigmaEps_ = 1.3;
    static constexpr scalar kKMin = 1e-15, kEpsMin = 1e-15;
    static constexpr scalar kProdLimit = 10.0;   // üretim sınırlayıcısı katsayısı

private:
    void correctWallStrain(std::vector<Vec3> (&gU)[3]) const;
    CellField<scalar> eps_{"epsilon"};
    std::vector<scalar> epsIn_, epsBack_, haloEps_;
    std::unique_ptr<WallTreatment> wall_;
};

}  // namespace oscar
