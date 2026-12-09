// mimesh/mm_tet_input.hpp - MiMesh tet cekirdeginin girdi / cikti arayuzu (MiMesh Faz 3a)
//
// Tet cekirdegi (Faz 3, mm_tet*.hpp) polyMesher'a bu yapilar uzerinden baglanir; cekirdek depoyu ve geometriyi dogrudan
// gormez. Girdi depodan toplanir (collectTetInput), cikti depoya yazilir (storeTetOutput). Boylece cekirdek tek basina
// (dosyadan okunan girdiyle, birim testlerde, hata hasadinda) calistirilabilir.
//
// Girdi:
//   - noktalar: hacimlerin sinirindaki yuzey dugumleri + gomulu nokta / egri dugumleri, depo numaralariyla (tag). Cekirdek
//     bu noktalari degistirmez ve hepsini kullanir (gomulu egri / nokta dahil; captrans tohumlari pm_captranshost.hpp'de
//     gomulur ve tet aginda aynen kalmalidir).
//   - ucgenler: yuzey ucgenleri, yuz numarasiyla. Her hacmin siniri: yuzler ve yonleri (+: dis normal, ucgenin sirasiyla).
//   - gomulu ogeler: hacim basina gomulu noktalar ve gomulu egri kenarlari (dugum ciftleri), gomulu yuzlerin ucgenleri.
//   - boyut: size(x, y, z) -> hedef kenar boyu (polyMesher'in boyut alani; Gmsh'teki setSizeCallback ile ayni deger).
// Cikti: yeni ic noktalar (depoda yeni numara alir) ve tetler (girdi + yeni nokta dizinleriyle), hacim basina; cekirdegin
// bildirdigi basarisizliklar (hata hasadi: tur, yer, ayrinti). Basarisiz hacim Gmsh'e geri verilir (hibrit, Faz 2 gibi).
#pragma once
#include "../pm_kernel.hpp"

#include <algorithm>
#include <array>
#include <stdexcept>
#include <cstdio>
#include <cmath>
#include <cstdint>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace pm { namespace mimesh {

struct TetVolume
{
    int tag = 0;
    std::vector<std::pair<int, bool>> faces;          // boundary face and whether its triangles point outwards as stored
    std::vector<int> embeddedFaces;                    // faces inside the volume (both sides are this volume)
    std::vector<int> embeddedPoints;                   // point indices
    std::vector<std::pair<int, int>> embeddedEdges;    // point index pairs (embedded curve segments)
};

struct TetInput
{
    std::vector<double> xyz;                           // 3 per point
    std::vector<std::size_t> tags;                     // store node tag of every point
    std::vector<int> tri;                              // 3 point indices per triangle
    std::vector<int> triFace;                          // face tag of every triangle
    std::vector<TetVolume> volumes;
    std::function<double(double, double, double)> size; // target edge length; empty: from the boundary edges
    // options
    bool optimize = true;
    int threads = 1;
    std::uint64_t seed = 1; // insertion order randomisation: same seed, same mesh
    std::size_t numPoints() const { return tags.size(); }
};

struct TetFailure
{
    int volume = 0;
    std::string kind; // "kapali_degil", "sinir_kurtarma", "ters_tet", "gomulu_kayip", "zaman", ...
    double x = 0, y = 0, z = 0;
    std::string detail;
};

struct TetOutput
{
    std::vector<double> newXyz;  // interior points added by the mesher, 3 per point; index numPoints() + i
    std::vector<int> newVolume;  // volume of every new point
    std::vector<int> tet;        // 4 point indices per tet (positive volume: orient3d of (a,b,c,d) > 0 by mm_predicates.hpp)
    std::vector<int> tetVolume;  // volume tag of every tet
    std::vector<TetFailure> failures;
    bool ok() const { return failures.empty(); }
};

// ---- checks of the input (also the first harvest: what the tet core is given)
// every boundary edge of a volume is shared by exactly two of its boundary triangles with opposite directions
inline std::vector<TetFailure> checkClosed(const TetInput& in)
{
    std::vector<TetFailure> out;
    std::map<int, std::vector<int>> trisOfFace;
    for (std::size_t t = 0; t < in.triFace.size(); ++t) trisOfFace[in.triFace[t]].push_back(int(t));
    for (const TetVolume& v : in.volumes)
    {
        std::map<std::pair<int, int>, int> dir; // directed edge -> count
        for (auto& [f, outward] : v.faces)
            for (int t : trisOfFace[f])
                for (int k = 0; k < 3; ++k)
                {
                    int a = in.tri[std::size_t(3 * t + k)], b = in.tri[std::size_t(3 * t + (k + 1) % 3)];
                    if (!outward) std::swap(a, b);
                    ++dir[{a, b}];
                }
        std::size_t bad = 0;
        std::pair<int, int> first{-1, -1};
        for (auto& [e, n] : dir)
        {
            const auto r = dir.find({e.second, e.first});
            const int back = r == dir.end() ? 0 : r->second;
            if (n != 1 || back != 1)
            {
                if (!bad) first = e;
                ++bad;
            }
        }
        if (bad)
        {
            TetFailure f;
            f.volume = v.tag, f.kind = "kapali_degil";
            const int a = first.first;
            f.x = in.xyz[std::size_t(3 * a)], f.y = in.xyz[std::size_t(3 * a + 1)], f.z = in.xyz[std::size_t(3 * a + 2)];
            f.detail = std::to_string(bad) + " yonlu kenar eslesmiyor";
            out.push_back(f);
        }
    }
    return out;
}

// ---- orientation of a volume's boundary faces, independent of the CAD's face orientation conventions: faces are
// made consistent across their shared edges (each connected shell), then every shell is turned so that the outer shell
// (largest enclosed volume) has positive and the cavity shells negative signed volume, i.e. all normals point out of
// the volume. Returns false if a shell cannot be made consistent (non-manifold or open).
inline bool orientVolume(const TetInput& in, TetVolume& v)
{
    std::map<int, std::vector<int>> trisOfFace;
    for (std::size_t t = 0; t < in.triFace.size(); ++t) trisOfFace[in.triFace[t]].push_back(int(t));
    const std::size_t nf = v.faces.size();
    // undirected edge -> (face slot, direction +1 if a<b as stored)
    std::map<std::pair<int, int>, std::vector<std::pair<std::size_t, int>>> edges;
    for (std::size_t i = 0; i < nf; ++i)
        for (int t : trisOfFace[v.faces[i].first])
            for (int k = 0; k < 3; ++k)
            {
                const int a = in.tri[std::size_t(3 * t + k)], b = in.tri[std::size_t(3 * t + (k + 1) % 3)];
                edges[{std::min(a, b), std::max(a, b)}].push_back({i, a < b ? 1 : -1});
            }
    std::vector<std::vector<std::pair<std::size_t, bool>>> adj(nf); // neighbour, same stored direction on the shared edge
    for (auto& [e, uses] : edges)
        for (std::size_t a = 0; a < uses.size(); ++a)
            for (std::size_t b = a + 1; b < uses.size(); ++b)
                if (uses[a].first != uses[b].first)
                {
                    const bool same = uses[a].second == uses[b].second;
                    adj[uses[a].first].push_back({uses[b].first, same}), adj[uses[b].first].push_back({uses[a].first, same});
                }
    std::vector<int> flip(nf, 0), shell(nf, -1); // flip: +1 keep, -1 reverse
    bool ok = true;
    int nShell = 0;
    for (std::size_t s = 0; s < nf; ++s)
    {
        if (shell[s] >= 0) continue;
        std::vector<std::size_t> stack{s};
        shell[s] = nShell, flip[s] = 1;
        while (!stack.empty())
        {
            const std::size_t f = stack.back();
            stack.pop_back();
            for (auto& [g, same] : adj[f])
            {
                const int want = same ? -flip[f] : flip[f]; // neighbours must run a shared edge in opposite directions
                if (shell[g] < 0) shell[g] = nShell, flip[g] = want, stack.push_back(g);
                else if (flip[g] != want) ok = false;
            }
        }
        ++nShell;
    }
    std::vector<double> vol(std::size_t(nShell), 0.0);
    for (std::size_t i = 0; i < nf; ++i)
        for (int t : trisOfFace[v.faces[i].first])
        {
            const double* a = &in.xyz[std::size_t(3 * in.tri[std::size_t(3 * t)])];
            const double* b = &in.xyz[std::size_t(3 * in.tri[std::size_t(3 * t + 1)])];
            const double* c = &in.xyz[std::size_t(3 * in.tri[std::size_t(3 * t + 2)])];
            vol[std::size_t(shell[i])] += flip[i] * (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6;
        }
    std::size_t outer = 0;
    for (std::size_t k = 1; k < vol.size(); ++k)
        if (std::abs(vol[k]) > std::abs(vol[outer])) outer = k;
    for (std::size_t i = 0; i < nf; ++i)
    {
        const double V = vol[std::size_t(shell[i])];
        const int sign = (std::size_t(shell[i]) == outer) == (V > 0) ? 1 : -1;
        v.faces[i].second = flip[i] * sign > 0;
    }
    return ok;
}

// ---- text dump / load of an input (debugging the tet core outside polyMesher; MIMESH_TET_DOSYA=<file>)
inline bool saveTetInput(const TetInput& in, const std::string& file)
{
    FILE* f = std::fopen(file.c_str(), "w");
    if (!f) return false;
    std::fprintf(f, "MIMESH-TET-GIRDI 1\n%zu %zu %zu\n", in.numPoints(), in.triFace.size(), in.volumes.size());
    for (std::size_t i = 0; i < in.numPoints(); ++i) std::fprintf(f, "%zu %.17g %.17g %.17g\n", in.tags[i], in.xyz[3 * i], in.xyz[3 * i + 1], in.xyz[3 * i + 2]);
    for (std::size_t t = 0; t < in.triFace.size(); ++t) std::fprintf(f, "%d %d %d %d\n", in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2], in.triFace[t]);
    for (const TetVolume& v : in.volumes)
    {
        std::fprintf(f, "%d %zu %zu %zu\n", v.tag, v.faces.size(), v.embeddedPoints.size(), v.embeddedEdges.size());
        for (auto& [fc, o] : v.faces) std::fprintf(f, "%d %d\n", fc, int(o));
        for (int p : v.embeddedPoints) std::fprintf(f, "%d\n", p);
        for (auto& [a, b] : v.embeddedEdges) std::fprintf(f, "%d %d\n", a, b);
    }
    std::fclose(f);
    return true;
}
inline bool loadTetInput(TetInput& in, const std::string& file)
{
    FILE* f = std::fopen(file.c_str(), "r");
    if (!f) return false;
    char tag[32];
    int ver;
    std::size_t np, nt, nv;
    bool ok = std::fscanf(f, "%31s %d %zu %zu %zu", tag, &ver, &np, &nt, &nv) == 5;
    in = TetInput();
    for (std::size_t i = 0; ok && i < np; ++i)
    {
        std::size_t t;
        double x, y, z;
        ok = std::fscanf(f, "%zu %lf %lf %lf", &t, &x, &y, &z) == 4;
        in.tags.push_back(t), in.xyz.push_back(x), in.xyz.push_back(y), in.xyz.push_back(z);
    }
    for (std::size_t i = 0; ok && i < nt; ++i)
    {
        int a, b, c, fc;
        ok = std::fscanf(f, "%d %d %d %d", &a, &b, &c, &fc) == 4;
        in.tri.push_back(a), in.tri.push_back(b), in.tri.push_back(c), in.triFace.push_back(fc);
    }
    for (std::size_t i = 0; ok && i < nv; ++i)
    {
        TetVolume v;
        std::size_t nf, ne, nd;
        ok = std::fscanf(f, "%d %zu %zu %zu", &v.tag, &nf, &ne, &nd) == 4;
        for (std::size_t k = 0; ok && k < nf; ++k)
        {
            int fc, o;
            ok = std::fscanf(f, "%d %d", &fc, &o) == 2;
            v.faces.push_back({fc, o != 0});
        }
        for (std::size_t k = 0; ok && k < ne; ++k)
        {
            int p;
            ok = std::fscanf(f, "%d", &p) == 1;
            v.embeddedPoints.push_back(p);
        }
        for (std::size_t k = 0; ok && k < nd; ++k)
        {
            int a, b;
            ok = std::fscanf(f, "%d %d", &a, &b) == 2;
            v.embeddedEdges.push_back({a, b});
        }
        in.volumes.push_back(std::move(v));
    }
    std::fclose(f);
    return ok;
}

// ---- collecting from the store: boundary faces (oriented), their triangles and nodes, embedded entities
// embedded: (dim, tag) entities embedded in each volume (the hybrid mesher records them from Mesher::embed)
inline TetInput collectTetInput(kern::Geom& g, kern::MeshStore& m, const std::vector<int>& volumes,
                                const std::map<int, std::vector<std::pair<int, int>>>& embedded = {})
{
    TetInput in;
    std::unordered_map<std::size_t, int> index;
    auto point = [&](std::size_t tag, const double* x) {
        auto it = index.find(tag);
        if (it != index.end()) return it->second;
        const int i = int(in.tags.size());
        index[tag] = i, in.tags.push_back(tag), in.xyz.insert(in.xyz.end(), x, x + 3);
        return i;
    };
    auto nodesOf = [&](int dim, int tag) {
        std::vector<std::size_t> t;
        std::vector<double> x, p;
        m.getNodes(t, x, p, dim, tag, true, false);
        for (std::size_t i = 0; i < t.size(); ++i) point(t[i], &x[3 * i]);
    };
    // a triangle node classified on an entity outside the face's closure (polyMesher's discrete core surfaces after
    // the boundary layers): looked up among all the nodes of the store
    std::unordered_map<std::size_t, std::array<double, 3>> all;
    std::string where;
    auto idx = [&](std::size_t tag) {
        auto it = index.find(tag);
        if (it != index.end()) return it->second;
        if (all.empty())
        {
            std::vector<std::size_t> t;
            std::vector<double> x, p;
            m.getNodes(t, x, p, -1, -1, true, false);
            for (std::size_t i = 0; i < t.size(); ++i) all[t[i]] = {x[3 * i], x[3 * i + 1], x[3 * i + 2]};
        }
        auto a = all.find(tag);
        if (a == all.end()) throw std::runtime_error("tet girdisi: dugum " + std::to_string(tag) + " depoda yok (" + where + ")");
        return point(tag, a->second.data());
    };
    std::set<int> facesDone;
    auto faceTris = [&](int f) {
        if (!facesDone.insert(f).second) return;
        nodesOf(2, f);
        std::vector<std::size_t> et, en;
        m.getElementsByType(2, et, en, f);
        where = "yuz " + std::to_string(f) + ", " + std::to_string(et.size()) + " ucgen, " + std::to_string(en.size()) + " dugum";
        for (std::size_t k = 0; k < en.size(); ++k) in.tri.push_back(idx(en[k]));
        in.triFace.insert(in.triFace.end(), et.size(), f);
    };
    for (int vt : volumes)
    {
        TetVolume v;
        v.tag = vt;
        kern::vectorpair b;
        g.getBoundary({{3, vt}}, b, false, false, false); // orientation from the mesh itself (orientVolume)
        std::set<int> seen;
        for (auto& [d, t] : b)
        {
            if (d != 2 || !seen.insert(std::abs(t)).second) continue;
            faceTris(std::abs(t));
            v.faces.push_back({std::abs(t), true});
        }
        orientVolume(in, v); // checkClosed reports what stays inconsistent
        auto it = embedded.find(vt);
        if (it != embedded.end())
            for (auto& [d, t] : it->second)
            {
                if (d == 2)
                {
                    faceTris(t);
                    v.embeddedFaces.push_back(t);
                }
                else if (d == 1)
                {
                    nodesOf(1, t);
                    std::vector<std::size_t> et, en;
                    m.getElementsByType(1, et, en, t);
                    where = "gomulu egri " + std::to_string(t) + ", " + std::to_string(et.size()) + " cizgi, " + std::to_string(en.size()) + " dugum";
                    for (std::size_t k = 0; k + 1 < en.size(); k += 2) v.embeddedEdges.push_back({idx(en[k]), idx(en[k + 1])});
                    for (std::size_t k = 0; k < en.size(); ++k) v.embeddedPoints.push_back(idx(en[k]));
                }
                else if (d == 0)
                {
                    std::vector<std::size_t> nt;
                    std::vector<double> x, p;
                    m.getNodes(nt, x, p, 0, t, false, false);
                    for (std::size_t k = 0; k < nt.size(); ++k) v.embeddedPoints.push_back(point(nt[k], &x[3 * k]));
                }
            }
        std::sort(v.embeddedPoints.begin(), v.embeddedPoints.end());
        v.embeddedPoints.erase(std::unique(v.embeddedPoints.begin(), v.embeddedPoints.end()), v.embeddedPoints.end());
        in.volumes.push_back(std::move(v));
    }
    return in;
}

// ---- writing the result: new nodes on the volume (fresh tags), tets as element type 4
// firstFree: the largest node tag in use (0: the store's getMaxNodeTag, which can be stale after a clear)
inline void storeTetOutput(kern::MeshStore& m, const TetInput& in, const TetOutput& out, std::size_t maxInUse = 0)
{
    std::size_t maxTag = maxInUse;
    if (!maxTag) m.getMaxNodeTag(maxTag);
    std::vector<std::size_t> tagOf(in.tags);
    std::map<int, std::pair<std::vector<std::size_t>, std::vector<double>>> nodesByVol;
    for (std::size_t i = 0; i < out.newVolume.size(); ++i)
    {
        const std::size_t t = ++maxTag;
        tagOf.push_back(t);
        auto& [tags, x] = nodesByVol[out.newVolume[i]];
        tags.push_back(t), x.insert(x.end(), out.newXyz.begin() + long(3 * i), out.newXyz.begin() + long(3 * i + 3));
    }
    for (auto& [v, tx] : nodesByVol) m.addNodes(3, v, tx.first, tx.second);
    std::map<int, std::vector<std::size_t>> connByVol;
    for (std::size_t t = 0; t < out.tetVolume.size(); ++t)
        for (int k = 0; k < 4; ++k) connByVol[out.tetVolume[t]].push_back(tagOf[std::size_t(out.tet[4 * t + std::size_t(k)])]);
    for (auto& [v, conn] : connByVol) m.addElementsByType(v, 4, {}, conn);
}

}} // namespace pm::mimesh
