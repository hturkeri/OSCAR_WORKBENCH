// OSCAR Private — sıcaklık sınır koşullarının seçimi (bkz. temperatureBcSelect.hpp).
#include "discretisation/boundaryConditions/temperature/temperatureBcSelect.hpp"

namespace oscar {

std::string temperatureBcName(const BoundarySpec& spec) {
    if (!spec.temperatureBc.empty()) return spec.temperatureBc;
    switch (spec.flow) {
        case FlowBc::VelocityInlet:
        case FlowBc::MassFlowInlet: return "inflowTemperature";
        case FlowBc::Pressure: return "backflowTemperature";
        case FlowBc::Wall:
            switch (spec.thermal) {
                case ThermalBc::Adiabatic: return "zeroFlux";
                case ThermalBc::FixedTemperature: return "fixedWallTemperature";
                case ThermalBc::HeatFlux: return "wallHeatFlux";
                case ThermalBc::Convection: return "wallConvection";
            }
            return "zeroFlux";
        case FlowBc::Symmetry:
        case FlowBc::Empty: return "zeroFlux";
    }
    return "zeroFlux";
}

std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makeTemperatureBcs(const Mesh& mesh,
                                                                           const std::vector<BoundarySpec>& specs,
                                                                           int nPatches) {
    return makeBoundaryConditions<scalar>(mesh, specs, nPatches, temperatureBcName, "temperature_bc");
}

}  // namespace oscar
