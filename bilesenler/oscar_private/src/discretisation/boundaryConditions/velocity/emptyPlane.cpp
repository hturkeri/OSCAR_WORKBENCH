// OSCAR Private — hız sınır koşulu "emptyPlane": 2B çözümde çözülmeyen yön (empty yamalar). Yüz hızı hücre hızıdır,
// matrise katkı yoktur.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class EmptyPlane : public BoundaryCondition<Vec3> {
public:
    using BoundaryCondition<Vec3>::BoundaryCondition;
    const char* typeName() const override { return "emptyPlane"; }

    void initValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, scalar) const override {
        forFaces(ctx, [&](label f, size_t bf) { Ub[bf] = ctx.cellValue(f); });
    }

    void updateValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, std::vector<scalar>&) const override {
        forFaces(ctx, [&](label f, size_t bf) { Ub[bf] = ctx.cellValue(f); });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<Vec3>, EmptyPlane, "emptyPlane")

}  // namespace oscar
