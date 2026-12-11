// OSCAR Private — hız sınır koşulu "slipVelocity": simetri düzlemi (symmetry). Yüz hızı hücre hızının teğetsel
// bileşenidir (normal bileşen sıfır): U_f = U_P - (U_P·n) n. Matris: a_P += D,  b_P += D U_f.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class SlipVelocity : public BoundaryCondition<Vec3> {
public:
    using BoundaryCondition<Vec3>::BoundaryCondition;
    const char* typeName() const override { return "slipVelocity"; }

    void initValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, scalar) const override {
        forFaces(ctx, [&](label f, size_t bf) { Ub[bf] = ctx.cellValue(f); });
    }

    void updateValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, std::vector<scalar>&) const override {
        forFaces(ctx, [&](label f, size_t bf) { Ub[bf] = tangential(ctx, f); });
    }

    void matrixCoeffs(const TransportBcContext<Vec3>& ctx, std::vector<BcMatrixCoeffs<Vec3>>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const Vec3 ub = tangential(ctx, f);
            const scalar D = ctx.gammaFluid(bf) * ctx.mesh.magSf[f] * ctx.mesh.deltaCoeff[f];
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = D;
            a[bf].source = D * ub;
        });
    }

private:
    static Vec3 tangential(const TransportBcContext<Vec3>& ctx, label f) {
        const Vec3 n = ctx.normal(f);
        const Vec3& u = ctx.cellValue(f);
        return u - dot(u, n) * n;
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<Vec3>, SlipVelocity, "slipVelocity")

}  // namespace oscar
