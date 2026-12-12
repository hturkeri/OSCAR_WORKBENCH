// OSCAR Private — hız sınır koşullarının vaka dosyasından seçimi.
#pragma once

#include <memory>
#include <string>
#include <vector>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

// Yamanın hız sınır koşulu adı: spec.velocityBc verilmişse odur; yoksa tipten:
//   wall -> wallVelocity    velocity-inlet -> inflowVelocity    mass-flow-inlet -> massFlowInflowVelocity
//   basınç sınırı (outlet / opening) -> openingVelocity    symmetry -> slipVelocity    empty -> emptyPlane
std::string velocityBcName(const BoundarySpec& spec);

// İlk nPatches yamanın (fiziksel yamalar) hız sınır koşullarını kurar. Bilinmeyen ad -> Error.
std::vector<std::unique_ptr<BoundaryCondition<Vec3>>> makeVelocityBcs(const Mesh& mesh,
                                                                      const std::vector<BoundarySpec>& specs,
                                                                      int nPatches);

}  // namespace oscar
