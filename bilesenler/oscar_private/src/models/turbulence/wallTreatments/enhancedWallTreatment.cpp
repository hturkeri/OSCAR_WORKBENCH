// OSCAR Private — duvar işlemi "enhanced-wall-treatment": iki katmanlı model + harmanlanmış duvar yasası.
// Ağın duvar hücresi y+ ~ 1 iken duvara kadar çözümlü, y+ ~ 30+ iken duvar fonksiyonu gibi davranır.
//
// Kaynaklar (denklemler yayımlanmış makalelerden yazılmıştır):
//   Wolfshtein (1969) tek denklemli yakın-duvar modeli; Chen & Patel (1988) iki katmanlı yaklaşım;
//   Jongen (1998) iki katman arasında düzgün harman; Kader (1981) viskoz alt tabaka - log bölgesi harmanı.
//
// Türbülans Reynolds sayısı  Re_y = ρ y √k / μ  (y: hücre merkezinin en yakın duvara uzaklığı).
//   İç katmanda ε cebirsel, ε_2k = k^{3/2} / l_ε,   l_ε = y C_l (1 - exp(-Re_y / A_ε)).
//   Duvar hücrelerinde ε = ε_2k (sabit); diğer hücrelerde ε denklemi, ε_2k'ya doğru W = a_P (1-λ)/λ ağırlıklı bir
//   kaynakla harmanlanır: ε ≈ λ ε_denklem + (1-λ) ε_2k (Re_y << Re_y*: ε_2k, Re_y >> Re_y*: denklem). Sert
//   Re_y < Re_y* anahtarı yerine düzgün harman; anahtar sınırındaki hücrelerin iterasyonlar arasında gidip gelmesini önler.
//   Viskozite: dış katman ν_t'si ile iç katmanınki harmanlanır,
//       μ_t = λ μ_t,model + (1 - λ) ρ C_μ l_μ √k,   l_μ = y C_l (1 - exp(-Re_y / A_μ))
//       λ = ½ [1 + tanh((Re_y - Re_y*) / A)],   A = ΔRe_y / artanh(0.98),   ΔRe_y = 0.1 Re_y*
//   C_l = κ C_μ^{-3/4},  A_μ = 70,  A_ε = 2 C_l.
// Duvar yasası (duvar yüzü ν_t'si ve duvar hücresi üretimi):
//       u+ = e^Γ y+ + e^{1/Γ} ln(E y+)/κ,   Γ = -a y+⁴ / (1 + b y+),   a = 0.01, b = 5
// Duvar hücresi üretimi türbülans kayma gerilmesi payıyla: τ_t+ = 1 - du+/dy+  ->  f(y*) = s (1 - s), s = du+/dy+.
// Isıl: T+ = e^Γt Pr y+ + e^{1/Γt} Pr_t (ln(E y+)/κ + P),  Γt = -a (Pr y+)⁴ / (1 + b Pr³ y+)  (P: Jayatilleke).
#include <algorithm>
#include <cmath>

#include "solvers/simple/solver.hpp"
#include "models/turbulence/TurbulenceModel.hpp"
#include "models/turbulence/wallTreatments/WallTreatment.hpp"

namespace oscar {

class EnhancedWallTreatment : public WallTreatment {
public:
    explicit EnhancedWallTreatment(Solver& solver) : WallTreatment(solver) {
        Cl_ = S.wfKappa_ * std::pow(turbulenceConstants::Cmu, -0.75);
        Aeps_ = 2.0 * Cl_;
        Ablend_ = (0.1 * kReyStar) / std::atanh(0.98);
    }
    const char* typeName() const override { return "enhanced-wall-treatment"; }

    scalar uPlus(scalar yStar) const override {
        scalar s;
        return kader(yStar, s);
    }

    scalar productionFactor(scalar yStar) const override {
        scalar s;
        kader(yStar, s);
        s = std::min(std::max(s, 0.0), 1.0);
        return s * (1.0 - s);
    }

    void constrainEpsilon(const std::vector<scalar>& k, std::vector<char>& fixed,
                          std::vector<scalar>& val) const override {
        for (label c = 0; c < mesh.nCells; ++c) {
            const size_t i = size_t(c);
            if (wallCount_[i] == 0) continue;
            fixed[i] = 1;
            val[i] = epsilonTwoLayer(k[i], S.yWall[i]);
        }
    }

    void epsilonNearWallSource(const std::vector<scalar>& k, const std::vector<scalar>& aP, std::vector<scalar>& su,
                               std::vector<scalar>& sp) const override {
        for (label c = 0; c < mesh.nCells; ++c) {
            const size_t i = size_t(c);
            if (wallCount_[i] != 0) continue;
            const scalar lambda = blendFactor(k[i], S.yWall[i]);
            if (lambda >= 1.0) continue;
            const scalar W = aP[i] * std::min((1.0 - lambda) / std::max(lambda, 1e-300), 1e8);
            su[i] += W * epsilonTwoLayer(k[i], S.yWall[i]);
            sp[i] += W;
        }
    }

    void blendViscosity(const std::vector<scalar>& k, std::vector<scalar>& mut) const override {
        const scalar rho = cs.fluid.rho, mu = cs.fluid.mu;
        for (label c = 0; c < mesh.nCells; ++c) {
            const size_t i = size_t(c);
            const scalar kk = std::max(k[i], 0.0), y = S.yWall[i];
            const scalar lambda = blendFactor(kk, y);
            if (lambda >= 1.0) continue;
            const scalar Rey = rho * y * std::sqrt(kk) / mu;
            const scalar lmu = y * Cl_ * (1.0 - std::exp(-Rey / kAmu));
            mut[i] = lambda * mut[i] + (1.0 - lambda) * rho * turbulenceConstants::Cmu * lmu * std::sqrt(kk);
        }
    }

    scalar heatConductivity(scalar yStar, scalar Pr) const override {
        if (yStar <= 1e-10) return cs.fluid.k;
        const scalar py = Pr * yStar;
        const scalar g = -kA * py * py * py * py / (1.0 + kB * Pr * Pr * Pr * yStar);
        const scalar turb = cs.turb.prt * (std::log(S.wfE_ * yStar) / S.wfKappa_ + S.jayP_);
        const scalar tp = std::exp(g) * py + std::exp(1.0 / g) * turb;
        return tp > 0 ? cs.fluid.k * Pr * yStar / tp : cs.fluid.k;
    }

private:
    static constexpr scalar kReyStar = 200.0, kAmu = 70.0, kA = 0.01, kB = 5.0;
    scalar Cl_ = 2.495, Aeps_ = 4.99, Ablend_ = 8.7;

    // λ(Re_y): iç katman 0, dış katman 1
    scalar blendFactor(scalar k, scalar y) const {
        const scalar Rey = cs.fluid.rho * y * std::sqrt(std::max(k, 0.0)) / cs.fluid.mu;
        return 0.5 * (1.0 + std::tanh((Rey - kReyStar) / Ablend_));
    }
    // iki katmanlı ε: k^{3/2} / l_ε
    scalar epsilonTwoLayer(scalar k, scalar y) const {
        const scalar kk = std::max(k, 1e-15);
        const scalar Rey = cs.fluid.rho * y * std::sqrt(kk) / cs.fluid.mu;
        const scalar le = y * Cl_ * (1.0 - std::exp(-Rey / Aeps_));
        return kk * std::sqrt(kk) / std::max(le, 1e-300);
    }

    // Kader harmanı: u+(y) ve s = du+/dy+
    scalar kader(scalar y, scalar& s) const {
        if (y <= 1e-10) { s = 1.0; return y; }
        const scalar kappa = S.wfKappa_;
        const scalar den = 1.0 + kB * y;
        const scalar g = -kA * y * y * y * y / den;
        const scalar dg = -kA * y * y * y * (4.0 + 3.0 * kB * y) / (den * den);
        const scalar eg = std::exp(g), eig = std::exp(1.0 / g);
        const scalar L = std::log(S.wfE_ * y) / kappa;
        s = eg * (1.0 + y * dg) + eig * (-dg / (g * g) * L + 1.0 / (kappa * y));
        return eg * y + eig * L;
    }
};

OSCAR_REGISTER_MODEL(WallTreatment, EnhancedWallTreatment, "enhanced-wall-treatment")

}  // namespace oscar
