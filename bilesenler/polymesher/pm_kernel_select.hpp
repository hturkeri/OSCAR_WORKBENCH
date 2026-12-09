// pm_kernel_select.hpp - etkin ag cekirdeginin secimi (cfg: mesher gmsh|mimesh)
//
// polyMesher iki cekirdekle calisacak sekilde kuruldu:
//   gmsh    (varsayilan) Gmsh 4.15: CAD ice aktarma, yuzey agi ve cekirdek tet Gmsh'te. Bugunku davranis, bayt bayt ayni.
//   mimesh  ozgun cekirdek (MiMesh). Fazlar halinde gelir. Faz 1'de geometri cekirdegi (mimesh/mm_geom.hpp) hazir, ama ag
//           uretimi henuz yok; bu yuzden 'mesher mimesh' simdilik acik bir hatayla durur.
// Gmsh secenegi kaldirilmayacak: MiMesh hazir oldugunda da 'mesher gmsh' calismaya devam eder.
#pragma once
#include <string>
#include "pm_kernel_gmsh.hpp"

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
        why = "mesher mimesh: MiMesh henuz ag uretemiyor. Hazir olan: geometri cekirdegi (Faz 1, mimesh/mm_geom.hpp, "
              "Gmsh ile karsilastirmali dogrulandi); yuzey agi Faz 2'de gelecek. Simdilik 'mesher gmsh' kullanin.";
        return false;
    }
    why = "mesher: gmsh | mimesh (verilen: '" + kernelName + "')";
    return false;
}

}} // namespace pm::kern
