// OSCAR Private — realizable k-ε modeli (Shih, Liou, Shabbir, Yang & Zhu 1995), kayıt adı "realizable-k-epsilon".
//
//   ε kaynağı:  C_1 S ε - C_2 ε² / (k + √(ν ε)),   S = √(2 S_ij S_ij),  C_1 = max(0.43, η/(η+5)),  η = S k/ε
//   C_μ = 1 / (A_0 + A_s k U*/ε),   U* = √(S_ij S_ij + Ω_ij Ω_ij)   (durağan çerçeve)
//   A_0 = 4.04,  A_s = √6 cos φ,  φ = ⅓ arccos(√6 W),  W = S_ij S_jk S_ki / S̃³,  S̃ = √(S_ij S_ij)
//   C_2 = 1.9,  σ_k = 1.0,  σ_ε = 1.2
// C_μ'nün şekil değiştirmeyle azalması normal gerilmelerin pozitif kalmasını (realizability) sağlar; ε denklemi
// spektral enerji akışından türetildiği için yuvarlak jet yayılımı ve ayrılmalı akışlarda standart k-ε'den iyidir.
// Ortak denklemler ve duvar işlemi: KEpsilonBase.
#include <algorithm>
#include <cmath>

#include "models/turbulence/kEpsilon/KEpsilonBase.hpp"

namespace oscar {

class RealizableKEpsilon : public KEpsilonBase {
public:
    explicit RealizableKEpsilon(Solver& solver) : KEpsilonBase(solver) {
        sigmaK_ = 1.0;
        sigmaEps_ = 1.2;
    }
    const char* typeName() const override { return "realizable-k-epsilon"; }

protected:
    void epsilonSource(scalar, scalar S2, scalar kk, scalar e, scalar nu, scalar& su, scalar& sp) const override {
        const scalar Smag = std::sqrt(S2);
        const scalar eta = Smag * kk / e;
        const scalar C1 = std::max(0.43, eta / (eta + 5.0));
        su = C1 * Smag * e;
        sp = kC2 * e / (kk + std::sqrt(nu * e));   // C_2 ε²/(k + √(νε)) örtük
    }

    scalar cmu(const std::vector<Vec3> (&gU)[3], size_t c, scalar kk, scalar e) const override {
        scalar Sij[3][3], ss = 0, oo = 0;
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j) {
                Sij[i][j] = 0.5 * (gU[i][c][j] + gU[j][c][i]);
                const scalar oij = 0.5 * (gU[i][c][j] - gU[j][c][i]);
                ss += Sij[i][j] * Sij[i][j];
                oo += oij * oij;
            }
        scalar W = 0;
        const scalar St = std::sqrt(ss);
        if (St > 1e-300) {
            scalar sss = 0;   // S_ij S_jk S_ki
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j)
                    for (int l = 0; l < 3; ++l) sss += Sij[i][j] * Sij[j][l] * Sij[l][i];
            W = sss / (St * St * St);
        }
        const scalar s6 = std::sqrt(6.0);
        W = std::min(std::max(s6 * W, -1.0), 1.0);
        const scalar phi = std::acos(W) / 3.0;
        const scalar As = s6 * std::cos(phi);
        const scalar Ustar = std::sqrt(ss + oo);
        return 1.0 / (kA0 + As * kk * Ustar / e);
    }

private:
    static constexpr scalar kA0 = 4.04, kC2 = 1.9;
};

OSCAR_REGISTER_MODEL(TurbulenceModel, RealizableKEpsilon, "realizable-k-epsilon")

}  // namespace oscar
