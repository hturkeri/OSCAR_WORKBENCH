// OSCAR Private — k / ω duvar sınır koşulları. Duvardaki yüz değerini TÜRBÜLANS MODELİ yazar (duvar fonksiyonu ya da
// duvara kadar çözümlü ω_w = 60ν/(β1 y²)); bu koşullar yalnız matris katkısını belirler:
//   "wallModelValue"     : sıfır gradyan (matrise katkı yok). k her zaman; ω duvar fonksiyonu kipinde.
//   "wallModelDirichlet" : model değeri Dirichlet olarak: a_P += D, b_P += D x_duvar. ω, omega_wall = menter kipinde.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class WallModelValue : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "wallModelValue"; }
    // yüz değerini türbülans modeli yazar
    void updateValues(const TransportBcContext<scalar>&, std::vector<scalar>&, std::vector<scalar>&) const override {}
};

class WallModelDirichlet : public WallModelValue {
public:
    using WallModelValue::WallModelValue;
    const char* typeName() const override { return "wallModelDirichlet"; }

    void matrixCoeffs(const TransportBcContext<scalar>& ctx, std::vector<BcMatrixCoeffs<scalar>>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar D = ctx.gammaFace(f) * ctx.mesh.magSf[f] * ctx.mesh.deltaCoeff[f];
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = D;
            a[bf].source = D * ctx.faceValue(bf);
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, WallModelValue, "wallModelValue")
OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, WallModelDirichlet, "wallModelDirichlet")

}  // namespace oscar
