// OSCAR Private — sıcaklık sınır koşulu "zeroFlux": sınırdan ısı geçmez (yalıtılmış duvar, simetri, empty).
//   Yüz değeri = komşu hücre değeri, ısı akısı = 0, matrise katkı yok.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class ZeroFlux : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "zeroFlux"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& Tb,
                      std::vector<scalar>& q) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            Tb[bf] = ctx.cellValues[ctx.mesh.owner[f]];
            q[bf] = 0;
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, ZeroFlux, "zeroFlux")

}  // namespace oscar
