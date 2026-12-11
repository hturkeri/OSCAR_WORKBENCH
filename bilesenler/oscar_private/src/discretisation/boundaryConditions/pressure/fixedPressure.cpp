// OSCAR Private — basınç sınır koşulu "fixedPressure": sabit (gösterge) basınç (pressure-outlet, pressure-inlet,
// opening). Yüz değeri spec.pressure [Pa]. Basınç denklemi bu yüzde Dirichlet katkısı alır (fixesValue).
#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class FixedPressure : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "fixedPressure"; }
    bool fixesValue() const override { return true; }

    void initValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& pb, scalar) const override {
        forFaces(ctx, [&](label, size_t bf) { pb[bf] = spec_.pressure; });
    }

    // basınç sabittir
    void updateValues(const TransportBcContext<scalar>&, std::vector<scalar>&, std::vector<scalar>&) const override {}
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, FixedPressure, "fixedPressure")

}  // namespace oscar
