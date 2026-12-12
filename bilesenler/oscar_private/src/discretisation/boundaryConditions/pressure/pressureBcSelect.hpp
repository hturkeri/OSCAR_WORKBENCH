// OSCAR Private — basınç sınır koşullarının vaka dosyasından seçimi.
#pragma once

#include <memory>
#include <string>
#include <vector>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

// Yamanın basınç sınır koşulu adı: spec.pressureBc verilmişse odur; yoksa basınç sınırı (outlet / opening) ->
// fixedPressure, diğerleri -> extrapolatedPressure.
std::string pressureBcName(const BoundarySpec& spec);

// İlk nPatches yamanın (fiziksel yamalar) basınç sınır koşullarını kurar. Bilinmeyen ad -> Error.
std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makePressureBcs(const Mesh& mesh,
                                                                        const std::vector<BoundarySpec>& specs,
                                                                        int nPatches);

}  // namespace oscar
