// OSCAR Private — basınç sınır koşulu "extrapolatedPressure": yüz basıncı sınır hücresinin basıncıdır (sıfır normal
// gradyan). Duvar, giriş, simetri ve empty yamalarında kullanılır; basınç denklemine Dirichlet katkısı yoktur.
#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class ExtrapolatedPressure : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "extrapolatedPressure"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& pb,
                      std::vector<scalar>&) const override {
        forFaces(ctx, [&](label f, size_t bf) { pb[bf] = ctx.cellValue(f); });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, ExtrapolatedPressure, "extrapolatedPressure")

}  // namespace oscar
