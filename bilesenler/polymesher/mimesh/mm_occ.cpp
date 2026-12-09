// mimesh/mm_occ.cpp - OCCT geometri cekirdegi derleme birimi (PM_OCCT); bkz. mm_occ.hpp, mm_dualgeom.hpp
#if defined(_WIN32) && !defined(NOMINMAX)
#define NOMINMAX // OCCT may pull in <windows.h>: no min / max macros over std::min / std::max
#endif
#include "mm_dualgeom.hpp"
#include "mm_occ.hpp"

namespace pm { namespace mimesh {
OccGeomHandle makeOccGeom(kern::Session& session, kern::Geom& gmshGeom)
{
    static DualGeom g(session, gmshGeom);
    return {&g, &g};
}
}} // namespace pm::mimesh
