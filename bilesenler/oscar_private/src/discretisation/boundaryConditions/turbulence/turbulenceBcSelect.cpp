// OSCAR Private — k ve ω sınır koşullarının seçimi (bkz. turbulenceBcSelect.hpp).
#include "discretisation/boundaryConditions/turbulence/turbulenceBcSelect.hpp"

namespace oscar {

namespace {
std::string defaultName(const BoundarySpec& spec, bool wallDirichlet) {
    switch (spec.flow) {
        case FlowBc::VelocityInlet:
        case FlowBc::MassFlowInlet: return "inflowTurbulence";
        case FlowBc::Pressure: return "backflowTurbulence";
        case FlowBc::Wall: return wallDirichlet ? "wallModelDirichlet" : "wallModelValue";
        case FlowBc::Symmetry:
        case FlowBc::Empty: return "extrapolatedTurbulence";
    }
    return "extrapolatedTurbulence";
}
}  // namespace

std::string kBcName(const BoundarySpec& spec) { return spec.kBc.empty() ? defaultName(spec, false) : spec.kBc; }

std::string omegaBcName(const BoundarySpec& spec, bool omegaWallResolved) {
    return spec.omegaBc.empty() ? defaultName(spec, omegaWallResolved) : spec.omegaBc;
}

std::string epsilonBcName(const BoundarySpec& spec) {
    return spec.epsilonBc.empty() ? defaultName(spec, false) : spec.epsilonBc;
}

std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makeKBcs(const Mesh& mesh, const std::vector<BoundarySpec>& specs,
                                                                 int nPatches) {
    return makeBoundaryConditions<scalar>(mesh, specs, nPatches, kBcName, "k_bc");
}

std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makeOmegaBcs(const Mesh& mesh,
                                                                     const std::vector<BoundarySpec>& specs,
                                                                     int nPatches, bool omegaWallResolved) {
    return makeBoundaryConditions<scalar>(
        mesh, specs, nPatches, [&](const BoundarySpec& s) { return omegaBcName(s, omegaWallResolved); }, "omega_bc");
}

std::vector<std::unique_ptr<BoundaryCondition<scalar>>> makeEpsilonBcs(const Mesh& mesh,
                                                                       const std::vector<BoundarySpec>& specs,
                                                                       int nPatches) {
    return makeBoundaryConditions<scalar>(mesh, specs, nPatches, epsilonBcName, "epsilon_bc");
}

}  // namespace oscar
