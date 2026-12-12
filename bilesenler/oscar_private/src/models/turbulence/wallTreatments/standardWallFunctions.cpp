// OSCAR Private — duvar işlemi "standard-wall-functions": standart duvar fonksiyonları (Launder & Spalding 1974).
//
//   duvar yüzü ν_t:   ν_t,w = ν (y*/u+ - 1), u+(y*) çözücünün duvar yasasından (turbulence.wall_function:
//                     spalding (varsayılan, tüm y*'da sürekli) | standard (y* <= y+_lam laminer, üstü log-yasası))
//   duvar hücresi ε:  ε_P = max(C_μ^¾ k_P^{3/2} / (κ y), 2 ν k_P / y²)   (denge varsayımı; viskoz alt tabakada duvar
//                     limiti 2νk/y² büyüktür; ε denklemi bu hücrede çözülmez)
//   duvar hücresi G:  G_P = τ_w C_μ^¼ k_P^½ / (ρ κ y)
// Duvar hücresi log bölgesinde olmalıdır (y* ~ 30-300); daha ince ağlarda enhanced-wall-treatment önerilir.
#include <algorithm>
#include <cmath>

#include "solvers/simple/solver.hpp"
#include "models/turbulence/TurbulenceModel.hpp"
#include "models/turbulence/wallTreatments/WallTreatment.hpp"

namespace oscar {

class StandardWallFunctions : public WallTreatment {
public:
    using WallTreatment::WallTreatment;
    const char* typeName() const override { return "standard-wall-functions"; }

    scalar uPlus(scalar yStar) const override { return S.wallFunctionUplus(yStar); }

    scalar productionFactor(scalar yStar) const override { return 1.0 / (S.wfKappa_ * yStar); }

    void constrainEpsilon(const std::vector<scalar>& k, std::vector<char>& fixed,
                          std::vector<scalar>& val) const override {
        const label nI = mesh.nInternalFaces();
        const scalar Cmu75 = std::pow(turbulenceConstants::Cmu, 0.75), nu = cs.fluid.mu / cs.fluid.rho;
        for (label f = nI; f < S.nPhys_; ++f) {
            if (cs.boundaries[size_t(S.faceBc_[size_t(f - nI)])].flow != FlowBc::Wall) continue;
            const size_t c = size_t(mesh.owner[f]);
            const scalar kk = std::max(k[c], 0.0), y = mesh.wallDist[f];
            if (!fixed[c]) { fixed[c] = 1; val[c] = 0; }
            // log bölgesi değeri; duvara çok yakın (y* < ~2.7) viskoz sınır değeri 2 ν k / y² daha büyüktür ve alınır
            // (düşük türbülanslı bölgelerde duvar hücresinde k'nin yapay birikmesini önler)
            val[c] += std::max(Cmu75 * kk * std::sqrt(kk) / (S.wfKappa_ * y), 2.0 * nu * kk / (y * y)) / wallCount_[c];
        }
    }
};

OSCAR_REGISTER_MODEL(WallTreatment, StandardWallFunctions, "standard-wall-functions")

}  // namespace oscar
