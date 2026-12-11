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
    std::vector<std::unique_ptr<BoundaryCondition<scalar>>> bcs;
    for (int p = 0; p < nPatches; ++p) {
        const BoundarySpec& spec = specs[static_cast<size_t>(p)];
        const std::string name = temperatureBcName(spec);
        try {
            bcs.push_back(ModelRegistry<BoundaryCondition<scalar>>::create(name, mesh.patches[static_cast<size_t>(p)], spec));
        } catch (const Error& e) {
            throw Error("sınır '" + spec.name + "' (temperature_bc): " + e.what());
        }
    }
    return bcs;
}

}  // namespace oscar
