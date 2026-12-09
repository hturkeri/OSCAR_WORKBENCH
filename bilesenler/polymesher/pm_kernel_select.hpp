// pm_kernel_select.hpp - etkin ag cekirdeginin secimi (cfg: mesher gmsh|mimesh)
//
// polyMesher iki cekirdekle calisacak sekilde kuruldu:
//   gmsh    (varsayilan) Gmsh 4.15: CAD ice aktarma, yuzey agi ve cekirdek tet Gmsh'te. Bugunku davranis, bayt bayt ayni.
//   mimesh  ozgun cekirdek (MiMesh). Fazlar halinde gelir. Faz 2: egri ve yuz aglari MiMesh'te (mimesh/mm_hybrid.hpp);
//           CAD ice aktarma / sorgular, ag deposu, tet ve MiMesh'in henuz yapamadigi yuzler (kutuplu, eslesmeyen periyodik) gecici
//           olarak Gmsh'te. Her generate'te '[MIMESH]' satirlari neyin nerede uretildigini yazar.
// Gmsh secenegi kaldirilmayacak: MiMesh hazir oldugunda da 'mesher gmsh' calismaya devam eder.
#pragma once
#include <string>
#include "pm_kernel_gmsh.hpp"
#include "mimesh/mm_hybrid.hpp"
#include "mimesh/mm_store_mirror.hpp"
#include "mimesh/mm_profile.hpp"
#include <cstdlib>
#ifdef PM_OCCT
#include "mimesh/mm_occ.hpp"
#endif

namespace pm { namespace kern {

namespace detail
{
struct Active
{
    std::string name = "gmsh";
    Session* s = &gmshKernel().s;
    Geom* g = &gmshKernel().g;
    MeshStore* m = &gmshKernel().m;
    Mesher* h = &gmshKernel().h;
};
inline Active& active() { static Active a; return a; }
} // namespace detail

inline Session& session() { return *detail::active().s; }
inline Geom& geom() { return *detail::active().g; }
inline MeshStore& store() { return *detail::active().m; }
inline Mesher& mesher() { return *detail::active().h; }
inline const std::string& name() { return detail::active().name; }

// MIMESH_PROFIL=<file>: time / call / item counters in front of the active kernel, written at exit
inline void wrapProfile()
{
    if (!pm::mimesh::profileRequested()) return;
    auto& a = detail::active();
    static pm::mimesh::ProfSession* ps = nullptr;
    static pm::mimesh::ProfGeom* pg = nullptr;
    static pm::mimesh::ProfMeshStore* pm_ = nullptr;
    static pm::mimesh::ProfMesher* ph = nullptr;
    delete ps, delete pg, delete pm_, delete ph;
    ps = new pm::mimesh::ProfSession(*a.s), pg = new pm::mimesh::ProfGeom(*a.g), pm_ = new pm::mimesh::ProfMeshStore(*a.m), ph = new pm::mimesh::ProfMesher(*a.h);
    a.s = ps, a.g = pg, a.m = pm_, a.h = ph;
    pm::mimesh::profTable(); // constructed before the exit handler, so destroyed after it
    static const bool once = (std::atexit([] { pm::mimesh::profTable().dump(detail::active().name.c_str(), pm::mimesh::profileRequested()); }), true);
    (void)once;
}

inline bool selectRaw(const std::string& kernelName, std::string& why);
inline bool select(const std::string& kernelName, std::string& why)
{
    if (!selectRaw(kernelName, why)) return false;
    wrapProfile();
    return true;
}
inline bool selectRaw(const std::string& kernelName, std::string& why)
{
    if (kernelName == "gmsh")
    {
        detail::active() = detail::Active();
        why.clear();
        return true;
    }
    if (kernelName == "mimesh")
    {
#ifdef PM_OCCT
        // geometry queries in OCCT (mm_dualgeom.hpp); the Gmsh model is kept in step for the store and the tets
        static const pm::mimesh::OccGeomHandle occ = pm::mimesh::makeOccGeom(gmshKernel().s, gmshKernel().g);
        static pm::mimesh::HybridMesher hybrid(gmshKernel().s, *occ.geom, gmshKernel().m, gmshKernel().h);
        static pm::mimesh::HybridSession session(gmshKernel().s, hybrid); // model life cycle -> hybrid state
        static const bool once = (session.listen(occ.listener), true);
        (void)once;
#else
        static pm::mimesh::HybridMesher hybrid(gmshKernel().s, gmshKernel().g, gmshKernel().m, gmshKernel().h);
        static pm::mimesh::HybridSession session(gmshKernel().s, hybrid); // model life cycle -> hybrid state
#endif
        detail::active() = detail::Active();
        detail::active().name = "mimesh";
        detail::active().s = &session;
        detail::active().h = &hybrid;
#ifdef PM_OCCT
        detail::active().g = occ.geom;
#endif
        if (pm::mimesh::storeAuditRequested())
        {
            // MIMESH_DEPO_DENETIM=1: every store call also goes to the MiMesh store and the results are compared
            static pm::mimesh::MirrorStore mirror(gmshKernel().s, gmshKernel().g, *detail::active().g, gmshKernel().m);
            static pm::mimesh::MirrorMesher mirrorMesher(hybrid, mirror);
            detail::active().m = &mirror;
            detail::active().h = &mirrorMesher;
        }
        why.clear();
        return true;
    }
    why = "mesher: gmsh | mimesh (verilen: '" + kernelName + "')";
    return false;
}

}} // namespace pm::kern
