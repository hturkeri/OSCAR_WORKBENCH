// foam_yaz.hpp - foam::Mesh -> ikili polyMesh (Tok okuyucusunun ve OpenFOAM'in okudugu bicim). Ic yuzler (owner, neighbour) sirali yazilir.
#ifndef FOAM_YAZ_HPP
#define FOAM_YAZ_HPP
#include "foam_oku.hpp"
#include <algorithm>
#include <filesystem>
#include <numeric>
namespace foam
{
inline void sirala(Mesh& m) // owner < neighbour ve ust ucgen sira; sinir yuzleri yerinde
{
    const int nI = int(m.neigh.size()), nF = int(m.owner.size()); std::vector<int> o(static_cast<size_t>(nF)); std::iota(o.begin(), o.end(), 0);
    auto k = [&](int f) { return std::minmax(m.owner[size_t(f)], m.neigh[size_t(f)]); };
    std::stable_sort(o.begin(), o.begin() + nI, [&](int a, int b) { return k(a) < k(b); });
    Mesh n; n.fs.assign(1, 0), n.fv.reserve(m.fv.size());
    for (int f : o)
    {
        std::vector<int> v(m.fv.begin() + m.fs[size_t(f)], m.fv.begin() + m.fs[size_t(f) + 1]); int a = m.owner[size_t(f)];
        if (f < nI) { int b = m.neigh[size_t(f)]; if (a > b) std::swap(a, b), std::reverse(v.begin() + 1, v.end()); n.neigh.push_back(b); }
        n.owner.push_back(a), n.fv.insert(n.fv.end(), v.begin(), v.end()), n.fs.push_back(int64_t(n.fv.size()));
    }
    m.fs.swap(n.fs), m.fv.swap(n.fv), m.owner.swap(n.owner), m.neigh.swap(n.neigh);
}
inline void yaz(const Mesh& m, const std::string& kasa) // kasa/constant/polyMesh + en kucuk controlDict
{
    namespace fs = std::filesystem; const std::string d = kasa + "/constant/polyMesh/"; fs::create_directories(d), fs::create_directories(kasa + "/system");
    auto bas = [](std::ofstream& h, const char* cls, const char* obj, const std::string& not_ = "") { h << "FoamFile\n{\n    version 2.0;\n    format binary;\n    arch \"LSB;label=32;scalar=64\";\n    class " << cls << ";\n" << (not_.empty() ? "" : "    note \"" + not_ + "\";\n") << "    location \"constant/polyMesh\";\n    object " << obj << ";\n}\n"; };
    auto blok = [](std::ofstream& h, const auto& v) { h << v.size() << "\n("; h.write(reinterpret_cast<const char*>(v.data()), std::streamsize(v.size() * sizeof(v[0]))); h << ")\n"; };
    const std::string nt = "nPoints:" + std::to_string(m.pts.size()) + "  nCells:" + std::to_string(m.nCells) + "  nFaces:" + std::to_string(m.owner.size()) + "  nInternalFaces:" + std::to_string(m.neigh.size());
    { std::ofstream h(d + "points", std::ios::binary); bas(h, "vectorField", "points"); blok(h, m.pts); }
    { std::ofstream h(d + "faces", std::ios::binary); bas(h, "faceCompactList", "faces"); std::vector<int> s(m.fs.begin(), m.fs.end()); blok(h, s), blok(h, m.fv); }
    { std::ofstream h(d + "owner", std::ios::binary); bas(h, "labelList", "owner", nt); blok(h, m.owner); }
    { std::ofstream h(d + "neighbour", std::ios::binary); bas(h, "labelList", "neighbour", nt); blok(h, m.neigh); }
    { std::ofstream h(d + "boundary"); bas(h, "polyBoundaryMesh", "boundary"); h << m.yama.size() << "\n(\n"; for (const Yama& y : m.yama) h << "    " << y.ad << "\n    {\n        type " << (y.tip == "wall" ? "wall" : "patch") << ";\n        nFaces " << y.n << ";\n        startFace " << y.bas << ";\n    }\n"; h << ")\n"; }
    std::ofstream(kasa + "/system/controlDict") << "FoamFile { version 2.0; format ascii; class dictionary; object controlDict; }\napplication none; startFrom startTime; startTime 0; stopAt endTime; endTime 1; deltaT 1; writeControl timeStep; writeInterval 1;\n";
}
} // namespace foam
#endif
