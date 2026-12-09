// pm_kernel_select.hpp - etkin ag cekirdeginin secimi (cfg: mesher gmsh|mimesh)
//
// polyMesher iki cekirdekle calisacak sekilde kuruldu:
//   gmsh    (varsayilan) Gmsh 4.15: CAD ice aktarma, yuzey agi ve cekirdek tet Gmsh'te. Bugunku davranis, bayt bayt ayni.
//   mimesh  ozgun cekirdek (MiMesh). Fazlar halinde gelir; Faz 0'da yalniz arayuz hazir, hicbir parcasi yazilmadi.
//           Bu yuzden 'mesher mimesh' simdilik acik bir hatayla durur; bir parca hazir oldukca burada etkinlesir.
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
        why = "mesher mimesh: MiMesh cekirdegi henuz hazir degil (Faz 0: yalniz arayuzler). "
              "Ilk calisan parca Faz 1'deki OCCT geometri cekirdegi olacak. Simdilik 'mesher gmsh' kullanin.";
        return false;
    }
    why = "mesher: gmsh | mimesh (verilen: '" + kernelName + "')";
    return false;
}

}} // namespace pm::kern
