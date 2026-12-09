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
}} // namespace pm::mimesh
