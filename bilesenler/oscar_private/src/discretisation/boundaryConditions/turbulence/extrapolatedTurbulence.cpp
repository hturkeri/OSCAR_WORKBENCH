// OSCAR Private — k / ω sınır koşulu "extrapolatedTurbulence": simetri ve empty. Yüz değeri hücre değeri, matrise
// katkı yok (sıfır gradyan).
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class ExtrapolatedTurbulence : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "extrapolatedTurbulence"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& xb,
                      std::vector<scalar>&) const override {
        forFaces(ctx, [&](label f, size_t bf) { xb[bf] = ctx.cellValue(f); });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, ExtrapolatedTurbulence, "extrapolatedTurbulence")

}  // namespace oscar
