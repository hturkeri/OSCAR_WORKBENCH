// OSCAR Private — standart k-ε modeli (Launder & Spalding 1974), kayıt adı "k-epsilon".
//   ε kaynağı:  C_1ε (ε/k) G - C_2ε ε²/k        C_μ = 0.09, C_1ε = 1.44, C_2ε = 1.92, σ_k = 1.0, σ_ε = 1.3
// Ortak denklemler ve duvar işlemi: KEpsilonBase.
#include "models/turbulence/kEpsilon/KEpsilonBase.hpp"

namespace oscar {

class KEpsilon : public KEpsilonBase {
public:
    explicit KEpsilon(Solver& solver) : KEpsilonBase(solver) {
        sigmaK_ = 1.0;
        sigmaEps_ = 1.3;
    }
    const char* typeName() const override { return "k-epsilon"; }

protected:
    void epsilonSource(scalar G, scalar, scalar kk, scalar e, scalar, scalar& su, scalar& sp) const override {
        su = kC1 * (e / kk) * G;
        sp = kC2 * e / kk;   // C_2ε ε²/k örtük: batak katsayısı C_2ε ε/k
    }
    scalar cmu(const std::vector<Vec3> (&)[3], size_t, scalar, scalar) const override { return kCmu; }

private:
    static constexpr scalar kCmu = 0.09, kC1 = 1.44, kC2 = 1.92;
};

OSCAR_REGISTER_MODEL(TurbulenceModel, KEpsilon, "k-epsilon")

}  // namespace oscar
