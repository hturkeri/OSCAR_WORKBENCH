// OSCAR Private — sıcaklık sınır koşullarının vaka dosyasından seçimi.
#pragma once

#include <memory>
#include <string>
#include <vector>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

// Yamanın sıcaklık sınır koşulu adı: spec.temperatureBc verilmişse odur; yoksa tip ve 'thermal'den:
//   velocity-inlet, mass-flow-inlet -> inflowTemperature      pressure (çıkış/açıklık) -> backflowTemperature
//   wall + adiabatic -> zeroFlux     wall + temperature -> fixedWallTemperature
//   wall + heat-flux -> wallHeatFlux wall + convection  -> wallConvection          symmetry, empty -> zeroFlux
std::string temperatureBcName(const BoundarySpec& spec);

// İlk nPatches yamanın (fiziksel yamalar) sıcaklık sınır koşullarını kurar. Bilinmeyen ad -> Error.
std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makeTemperatureBcs(const Mesh& mesh,
                                                                           const std::vector<BoundarySpec>& specs,
                                                                           int nPatches);

}  // namespace oscar
