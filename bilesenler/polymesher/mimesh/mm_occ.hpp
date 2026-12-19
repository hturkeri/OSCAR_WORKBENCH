// mimesh/mm_occ.hpp - OCCT geometri cekirdeginin (mm_dualgeom.hpp) polyMesher'a acilan yuzu (yalniz PM_OCCT ile).
// OCCT basliklari ayri derleme biriminde kalir (mimesh/mm_occ.cpp): <unistd.h> R_OK gibi makrolar polyMesher'in
// adlarini bozmasin. Derleme: polyMesher.cpp ile birlikte mimesh/mm_occ.cpp ve OCCT kitapliklari (DERLEME.txt).
#pragma once
#include "mm_hybrid.hpp"

namespace pm { namespace mimesh {
struct OccGeomHandle
{
    kern::Geom* geom = nullptr;       // queries in OCCT, the Gmsh model kept in step
    ModelListener* listener = nullptr; // register with HybridSession::listen
};
OccGeomHandle makeOccGeom(kern::Session& session, kern::Geom& gmshGeom);
// the Gmsh-free kernel of 'mesher mimesh' (mm_pure.hpp): all four interfaces, no Gmsh call
struct PureKernelHandle
{
    kern::Session* s = nullptr;
    kern::Geom* g = nullptr;
    kern::MeshStore* m = nullptr;
    kern::Mesher* h = nullptr;
};
PureKernelHandle makePureKernel();
// marker of a build with the Gmsh-free kernel (the GUI looks for it in the executable)
const char* pureKernelMarker();
// (v33.9) solids of a STEP file with their names: the name of the solid item itself (MANIFOLD_SOLID_BREP /
// BREP_WITH_VOIDS, from the transfer of a separate XCAF read), else the name of the part (product) that holds it.  Volume and centre of mass (placed, in the units of the import) let the caller match the solids to the
// volume tags of any kernel.  Independent of the import used for meshing (its face names do not change).  Empty on error.
struct StepSolid
{
    std::string name;
    double volume = 0, cx = 0, cy = 0, cz = 0;
};
std::vector<StepSolid> stepSolids(const std::string& file);
}} // namespace pm::mimesh
