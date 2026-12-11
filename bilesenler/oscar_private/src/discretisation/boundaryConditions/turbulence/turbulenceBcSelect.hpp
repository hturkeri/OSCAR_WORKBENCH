// OSCAR Private — k ve ω sınır koşullarının vaka dosyasından seçimi.
#pragma once

#include <memory>
#include <string>
#include <vector>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

// k: spec.kBc ya da tipten: giriş -> inflowTurbulence, basınç -> backflowTurbulence, duvar -> wallModelValue,
//    simetri / empty -> extrapolatedTurbulence.
std::string kBcName(const BoundarySpec& spec);
// ω: spec.omegaBc ya da k ile aynı; yalnız duvarda omegaWallResolved (turbulence.omega_wall = menter) ise
//    wallModelDirichlet.
std::string omegaBcName(const BoundarySpec& spec, bool omegaWallResolved);

// ε (k-ε ailesi): spec.epsilonBc ya da k ile aynı varsayılanlar (duvarda wallModelValue: değeri duvar işlemi yazar).
std::string epsilonBcName(const BoundarySpec& spec);

std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makeKBcs(const Mesh& mesh, const std::vector<BoundarySpec>& specs,
                                                                 int nPatches);
std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makeOmegaBcs(const Mesh& mesh,
                                                                     const std::vector<BoundarySpec>& specs,
                                                                     int nPatches, bool omegaWallResolved);
std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makeEpsilonBcs(const Mesh& mesh,
                                                                       const std::vector<BoundarySpec>& specs,
                                                                       int nPatches);

}  // namespace oscar
