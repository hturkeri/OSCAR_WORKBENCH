// mimesh/mm_occ.cpp - OCCT geometri cekirdegi derleme birimi (PM_OCCT); bkz. mm_occ.hpp, mm_dualgeom.hpp
#if defined(_WIN32) && !defined(NOMINMAX)
#define NOMINMAX // OCCT may pull in <windows.h>: no min / max macros over std::min / std::max
#endif
#include "mm_dualgeom.hpp"
#include "mm_occ.hpp"
#include "mm_pure.hpp"

namespace pm { namespace mimesh {
OccGeomHandle makeOccGeom(kern::Session& session, kern::Geom& gmshGeom)
{
    static DualGeom g(session, gmshGeom);
    return {&g, &g};
}
const char* pureKernelMarker() { return "PM_MIMESH_GMSHSIZ_1"; }
PureKernelHandle makePureKernel()
{
    static PureKernel k;
    return {&k.session, &k.geom, &k.store, &k.mesher};
}
}} // namespace pm::mimesh

// (yerel yeniden ag) --split / yuz adlari: OCCT ile STEP bolme ve yazma
#include "mm_yerel.hpp"
