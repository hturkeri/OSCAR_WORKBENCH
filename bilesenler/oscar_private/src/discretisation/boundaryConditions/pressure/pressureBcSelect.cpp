// OSCAR Private — basınç sınır koşullarının seçimi (bkz. pressureBcSelect.hpp).
#include "discretisation/boundaryConditions/pressure/pressureBcSelect.hpp"

namespace oscar {

std::string pressureBcName(const BoundarySpec& spec) {
    if (!spec.pressureBc.empty()) return spec.pressureBc;
    return spec.flow == FlowBc::Pressure ? "fixedPressure" : "extrapolatedPressure";
}

std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makePressureBcs(const Mesh& mesh,
                                                                        const std::vector<BoundarySpec>& specs,
                                                                        int nPatches) {
    return makeBoundaryConditions<scalar>(mesh, specs, nPatches, pressureBcName, "pressure_bc");
}

}  // namespace oscar
