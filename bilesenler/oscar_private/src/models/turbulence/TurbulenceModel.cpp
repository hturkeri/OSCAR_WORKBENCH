// OSCAR Private — türbülans modeli taban sınıfı (bkz. TurbulenceModel.hpp).
#include "models/turbulence/TurbulenceModel.hpp"

#include "solvers/simple/solver.hpp"

namespace oscar {

TurbulenceModel::TurbulenceModel(Solver& solver) : S(solver), mesh(solver.mesh()), cs(solver.cs_) {}

scalar TurbulenceModel::wallHeatConductivity(scalar yStar, scalar Pr) const {
    const scalar tp = S.jayatillekeTplus(yStar, Pr);
    return tp > 0 && yStar > S.yPlusTherm_ ? cs.fluid.k * Pr * yStar / tp : cs.fluid.k;
}

}  // namespace oscar
