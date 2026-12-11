// OSCAR Private — türbülans modeli taban sınıfı (bkz. TurbulenceModel.hpp).
#include "turbulence/TurbulenceModel.hpp"

#include "solver.hpp"

namespace oscar {

TurbulenceModel::TurbulenceModel(Solver& solver) : S(solver), mesh(solver.mesh()), cs(solver.cs_) {}

}  // namespace oscar
