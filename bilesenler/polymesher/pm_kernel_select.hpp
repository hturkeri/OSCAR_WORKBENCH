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

inline bool select(const std::string& kernelName, std::string& why)
{
    if (kernelName == "gmsh")
    {
        detail::active() = detail::Active();
        why.clear();
        return true;
    }
    if (kernelName == "mimesh")
    {
        static pm::mimesh::HybridMesher hybrid(gmshKernel().s, gmshKernel().g, gmshKernel().m, gmshKernel().h);
        static pm::mimesh::HybridSession session(gmshKernel().s, hybrid); // model life cycle -> hybrid state
        detail::active() = detail::Active();
        detail::active().name = "mimesh";
        detail::active().s = &session;
        detail::active().h = &hybrid;
        why.clear();
        return true;
    }
    why = "mesher: gmsh | mimesh (verilen: '" + kernelName + "')";
    return false;
}

}} // namespace pm::kern
