// OSCAR Private — hız sınır koşulu "wallVelocity": kaymaz duvar (wall). Duvar hızı (wall_velocity) verilirse yalnız
// teğetsel bileşeni alınır (hareketli duvar). Matris: yayınım D = (μ + μ_t)|S|/(n·d) ile Dirichlet:
//   a_P += D,  b_P += D U_duvar.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class WallVelocity : public BoundaryCondition<Vec3> {
public:
    using BoundaryCondition<Vec3>::BoundaryCondition;
    const char* typeName() const override { return "wallVelocity"; }

    void initValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, scalar) const override {
        const Vec3& uw = spec_.wallVelocity;
        forFaces(ctx, [&](label f, size_t bf) {
            const Vec3 n = ctx.normal(f);
            Ub[bf] = uw - dot(uw, n) * n;
        });
    }

    // duvar hızı sabittir: güncellenecek bir şey yok
    void updateValues(const TransportBcContext<Vec3>&, std::vector<Vec3>&, std::vector<scalar>&) const override {}

    void matrixCoeffs(const TransportBcContext<Vec3>& ctx, std::vector<BcMatrixCoeffs<Vec3>>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar D = ctx.gammaFluid(bf) * ctx.mesh.magSf[f] * ctx.mesh.deltaCoeff[f];
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = D;
            a[bf].source = D * ctx.faceValue(bf);
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<Vec3>, WallVelocity, "wallVelocity")

}  // namespace oscar
