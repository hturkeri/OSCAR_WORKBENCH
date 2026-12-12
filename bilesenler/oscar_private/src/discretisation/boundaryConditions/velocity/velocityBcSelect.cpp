// OSCAR Private — hız sınır koşullarının seçimi (bkz. velocityBcSelect.hpp).
#include "discretisation/boundaryConditions/velocity/velocityBcSelect.hpp"

namespace oscar {

std::string velocityBcName(const BoundarySpec& spec) {
    if (!spec.velocityBc.empty()) return spec.velocityBc;
    switch (spec.flow) {
        case FlowBc::Wall: return "wallVelocity";
        case FlowBc::VelocityInlet: return "inflowVelocity";
        case FlowBc::MassFlowInlet: return "massFlowInflowVelocity";
        case FlowBc::Pressure: return "openingVelocity";
        case FlowBc::Symmetry: return "slipVelocity";
        case FlowBc::Empty: return "emptyPlane";
    }
    return "wallVelocity";
}

std::vector<std::unique_ptr<BoundaryCondition<Vec3>>> makeVelocityBcs(const Mesh& mesh,
                                                                      const std::vector<BoundarySpec>& specs,
                                                                      int nPatches) {
    return makeBoundaryConditions<Vec3>(mesh, specs, nPatches, velocityBcName, "velocity_bc");
}

}  // namespace oscar
