// mimesh/mm_tet.hpp - MiMesh tet cekirdegi, baslangic: 3B Delaunay ve sinir uygunluk hasadi (MiMesh Faz 3, adim 8)
//
// Lisans: bagimsiz yazildi; Gmsh / TetGen / CGAL kodu kullanilmadi. Yontem ders kitabi bilgisi: Bowyer-Watson artimli
// Delaunay (Bowyer 1981, Watson 1981), komsuluk uzerinden yuruyerek nokta bulma, Morton sirali BRIO ekleme sirasi
// (Amenta-Choi-Rote 2003), tam isaretli predikatlar (mm_predicates.hpp). Bosluk (cavity) yildiz bicimli degilse
// (esduzlemli / eskureli dejenere durumlar) bosluk, yeni nokta her sinir yuzunun kesin ic tarafinda kalana dek genisletilir.
//
// Bu dosya cekirdegin ilk parcasi: sinir noktalarinin (yuzey dugumleri + gomulu noktalar) Delaunay tetlemesi ve girdi
// ucgenlerinin / kenarlarinin bu tetlemede kendiliginden bulunup bulunmadigi (sinir uygunlugu). Eksik kalanlar sinir
// kurtarma (Faz 3b) ile geri getirilecek; hasat, kurtarmanin ne kadar is oldugunu olcer (karar noktasi).
// Ortam degiskeni MIMESH_TET_HASAT=1 ('mesher mimesh'): her generate(3)'te girdi toplanir, Delaunay kurulur, sonuc
// '[MIMESH-TET]' satirlarina yazilir; ag uretimi Gmsh'te devam eder (cikti degismez).
#pragma once
#include "mm_predicates.hpp"
#include "mm_tet_input.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include <set>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace pm { namespace mimesh {

// Delaunay tetrahedralization of a point set (indices 0..n-1 of the caller's array; 4 far vertices are added at n..n+3)
class Delaunay3
{
  public:
    // face i of a tet (a0 a1 a2 a3) is opposite vertex i, ordered so that orient3d(face, a_i) > 0 (seen from outside: ccw)
    static constexpr int F[4][3] = {{1, 3, 2}, {0, 2, 3}, {0, 3, 1}, {0, 1, 2}};

    struct Stats
    {
        std::size_t inserted = 0, duplicates = 0, walkSteps = 0, cavityTets = 0, cavityGrown = 0;
        double seconds = 0;
    };

    explicit Delaunay3(const std::vector<double>& xyz) : n_(xyz.size() / 3), p_(xyz) { build(); }

    std::size_t numPoints() const { return n_; }
    const Stats& stats() const { return st_; }
    bool isFar(int v) const { return v >= int(n_) && v < int(n_) + 4; } // Steiner points come after the far vertices
    std::size_t numSteiner() const { return p_.size() / 3 - n_ - 4; }
    const double* point(int v) const { return P(v); }
    // live tets whose four vertices are input points
    template <class Fn> void forEachTet(Fn fn) const
    {
        for (std::size_t t = 0; t < alive_.size(); ++t)
            if (alive_[t])
            {
                const int* v = &tv_[4 * t];
                if (!isFar(v[0]) && !isFar(v[1]) && !isFar(v[2]) && !isFar(v[3])) fn(v);
            }
    }
    std::size_t numTets() const
    {
        std::size_t n = 0;
        forEachTet([&](const int*) { ++n; });
        return n;
    }
    // every live tet positively oriented and every shared face matching from both sides (checks of the data structure)
    bool valid(std::string* why = nullptr) const
    {
        for (std::size_t t = 0; t < alive_.size(); ++t)
        {
            if (!alive_[t]) continue;
            const int* v = &tv_[4 * t];
            if (!(pred::orient3d(P(v[0]), P(v[1]), P(v[2]), P(v[3])) > 0))
            {
                if (why) *why = "tet " + std::to_string(t) + " yonu pozitif degil";
                return false;
            }
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * t + std::size_t(i)];
                if (u < 0) continue;
                bool back = false;
                for (int j = 0; j < 4; ++j) back = back || tn_[4 * std::size_t(u) + std::size_t(j)] == int(t);
                if (!back || !alive_[std::size_t(u)])
                {
                    if (why) *why = "tet " + std::to_string(t) + " komsulugu tek yonlu";
                    return false;
                }
            }
        }
        return true;
    }
    // Delaunay property: no vertex of a neighbour inside the circumsphere (checked across every interior face)
    std::size_t nonDelaunayFaces() const
    {
        std::size_t bad = 0;
        for (std::size_t t = 0; t < alive_.size(); ++t)
        {
            if (!alive_[t]) continue;
            const int* v = &tv_[4 * t];
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * t + std::size_t(i)];
                if (u < 0) continue;
                const int w = opposite(u, int(t));
                if (pred::insphere(P(v[0]), P(v[1]), P(v[2]), P(v[3]), P(w)) > 0) ++bad;
            }
        }
        return bad;
    }

    // ================= boundary recovery by flips (MiMesh Faz 3b, first part) =================
    // Missing input edges / triangles are brought into the tetrahedralization by local flips (2-3, 3-2, edge removal
    // by 2-3 flips around an edge down to degree 3, then 3-2) without adding points: the surface mesh stays as it is.
    // Recovered (and already present) input edges and triangles are protected: no later flip removes them. Every flip
    // is accepted only if all new tets are strictly positive (exact orient3d), and kept only if it lowers the number of
    // tet entities crossing the missing segment / triangle (else it is undone).
    using Tri = std::array<int, 3>;
    struct TriHash
    {
        std::size_t operator()(const Tri& a) const { return std::size_t(a[0]) * 73856093u ^ std::size_t(a[1]) * 19349663u ^ std::size_t(a[2]) * 83492791u; }
    };
    static std::uint64_t ekey(int a, int b)
    {
        return a < b ? (std::uint64_t(std::uint32_t(a)) << 32) | std::uint32_t(b) : (std::uint64_t(std::uint32_t(b)) << 32) | std::uint32_t(a);
    }
    static Tri tkey(int a, int b, int c)
    {
        Tri t{a, b, c};
        std::sort(t.begin(), t.end());
        return t;
    }
    // remove the tets of the far vertices: the tetrahedralization of the convex hull of the input points remains,
    // hull faces get no neighbour (-1). Boundary recovery works on this one (open rings on the hull).
    void dropFar()
    {
        for (std::size_t t = 0; t < alive_.size(); ++t)
        {
            if (!alive_[t]) continue;
            const int* v = &tv_[4 * t];
            if (!(isFar(v[0]) || isFar(v[1]) || isFar(v[2]) || isFar(v[3]))) continue;
            alive_[t] = 0, free_.push_back(int(t));
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * t + std::size_t(i)];
                if (u < 0) continue;
                const int j = slotOf(u, int(t));
                if (j >= 0) tn_[4 * std::size_t(u) + std::size_t(j)] = -1;
            }
        }
        for (int& h : hint_)
            if (h >= 0 && !alive_[std::size_t(h)]) h = -1;
    }
    // raw access for the mesher on top (mm_tetmesh.hpp)
    std::size_t slots() const { return alive_.size(); }
    bool alive(int t) const { return alive_[std::size_t(t)] != 0; }
    int vert(int t, int i) const { return tv_[4 * std::size_t(t) + std::size_t(i)]; }
    int nbr(int t, int i) const { return tn_[4 * std::size_t(t) + std::size_t(i)]; }
    bool isProtectedFace(int a, int b, int c) const { return cFace_.count(tkey(a, b, c)) > 0; }
    int locateTet(const double* x) { return locate(x); }
    // the walk starts at tet 'hint' when it is alive (a tet near x: far shorter walks than from the last insertion)
    int locateTet(const double* x, int hint)
    {
        if (hint >= 0 && std::size_t(hint) < alive_.size() && alive_[std::size_t(hint)]) last_ = hint;
        return locate(x);
    }
    std::size_t numAllPoints() const { return p_.size() / 3; }
    // a Steiner point inside the tetrahedralization (boundary recovery); its index, or -1 if it could not be inserted
    int addSteiner(double x, double y, double z)
    {
        const int v = int(p_.size() / 3);
        p_.push_back(x), p_.push_back(y), p_.push_back(z);
        if (insert(v)) return v;
        p_.resize(p_.size() - 3);
        return -1;
    }
    void protectEdge(int a, int b) { cEdge_.insert(ekey(a, b)); }
    void protectFace(int a, int b, int c) { cFace_.insert(tkey(a, b, c)); }
    // ---- quality improvement (after recovery and classification). region[t] >= 0: a tet of the mesh; flips stay in
    // one region (protected faces separate regions and are never removed).
    // shape measure: 6 sqrt(2) V / l_rms^3 (1 for the regular tet, 0 for a flat one, negative if inverted)
    double quality(int a, int b, int c, int d) const
    {
        const double* X[4] = {P(a), P(b), P(c), P(d)};
        double l2 = 0;
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j)
                l2 += (X[i][0] - X[j][0]) * (X[i][0] - X[j][0]) + (X[i][1] - X[j][1]) * (X[i][1] - X[j][1]) + (X[i][2] - X[j][2]) * (X[i][2] - X[j][2]);
        const double lr = std::sqrt(l2 / 6);
        if (!(lr > 0)) return 0;
        return 6 * std::sqrt(2.0) * (pred::orient3d(X[0], X[1], X[2], X[3]) / 6) / (lr * lr * lr);
    }
    double quality(int t) const
    {
        const int* v = &tv_[4 * std::size_t(t)];
        return quality(v[0], v[1], v[2], v[3]);
    }
    struct ImproveStats
    {
        std::size_t edgeFlips = 0, faceFlips = 0, moves = 0, sweeps = 0;
    };
    // flips (edge removal with the best ring triangulation, 2-3 face flips) and moves of the free points (index >=
    // firstFree, e.g. the Steiner and refinement points) on the tets with quality below 'thresh'
    ImproveStats improve(std::vector<int>& region, double thresh, int sweeps, int firstFree)
    {
        ImproveStats st;
        auto grow = [&] {
            if (region.size() < alive_.size()) region.resize(alive_.size(), -1);
        };
        auto setRegion = [&](const std::vector<int>& made, int r) {
            grow();
            for (int t : made) region[std::size_t(t)] = r;
        };
        for (int sw = 0; sw < sweeps; ++sw)
        {
            ++st.sweeps;
            std::vector<std::pair<double, int>> bad;
            for (std::size_t t = 0; t < alive_.size(); ++t)
                if (alive_[t] && t < region.size() && region[t] >= 0)
                {
                    const double q = quality(int(t));
                    if (q < thresh) bad.push_back({q, int(t)});
                }
            if (bad.empty()) break;
            std::sort(bad.begin(), bad.end());
            std::size_t changed = 0;
            std::set<int> movers;
            for (auto& [q0, T] : bad)
            {
                if (!alive_[std::size_t(T)] || std::abs(quality(T) - q0) > 1e-14) continue; // replaced meanwhile
                const int reg = region[std::size_t(T)];
                bool done = false;
                const int v[4] = {tv_[4 * std::size_t(T)], tv_[4 * std::size_t(T) + 1], tv_[4 * std::size_t(T) + 2], tv_[4 * std::size_t(T) + 3]};
                // edges
                for (int i = 0; i < 4 && !done; ++i)
                    for (int j = i + 1; j < 4 && !done; ++j)
                        if (improveEdge(v[i], v[j], region, reg)) done = true, ++st.edgeFlips;
                // faces
                for (int i = 0; i < 4 && !done; ++i)
                {
                    const int u = tn_[4 * std::size_t(T) + std::size_t(i)];
                    if (u < 0 || std::size_t(u) >= region.size() || region[std::size_t(u)] != reg) continue;
                    const double qOld = std::min(quality(T), quality(u));
                    std::vector<int> made;
                    std::vector<std::array<int, 4>> old;
                    if (!flip23(T, i, made, old)) continue;
                    double qNew = 1e300;
                    for (int m : made) qNew = std::min(qNew, quality(m));
                    if (qNew > qOld + 1e-12) setRegion(made, reg), done = true, ++st.faceFlips;
                    else undo(made, old), --fs_.flips23, --fs_.undone;
                }
                if (done) ++changed;
                else
                    for (int x : v)
                        if (x >= firstFree) movers.insert(x);
            }
            for (int x : movers)
                if (smooth(x, region)) ++changed, ++st.moves;
            if (!changed) break;
        }
        return st;
    }
    struct FlipStats
    {
        std::size_t flips23 = 0, flips32 = 0, undone = 0;
    };
    const FlipStats& flipStats() const { return fs_; }

    // live tets containing vertex a
    std::vector<int> star(int a)
    {
        int t0 = hint_.size() > std::size_t(a) ? hint_[std::size_t(a)] : -1;
        if (t0 < 0 || !alive_[std::size_t(t0)] || !has(t0, a))
        {
            t0 = -1;
            for (std::size_t t = 0; t < alive_.size() && t0 < 0; ++t)
                if (alive_[t] && has(int(t), a)) t0 = int(t);
            if (t0 < 0) return {};
        }
        std::vector<int> out{t0};
        std::unordered_set<int> seen{t0};
        for (std::size_t k = 0; k < out.size(); ++k)
            for (int i = 0; i < 4; ++i)
            {
                if (tv_[4 * std::size_t(out[k]) + std::size_t(i)] == a) continue; // the face opposite a does not contain a
                const int u = tn_[4 * std::size_t(out[k]) + std::size_t(i)];
                if (u >= 0 && seen.insert(u).second) out.push_back(u);
            }
        return out;
    }
    bool hasEdge(int a, int b)
    {
        for (int t : star(a))
            if (has(t, b)) return true;
        return false;
    }
    bool hasFace(int a, int b, int c)
    {
        for (int t : star(a))
            if (has(t, b) && has(t, c)) return true;
        return false;
    }

    enum class Rec
    {
        Present,
        Recovered,
        Collinear, // a vertex lies on the open segment / inside the triangle: needs a split, not a flip
        Stuck
    };
    Rec recoverEdge(int a, int b)
    {
        if (hasEdge(a, b)) return Rec::Present;
        std::set<Tri> badF;
        std::set<std::uint64_t> badE;
        for (int iter = 0; iter < 400; ++iter)
        {
            const Crossing c = segmentCrossings(a, b);
            if (c.vertex) return Rec::Collinear;
            if (hasEdge(a, b)) return Rec::Recovered;
            if (c.count() == 0) return Rec::Stuck;
            auto better = [&] { return segmentCrossings(a, b).count() < c.count(); };
            bool tried = false;
            for (auto& [t, i] : c.faces)
            {
                const int* v = &tv_[4 * std::size_t(t)];
                const Tri k = tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]]);
                if (badF.count(k)) continue;
                tried = true;
                std::vector<int> made;
                std::vector<std::array<int, 4>> old;
                if (flip23(t, i, made, old))
                {
                    if (better()) badF.clear(), badE.clear();
                    else undo(made, old), badF.insert(k);
                }
                else badF.insert(k);
                break;
            }
            if (tried) continue;
            for (auto& [x, y] : c.edges)
            {
                if (badE.count(ekey(x, y))) continue;
                tried = true;
                if (removeEdge(x, y, better)) badF.clear(), badE.clear();
                else badE.insert(ekey(x, y));
                break;
            }
            if (!tried) return Rec::Stuck;
        }
        return hasEdge(a, b) ? Rec::Recovered : Rec::Stuck;
    }
    Rec recoverFace(int a, int b, int c)
    {
        if (hasFace(a, b, c)) return Rec::Present;
        std::set<std::uint64_t> badE;
        for (int iter = 0; iter < 400; ++iter)
        {
            const TriCrossing x = triangleCrossings(a, b, c);
            if (x.vertex) return Rec::Collinear;
            if (hasFace(a, b, c)) return Rec::Recovered;
            if (x.edges.empty()) return Rec::Stuck;
            auto better = [&] { return triangleCrossings(a, b, c).edges.size() < x.edges.size(); };
            bool tried = false;
            for (auto& [s, t] : x.edges)
            {
                if (badE.count(ekey(s, t))) continue;
                tried = true;
                if (removeEdge(s, t, better)) badE.clear();
                else badE.insert(ekey(s, t));
                break;
            }
            if (!tried) return Rec::Stuck;
        }
        return hasFace(a, b, c) ? Rec::Recovered : Rec::Stuck;
    }

  private:
    std::size_t n_;
    std::vector<double> p_;   // input points + 4 far vertices
    std::vector<int> tv_, tn_; // 4 vertices, 4 neighbours (-1: none) per tet
    std::vector<char> alive_;
    std::vector<int> free_;
    Stats st_;
    std::unordered_set<std::uint64_t> cEdge_;
    std::unordered_set<Tri, TriHash> cFace_;
    std::vector<int> hint_; // a live tet of each vertex (may be stale)
    FlipStats fs_;

    bool has(int t, int v) const
    {
        const int* x = &tv_[4 * std::size_t(t)];
        return x[0] == v || x[1] == v || x[2] == v || x[3] == v;
    }
    int slotOf(int u, int t) const
    {
        for (int j = 0; j < 4; ++j)
            if (tn_[4 * std::size_t(u) + std::size_t(j)] == t) return j;
        return -1;
    }
    // replace the tets 'old' by tets with the vertex lists 'nv' (positively oriented, same outer boundary); refuses if a
    // protected edge or face would disappear. 'made' receives the new tets, 'oldv' the old vertex lists (for undo).
    bool replace(const std::vector<int>& old, const std::vector<std::array<int, 4>>& nv, std::vector<int>& made, std::vector<std::array<int, 4>>& oldv)
    {
        std::unordered_set<Tri, TriHash> newF;
        std::unordered_set<std::uint64_t> newE;
        for (auto& v : nv)
        {
            for (int i = 0; i < 4; ++i) newF.insert(tkey(v[std::size_t(F[i][0])], v[std::size_t(F[i][1])], v[std::size_t(F[i][2])]));
            for (int i = 0; i < 4; ++i)
                for (int j = i + 1; j < 4; ++j) newE.insert(ekey(v[std::size_t(i)], v[std::size_t(j)]));
        }
        std::unordered_set<int> oldSet(old.begin(), old.end());
        // outer faces of the old set: key -> (outside tet, its slot)
        std::unordered_map<Tri, std::pair<int, int>, TriHash> outer;
        for (int t : old)
        {
            const int* v = &tv_[4 * std::size_t(t)];
            for (int i = 0; i < 4; ++i)
            {
                const Tri k = tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]]);
                const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                if (u >= 0 && oldSet.count(u)) continue;
                outer[k] = {u, u >= 0 ? slotOf(u, t) : -1};
                // an interior outer face must stay (same region); a hull face may change (open edge rings)
                if (u >= 0 && !newF.count(k)) return false;
            }
            for (int i = 0; i < 4; ++i)
            {
                const Tri k = tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]]);
                if (cFace_.count(k) && !newF.count(k)) return false;
                for (int j = i + 1; j < 4; ++j)
                    if (cEdge_.count(ekey(v[i], v[j])) && !newE.count(ekey(v[i], v[j]))) return false;
            }
        }
        oldv.clear();
        for (int t : old)
        {
            const int* v = &tv_[4 * std::size_t(t)];
            oldv.push_back({v[0], v[1], v[2], v[3]});
            alive_[std::size_t(t)] = 0;
        }
        made.clear();
        std::unordered_map<Tri, std::pair<int, int>, TriHash> inner;
        for (auto& v : nv)
        {
            const int t = newTet(v[0], v[1], v[2], v[3]);
            made.push_back(t);
            for (int i = 0; i < 4; ++i)
            {
                const Tri k = tkey(v[std::size_t(F[i][0])], v[std::size_t(F[i][1])], v[std::size_t(F[i][2])]);
                auto o = outer.find(k);
                if (o != outer.end())
                {
                    tn_[4 * std::size_t(t) + std::size_t(i)] = o->second.first;
                    if (o->second.first >= 0) tn_[4 * std::size_t(o->second.first) + std::size_t(o->second.second)] = t;
                    continue;
                }
                auto in = inner.find(k);
                if (in == inner.end()) inner.emplace(k, std::make_pair(t, i));
                else
                {
                    tn_[4 * std::size_t(t) + std::size_t(i)] = in->second.first;
                    tn_[4 * std::size_t(in->second.first) + std::size_t(in->second.second)] = t;
                    inner.erase(in);
                }
            }
        }
        for (int t : old) free_.push_back(t);
        return true;
    }
    void undo(const std::vector<int>& made, const std::vector<std::array<int, 4>>& oldv)
    {
        std::vector<int> m2;
        std::vector<std::array<int, 4>> o2;
        replace(made, oldv, m2, o2);
        ++fs_.undone;
    }
    // remove edge st when the best triangulation of its (closed) ring raises the worst quality of the ring tets
    bool improveEdge(int s, int t, std::vector<int>& region, int reg)
    {
        if (cEdge_.count(ekey(s, t))) return false;
        std::vector<int> T, V;
        if (!ring(s, t, T, V) || V.size() != T.size() || V.size() > 7) return false;
        double qOld = 1e300;
        for (int x : T)
        {
            if (std::size_t(x) >= region.size() || region[std::size_t(x)] != reg) return false;
            qOld = std::min(qOld, quality(x));
        }
        const int n = int(V.size());
        double bestQ = -1;
        std::vector<std::array<int, 4>> bestNv;
        for (int sigma : {1, -1})
        {
            std::vector<std::vector<double>> q(std::size_t(n), std::vector<double>(std::size_t(n), -1));
            std::vector<std::vector<int>> via(std::size_t(n), std::vector<int>(std::size_t(n), -1));
            for (int i = 0; i + 1 < n; ++i) q[std::size_t(i)][std::size_t(i + 1)] = 1e300;
            for (int len = 2; len < n; ++len)
                for (int i = 0; i + len < n; ++i)
                {
                    const int k = i + len;
                    for (int j = i + 1; j < k; ++j)
                    {
                        const double a = q[std::size_t(i)][std::size_t(j)], b = q[std::size_t(j)][std::size_t(k)];
                        if (a < 0 || b < 0) continue;
                        const int A = V[std::size_t(i)], B = V[std::size_t(j)], C = V[std::size_t(k)];
                        const double qs = sigma > 0 ? quality(A, B, C, s) : quality(B, A, C, s), qt = sigma > 0 ? quality(B, A, C, t) : quality(A, B, C, t);
                        if (!(qs > 0 && qt > 0)) continue;
                        const double m = std::min(std::min(a, b), std::min(qs, qt));
                        if (m > q[std::size_t(i)][std::size_t(k)]) q[std::size_t(i)][std::size_t(k)] = m, via[std::size_t(i)][std::size_t(k)] = j;
                    }
                }
            const double Q = q[0][std::size_t(n - 1)];
            if (Q <= bestQ) continue;
            std::vector<std::array<int, 4>> nv;
            std::vector<std::pair<int, int>> stack{{0, n - 1}};
            bool okAll = true;
            while (!stack.empty() && okAll)
            {
                auto [i, k] = stack.back();
                stack.pop_back();
                if (k - i < 2) continue;
                const int j = via[std::size_t(i)][std::size_t(k)];
                if (j < 0) { okAll = false; break; }
                std::array<int, 4> a{V[std::size_t(i)], V[std::size_t(j)], V[std::size_t(k)], s}, b{V[std::size_t(i)], V[std::size_t(j)], V[std::size_t(k)], t};
                if (!positive(a) || !positive(b)) { okAll = false; break; }
                nv.push_back(a), nv.push_back(b);
                stack.push_back({i, j}), stack.push_back({j, k});
            }
            if (okAll) bestQ = Q, bestNv = nv;
        }
        if (!(bestQ > qOld + 1e-12)) return false;
        std::vector<int> made;
        std::vector<std::array<int, 4>> old;
        if (!replace(T, bestNv, made, old)) return false;
        ++fs_.flips32;
        if (region.size() < alive_.size()) region.resize(alive_.size(), -1);
        for (int m : made) region[std::size_t(m)] = reg;
        return true;
    }
    // move free vertex x towards the centre of its star (several step lengths) when that raises the worst quality
    bool smooth(int x, std::vector<int>& region)
    {
        std::vector<int> S = star(x);
        if (S.empty()) return false;
        double qOld = 1e300, c[3] = {0, 0, 0};
        std::unordered_set<int> nb;
        for (int t : S)
        {
            if (std::size_t(t) >= region.size() || region[std::size_t(t)] < 0) return false;
            qOld = std::min(qOld, quality(t));
            for (int i = 0; i < 4; ++i)
            {
                const int v = tv_[4 * std::size_t(t) + std::size_t(i)];
                if (v != x && isFar(v)) return false;
                if (v != x) nb.insert(v);
            }
        }
        for (int v : nb)
            for (int k = 0; k < 3; ++k) c[k] += P(v)[k] / double(nb.size());
        double* p = &p_[3 * std::size_t(x)];
        const double o[3] = {p[0], p[1], p[2]};
        double bestQ = qOld, best[3] = {o[0], o[1], o[2]};
        for (double w : {1.0, 0.5, 0.25, 0.1})
        {
            for (int k = 0; k < 3; ++k) p[k] = o[k] + w * (c[k] - o[k]);
            double q = 1e300;
            for (int t : S) q = std::min(q, quality(t));
            if (q > bestQ + 1e-12) bestQ = q, best[0] = p[0], best[1] = p[1], best[2] = p[2];
        }
        p[0] = best[0], p[1] = best[1], p[2] = best[2];
        return bestQ > qOld + 1e-12;
    }
    // orient (a, b, c, d) positively; false if flat
    bool positive(std::array<int, 4>& v) const
    {
        const double o = pred::orient3d(P(v[0]), P(v[1]), P(v[2]), P(v[3]));
        if (o == 0) return false;
        if (o < 0) std::swap(v[0], v[1]);
        return true;
    }
    // 2-3 flip of face i of tet t: the two tets sharing it become three around the edge (apex, opposite apex)
    bool flip23(int t, int i, std::vector<int>& made, std::vector<std::array<int, 4>>& old)
    {
        const int u2 = tn_[4 * std::size_t(t) + std::size_t(i)];
        if (u2 < 0) return false;
        const int* v = &tv_[4 * std::size_t(t)];
        const int a = v[F[i][0]], b = v[F[i][1]], c = v[F[i][2]], p = v[i], q = opposite(u2, t);
        if (cFace_.count(tkey(a, b, c))) return false;
        // valid iff the segment pq crosses the triangle abc in its interior: the three new tets have one orientation
        std::array<int, 4> n1{a, b, p, q}, n2{b, c, p, q}, n3{c, a, p, q};
        const double o1 = pred::orient3d(P(a), P(b), P(p), P(q)), o2 = pred::orient3d(P(b), P(c), P(p), P(q)), o3 = pred::orient3d(P(c), P(a), P(p), P(q));
        if (!((o1 > 0 && o2 > 0 && o3 > 0) || (o1 < 0 && o2 < 0 && o3 < 0))) return false;
        if (!positive(n1) || !positive(n2) || !positive(n3)) return false;
        if (!replace({t, u2}, {n1, n2, n3}, made, old)) return false;
        ++fs_.flips23;
        return true;
    }
    // the tets around edge st in rotation order, and the ring vertices between them
    // the tets around edge st in rotation order and the ring vertices between them; on the boundary of the
    // tetrahedralization (after dropFar) the ring is open: n tets, n + 1 vertices from one boundary face to the other
    bool ring(int s, int t, std::vector<int>& tets, std::vector<int>& verts)
    {
        tets.clear(), verts.clear();
        int t0 = -1;
        for (int x : star(s))
            if (has(x, t))
            {
                t0 = x;
                break;
            }
        if (t0 < 0) return false;
        auto others = [&](int T, int& x, int& y) {
            const int* v = &tv_[4 * std::size_t(T)];
            int k = 0;
            for (int j = 0; j < 4; ++j)
                if (v[j] != s && v[j] != t) (k++ ? y : x) = v[j];
        };
        // from tet T = (s, t, from, to): cross the face opposite 'from' (it holds s, t, to); returns the next tet
        auto step = [&](int T, int from) {
            const int* v = &tv_[4 * std::size_t(T)];
            int slot = 0;
            while (v[slot] != from) ++slot;
            return tn_[4 * std::size_t(T) + std::size_t(slot)];
        };
        int x = -1, y = -1;
        others(t0, x, y);
        std::vector<int> fwdT{t0}, fwdV{x, y};
        bool closed = false;
        for (int cur = t0;;)
        {
            const int u = step(cur, fwdV[fwdV.size() - 2]);
            if (u < 0) break;
            if (u == t0)
            {
                closed = true;
                break;
            }
            int p = -1, q = -1;
            others(u, p, q);
            fwdV.push_back(p == fwdV.back() ? q : p);
            fwdT.push_back(u), cur = u;
            if (fwdT.size() > 64) return false;
        }
        if (closed)
        {
            tets = fwdT;
            verts.assign(fwdV.begin(), fwdV.end() - 1);
            return verts.size() == tets.size();
        }
        // open: walk the other way from t0 (cross the face opposite y)
        std::vector<int> bwdT, bwdV;
        int prevV = y, nearV = x;
        for (int cur = t0;;)
        {
            const int u = step(cur, prevV);
            if (u < 0) break;
            int p = -1, q = -1;
            others(u, p, q);
            const int z = p == nearV ? q : p;
            bwdT.push_back(u), bwdV.push_back(z);
            prevV = nearV, nearV = z, cur = u;
            if (bwdT.size() + fwdT.size() > 64) return false;
        }
        tets.assign(bwdT.rbegin(), bwdT.rend());
        tets.insert(tets.end(), fwdT.begin(), fwdT.end());
        verts.assign(bwdV.rbegin(), bwdV.rend());
        verts.insert(verts.end(), fwdV.begin(), fwdV.end());
        return verts.size() == tets.size() + 1;
    }
    // a triangulation of the ring polygon (verts, in rotation order around st) whose triangles all separate s from t
    bool ringTriangulation(int s, int t, const std::vector<int>& r, std::vector<std::array<int, 4>>& out)
    {
        const int n = int(r.size());
        for (int sigma : {1, -1})
        {
            // ok[i][k]: the sub-polygon r[i..k] can be triangulated; via[i][k]: the apex used
            std::vector<std::vector<char>> ok(std::size_t(n), std::vector<char>(std::size_t(n), 0));
            std::vector<std::vector<int>> via(std::size_t(n), std::vector<int>(std::size_t(n), -1));
            auto good = [&](int i, int j, int k) {
                const double os = pred::orient3d(P(r[std::size_t(i)]), P(r[std::size_t(j)]), P(r[std::size_t(k)]), P(s));
                const double ot = pred::orient3d(P(r[std::size_t(i)]), P(r[std::size_t(j)]), P(r[std::size_t(k)]), P(t));
                return (sigma > 0 ? os > 0 && ot < 0 : os < 0 && ot > 0);
            };
            for (int i = 0; i + 1 < n; ++i) ok[std::size_t(i)][std::size_t(i + 1)] = 1;
            for (int len = 2; len < n; ++len)
                for (int i = 0; i + len < n; ++i)
                {
                    const int k = i + len;
                    for (int j = i + 1; j < k && !ok[std::size_t(i)][std::size_t(k)]; ++j)
                        if (ok[std::size_t(i)][std::size_t(j)] && ok[std::size_t(j)][std::size_t(k)] && good(i, j, k)) ok[std::size_t(i)][std::size_t(k)] = 1, via[std::size_t(i)][std::size_t(k)] = j;
                }
            if (!ok[0][std::size_t(n - 1)]) continue;
            out.clear();
            std::vector<std::pair<int, int>> stack{{0, n - 1}};
            while (!stack.empty())
            {
                auto [i, k] = stack.back();
                stack.pop_back();
                if (k - i < 2) continue;
                const int j = via[std::size_t(i)][std::size_t(k)];
                std::array<int, 4> a{r[std::size_t(i)], r[std::size_t(j)], r[std::size_t(k)], s}, b{r[std::size_t(i)], r[std::size_t(j)], r[std::size_t(k)], t};
                if (!positive(a) || !positive(b)) return false;
                out.push_back(a), out.push_back(b);
                stack.push_back({i, j}), stack.push_back({j, k});
            }
            return true;
        }
        return false;
    }
    // remove edge st: 2-3 flips on faces around it lower its degree, at degree 3 a 3-2 flip removes it.
    // 'better' decides whether the final state is kept (else the last flip is undone).
    template <class Better> bool removeEdge(int s, int t, Better better)
    {
        if (cEdge_.count(ekey(s, t))) return false;
        for (int guard = 0; guard < 32; ++guard)
        {
            std::vector<int> tets, verts;
            if (!ring(s, t, tets, verts)) return false;
            std::vector<int> made;
            std::vector<std::array<int, 4>> old;
            // n -> 2(n-2) flip (n = 3: the 3-2 flip, n = 4: the 4-4 flip): triangulate the ring polygon so that every
            // triangle has s strictly on one side and t on the other, then tets (triangle, s) and (triangle, t)
            if (tets.size() <= 8)
            {
                std::vector<std::array<int, 4>> nv;
                if (ringTriangulation(s, t, verts, nv))
                {
                    if (!replace(tets, nv, made, old)) return false;
                    ++fs_.flips32;
                    if (better()) return true;
                    undo(made, old);
                    return false;
                }
            }
            // lower the degree: a 2-3 flip on one of the faces (s, t, ring vertex) between two tets of the ring
            bool done = false;
            for (std::size_t k = 0; k < tets.size() && !done; ++k)
            {
                const int T = tets[k];
                const int* v = &tv_[4 * std::size_t(T)];
                for (int i = 0; i < 4 && !done; ++i)
                {
                    if (v[i] == s || v[i] == t) continue; // faces containing s and t are opposite the other two vertices
                    const int u = tn_[4 * std::size_t(T) + std::size_t(i)];
                    if (u < 0 || std::find(tets.begin(), tets.end(), u) == tets.end()) continue;
                    done = flip23(T, i, made, old);
                }
            }
            if (!done) return false;
        }
        return false;
    }
    struct Crossing
    {
        std::vector<std::pair<int, int>> faces; // (tet, face) crossed in the interior
        std::vector<std::pair<int, int>> edges; // tet edges crossed
        bool vertex = false;
        std::size_t count() const { return faces.size() + edges.size(); }
    };
    // entities crossed by the open segment ab: walk from the star of a through crossed faces
    Crossing segmentCrossings(int a, int b)
    {
        Crossing c;
        std::vector<int> todo = star(a);
        std::unordered_set<int> seen(todo.begin(), todo.end());
        std::unordered_set<Tri, TriHash> faceSeen;
        std::unordered_set<std::uint64_t> edgeSeen;
        for (std::size_t k = 0; k < todo.size(); ++k)
        {
            const int t = todo[k];
            const int* v = &tv_[4 * std::size_t(t)];
            for (int i = 0; i < 4; ++i)
            {
                const int x = v[F[i][0]], y = v[F[i][1]], z = v[F[i][2]];
                if (x == a || y == a || z == a || x == b || y == b || z == b) continue;
                const double sa = pred::orient3d(P(x), P(y), P(z), P(a)), sb = pred::orient3d(P(x), P(y), P(z), P(b));
                if (!((sa > 0 && sb < 0) || (sa < 0 && sb > 0))) continue;
                const double s1 = pred::orient3d(P(a), P(b), P(x), P(y)), s2 = pred::orient3d(P(a), P(b), P(y), P(z)), s3 = pred::orient3d(P(a), P(b), P(z), P(x));
                const int pos = (s1 > 0) + (s2 > 0) + (s3 > 0), neg = (s1 < 0) + (s2 < 0) + (s3 < 0);
                if (pos && neg) continue; // misses the triangle
                const int zero = 3 - pos - neg;
                if (zero >= 2)
                {
                    c.vertex = true;
                    continue;
                }
                if (zero == 1)
                {
                    const int e0 = s1 == 0 ? x : s2 == 0 ? y : z, e1 = s1 == 0 ? y : s2 == 0 ? z : x;
                    if (edgeSeen.insert(ekey(e0, e1)).second) c.edges.push_back({e0, e1});
                }
                else if (faceSeen.insert(tkey(x, y, z)).second)
                    c.faces.push_back({t, i});
                const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                if (u >= 0 && seen.insert(u).second) todo.push_back(u);
                // an edge crossing: the tets around it are reached through its other faces
            }
        }
        return c;
    }
    struct TriCrossing
    {
        std::vector<std::pair<int, int>> edges; // tet edges crossing the triangle interior
        bool vertex = false;
    };
    TriCrossing triangleCrossings(int a, int b, int c)
    {
        TriCrossing r;
        std::vector<int> todo;
        std::unordered_set<int> seen;
        for (int t : star(a))
            if ((has(t, b) || has(t, c)) && seen.insert(t).second) todo.push_back(t);
        for (int t : star(b))
            if (has(t, c) && seen.insert(t).second) todo.push_back(t);
        std::unordered_set<std::uint64_t> edgeSeen;
        for (std::size_t k = 0; k < todo.size(); ++k)
        {
            const int t = todo[k];
            const int* v = &tv_[4 * std::size_t(t)];
            bool hit = false;
            for (int i = 0; i < 4; ++i)
            {
                for (int j = i + 1; j < 4; ++j)
                {
                    const int s = v[i], u = v[j];
                    if (s == a || s == b || s == c || u == a || u == b || u == c) continue;
                    const double ss = pred::orient3d(P(a), P(b), P(c), P(s)), su = pred::orient3d(P(a), P(b), P(c), P(u));
                    if (!((ss > 0 && su < 0) || (ss < 0 && su > 0))) continue;
                    const double s1 = pred::orient3d(P(s), P(u), P(a), P(b)), s2 = pred::orient3d(P(s), P(u), P(b), P(c)), s3 = pred::orient3d(P(s), P(u), P(c), P(a));
                    if ((s1 > 0 && s2 > 0 && s3 > 0) || (s1 < 0 && s2 < 0 && s3 < 0))
                    {
                        hit = true;
                        if (edgeSeen.insert(ekey(s, u)).second) r.edges.push_back({s, u});
                    }
                    else if (s1 == 0 || s2 == 0 || s3 == 0)
                    {
                        const int pos = (s1 > 0) + (s2 > 0) + (s3 > 0), neg = (s1 < 0) + (s2 < 0) + (s3 < 0);
                        if (!(pos && neg)) r.vertex = true, hit = true; // through an edge / vertex of the triangle: degenerate
                    }
                }
            }
            if (!hit) continue; // only tets meeting the triangle lead further
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                if (u >= 0 && seen.insert(u).second) todo.push_back(u);
            }
        }
        return r;
    }

    int last_ = 0;
    std::mt19937_64 rng_{12345};
    std::uint64_t walkRng_ = 0x9E3779B97F4A7C15ull; // xorshift for the walk's face order (cheaper than rng_)
    // insertion scratch (no allocation per point): cavity marks by stamp, cavity list, boundary faces, edge pairing
    struct BF
    {
        int a, b, c, outside;
    };
    std::vector<unsigned> mark_;
    unsigned stamp_ = 0;
    std::vector<int> cavBuf_;
    std::vector<BF> bndBuf_;
    std::vector<std::pair<std::uint64_t, int>> pairBuf_; // (edge key, 4 * tet + face)

    const double* P(int v) const { return &p_[3 * std::size_t(v)]; }
    int opposite(int u, int t) const // the vertex of u not on its face shared with t
    {
        for (int j = 0; j < 4; ++j)
            if (tn_[4 * std::size_t(u) + std::size_t(j)] == t) return tv_[4 * std::size_t(u) + std::size_t(j)];
        return -1;
    }
    int newTet(int a, int b, int c, int d)
    {
        int t;
        if (!free_.empty()) t = free_.back(), free_.pop_back(), alive_[std::size_t(t)] = 1;
        else t = int(alive_.size()), alive_.push_back(1), tv_.resize(tv_.size() + 4), tn_.resize(tn_.size() + 4);
        tv_[4 * std::size_t(t)] = a, tv_[4 * std::size_t(t) + 1] = b, tv_[4 * std::size_t(t) + 2] = c, tv_[4 * std::size_t(t) + 3] = d;
        for (int i = 0; i < 4; ++i) tn_[4 * std::size_t(t) + std::size_t(i)] = -1;
        for (int v : {a, b, c, d})
        {
            if (hint_.size() <= std::size_t(v)) hint_.resize(std::size_t(v) + 1, -1);
            hint_[std::size_t(v)] = t;
        }
        return t;
    }

    void build()
    {
        const auto t0 = std::chrono::steady_clock::now();
        if (n_ == 0) return;
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (std::size_t i = 0; i < n_; ++i)
            for (int k = 0; k < 3; ++k) lo[k] = std::min(lo[k], p_[3 * i + std::size_t(k)]), hi[k] = std::max(hi[k], p_[3 * i + std::size_t(k)]);
        const double c[3] = {(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2};
        const double L = std::max({hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2], 1e-300}) * 1e3;
        // far tetrahedron (regular-ish) around the box
        const double farP[4][3] = {{c[0] + L, c[1] + L, c[2] + L}, {c[0] - L, c[1] - L, c[2] + L}, {c[0] - L, c[1] + L, c[2] - L}, {c[0] + L, c[1] - L, c[2] - L}};
        for (auto& f : farP) p_.insert(p_.end(), f, f + 3);
        const int a = int(n_), b = a + 1, cc = a + 2, d = a + 3;
        last_ = pred::orient3d(P(a), P(b), P(cc), P(d)) > 0 ? newTet(a, b, cc, d) : newTet(a, cc, b, d);
        for (int v : order()) insert(v);
        st_.seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    }

    // BRIO: random rounds of doubling size, each round in Morton order
    std::vector<int> order()
    {
        std::vector<int> idx(n_);
        for (std::size_t i = 0; i < n_; ++i) idx[i] = int(i);
        std::shuffle(idx.begin(), idx.end(), rng_);
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (std::size_t i = 0; i < n_; ++i)
            for (int k = 0; k < 3; ++k) lo[k] = std::min(lo[k], p_[3 * i + std::size_t(k)]), hi[k] = std::max(hi[k], p_[3 * i + std::size_t(k)]);
        auto morton = [&](int v) {
            std::uint64_t code = 0;
            std::uint32_t q[3];
            for (int k = 0; k < 3; ++k)
            {
                const double s = hi[k] > lo[k] ? (P(v)[k] - lo[k]) / (hi[k] - lo[k]) : 0.0;
                q[k] = std::uint32_t(std::min(1.0, std::max(0.0, s)) * 2097151.0);
            }
            for (int bit = 20; bit >= 0; --bit)
                for (int k = 0; k < 3; ++k) code = code << 1 | ((q[k] >> bit) & 1u);
            return code;
        };
        std::vector<std::uint64_t> key(n_);
        for (std::size_t i = 0; i < n_; ++i) key[std::size_t(idx[i])] = morton(idx[i]);
        // round boundaries n/2^m, ..., n/4, n/2, n (first round at most 8 points)
        std::vector<std::size_t> cut{n_};
        while (cut.back() > 8) cut.push_back(cut.back() / 2);
        cut.push_back(0);
        std::reverse(cut.begin(), cut.end());
        for (std::size_t j = 0; j + 1 < cut.size(); ++j)
            std::sort(idx.begin() + long(cut[j]), idx.begin() + long(cut[j + 1]), [&](int x, int y) { return key[std::size_t(x)] < key[std::size_t(y)]; });
        return idx;
    }

    // walk from the last tet towards p; returns the tet containing p (on its boundary counts)
    int locate(const double* p)
    {
        int t = last_;
        if (t < 0 || std::size_t(t) >= alive_.size() || !alive_[std::size_t(t)])
        {
            t = -1;
            for (std::size_t k = 0; k < alive_.size() && t < 0; ++k)
                if (alive_[k]) t = int(k);
            if (t < 0) return -1;
        }
        auto inside = [&](int T) {
            const int* v = &tv_[4 * std::size_t(T)];
            for (int i = 0; i < 4; ++i)
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), p) < 0) return false;
            return true;
        };
        std::size_t guard = 0;
        while (true)
        {
            walkRng_ ^= walkRng_ << 13, walkRng_ ^= walkRng_ >> 7, walkRng_ ^= walkRng_ << 17;
            const int r = int(walkRng_ >> 32 & 3);
            int next = -1;
            bool blocked = false;
            for (int k = 0; k < 4 && next < 0; ++k)
            {
                const int i = (r + k) & 3;
                const int* v = &tv_[4 * std::size_t(t)];
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), p) < 0)
                {
                    next = tn_[4 * std::size_t(t) + std::size_t(i)];
                    blocked = blocked || next < 0;
                }
            }
            if (next < 0 && !blocked) return t;
            ++guard;
            // the walk is exact in a convex triangulation; after dropFar the hull is the domain's and may be
            // concave (the walk leaves it or circles): search all tets
            if (next < 0 || guard > 20000)
            {
                for (std::size_t k = 0; k < alive_.size(); ++k)
                    if (alive_[k] && inside(int(k))) return int(k);
                return t; // outside every tet
            }
            t = next, ++st_.walkSteps;
        }
    }

    bool conflict(int t, const double* p) const
    {
        const int* v = &tv_[4 * std::size_t(t)];
        return pred::insphere(P(v[0]), P(v[1]), P(v[2]), P(v[3]), p) > 0;
    }

    // Bowyer-Watson insertion; with protected entities (boundary recovery) the cavity does not cross a protected face
    // and must keep every protected edge, else nothing changes and false is returned
    bool insert(int pv)
    {
        const double* p = P(pv);
        const int t0 = locate(p);
        if (t0 < 0) return false;
        for (int i = 0; i < 4; ++i) // outside the (dropFar-trimmed) triangulation: not inserted
            if (pred::orient3d(P(tv_[4 * std::size_t(t0) + std::size_t(F[i][0])]), P(tv_[4 * std::size_t(t0) + std::size_t(F[i][1])]),
                               P(tv_[4 * std::size_t(t0) + std::size_t(F[i][2])]), p) < 0)
                return false;
        for (int i = 0; i < 4; ++i)
        {
            const double* q = P(tv_[4 * std::size_t(t0) + std::size_t(i)]);
            if (q[0] == p[0] && q[1] == p[1] && q[2] == p[2])
            {
                ++st_.duplicates;
                return false;
            }
        }
        const bool constrained = !cFace_.empty() || !cEdge_.empty();
        auto protectedFace = [&](int t, int i) {
            if (!constrained) return false;
            const int* v = &tv_[4 * std::size_t(t)];
            return cFace_.count(tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]])) > 0;
        };
        // cavity: tets whose circumsphere contains p, connected to t0
        if (mark_.size() < alive_.size()) mark_.resize(alive_.size() + alive_.size() / 2 + 16, 0);
        if (++stamp_ == 0) std::fill(mark_.begin(), mark_.end(), 0u), stamp_ = 1;
        const unsigned stamp = stamp_;
        auto inCav = [&](int u) { return std::size_t(u) < mark_.size() && mark_[std::size_t(u)] == stamp; };
        auto addCav = [&](int u) { mark_[std::size_t(u)] = stamp; };
        std::vector<int>& cav = cavBuf_;
        cav.assign(1, t0), addCav(t0);
        for (std::size_t k = 0; k < cav.size(); ++k)
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * std::size_t(cav[k]) + std::size_t(i)];
                if (u >= 0 && !inCav(u) && !protectedFace(cav[k], i) && conflict(u, p)) addCav(u), cav.push_back(u);
            }
        // star-shaped from p: every boundary face strictly faces p, else take the tet behind it into the cavity
        std::vector<BF>& bnd = bndBuf_;
        while (true)
        {
            bnd.clear();
            int grow = -1;
            for (int t : cav)
            {
                for (int i = 0; i < 4 && grow < 0; ++i)
                {
                    const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                    if (u >= 0 && inCav(u)) continue;
                    const int* v = &tv_[4 * std::size_t(t)];
                    const int a = v[F[i][0]], b = v[F[i][1]], c = v[F[i][2]];
                    // the face seen from inside t is (a, c, b); the new tet (a, c, b, p)... keep t's orientation:
                    // orient3d(a, b, c, v_i) > 0, so p must lie on the same side: orient3d(a, b, c, p) > 0
                    if (pred::orient3d(P(a), P(b), P(c), p) > 0) bnd.push_back({a, b, c, u});
                    else if (u >= 0 && !protectedFace(t, i)) grow = u;
                    else return false; // p outside the tetrahedralization, or behind a protected face
                }
                if (grow >= 0) break;
            }
            if (grow < 0) break;
            addCav(grow), cav.push_back(grow), ++st_.cavityGrown;
        }
        if (constrained && !cEdge_.empty())
        {
            // a protected edge inside the cavity would disappear: it must lie on the cavity boundary
            std::unordered_set<std::uint64_t> onB;
            for (const BF& f : bnd) onB.insert(ekey(f.a, f.b)), onB.insert(ekey(f.b, f.c)), onB.insert(ekey(f.c, f.a));
            for (int t : cav)
            {
                const int* v = &tv_[4 * std::size_t(t)];
                for (int i = 0; i < 4; ++i)
                    for (int j = i + 1; j < 4; ++j)
                        if (cEdge_.count(ekey(v[i], v[j])) && !onB.count(ekey(v[i], v[j]))) return false;
            }
        }
        st_.cavityTets += cav.size();
        for (int t : cav) alive_[std::size_t(t)] = 0; // their slots are reused only after the new tets are linked
        // new tets (a, b, c, p): face 3 = (a, b, c) towards the outside tet; faces 0-2 (through p) are paired by edge
        // afterwards (each cavity boundary edge belongs to exactly two new tets)
        std::vector<std::pair<std::uint64_t, int>>& pairs = pairBuf_;
        pairs.clear();
        auto key = [](int x, int y) { return x < y ? (std::uint64_t(std::uint32_t(x)) << 32) | std::uint32_t(y) : (std::uint64_t(std::uint32_t(y)) << 32) | std::uint32_t(x); };
        for (const BF& f : bnd)
        {
            const int t = newTet(f.a, f.b, f.c, pv);
            tn_[4 * std::size_t(t) + 3] = f.outside;
            if (f.outside >= 0)
                for (int j = 0; j < 4; ++j)
                {
                    const int w = tn_[4 * std::size_t(f.outside) + std::size_t(j)];
                    if (w >= 0 && !alive_[std::size_t(w)] && inCav(w))
                    {
                        // the outside tet's face towards the cavity: the one made of a, b, c
                        const int* ov = &tv_[4 * std::size_t(f.outside)];
                        const int opp = ov[j];
                        if (opp != f.a && opp != f.b && opp != f.c) tn_[4 * std::size_t(f.outside) + std::size_t(j)] = t;
                    }
                }
            // faces 0, 1, 2 contain p: face i is opposite vertex i of (a, b, c), i.e. made of the other two + p
            const int vv[3] = {f.a, f.b, f.c};
            for (int i = 0; i < 3; ++i) pairs.push_back({key(vv[(i + 1) % 3], vv[(i + 2) % 3]), 4 * t + i});
            last_ = t;
        }
        std::sort(pairs.begin(), pairs.end());
        for (std::size_t k = 0; k + 1 < pairs.size(); ++k)
            if (pairs[k].first == pairs[k + 1].first)
            {
                const int x = pairs[k].second, y = pairs[k + 1].second;
                tn_[std::size_t(x)] = y / 4, tn_[std::size_t(y)] = x / 4;
                ++k;
            }
        for (int t : cav) free_.push_back(t);
        ++st_.inserted;
        return true;
    }
};

// ---- boundary conformity harvest: which input triangles and edges are faces / edges of the Delaunay tetrahedralization
struct ConformityReport
{
    std::size_t points = 0, tets = 0, duplicates = 0;
    std::size_t triangles = 0, missingTriangles = 0, edges = 0, missingEdges = 0;
    std::size_t embeddedEdges = 0, missingEmbeddedEdges = 0;
    std::size_t nonDelaunay = 0;
    bool structureOk = false;
    std::string why;
    double seconds = 0, cavityMean = 0, walkMean = 0;
    std::vector<int> worstFaces; // faces with the most missing triangles (first few)
    // boundary recovery by flips (recover = true)
    bool recovered = false;
    std::size_t steiner = 0, edgeRec = 0, edgeCol = 0, edgeStuck = 0, faceRec = 0, faceCol = 0, faceStuck = 0, flips = 0, undone = 0;
    bool structureAfter = false;
    double recoverSeconds = 0;
};

inline ConformityReport harvestConformity(const TetInput& in, Delaunay3& dt, bool checkDelaunay, bool recover)
{
    ConformityReport r;
    r.points = in.numPoints(), r.duplicates = dt.stats().duplicates, r.seconds = dt.stats().seconds;
    r.cavityMean = dt.stats().inserted ? double(dt.stats().cavityTets) / double(dt.stats().inserted) : 0;
    r.walkMean = dt.stats().inserted ? double(dt.stats().walkSteps) / double(dt.stats().inserted) : 0;
    r.structureOk = dt.valid(&r.why);
    if (checkDelaunay) r.nonDelaunay = dt.nonDelaunayFaces();
    auto k2 = [](int a, int b) { return a < b ? (std::uint64_t(std::uint32_t(a)) << 32) | std::uint32_t(b) : (std::uint64_t(std::uint32_t(b)) << 32) | std::uint32_t(a); };
    struct H
    {
        std::size_t operator()(const std::array<int, 3>& a) const { return std::size_t(a[0]) * 73856093u ^ std::size_t(a[1]) * 19349663u ^ std::size_t(a[2]) * 83492791u; }
    };
    // E / T: the input edges / triangles present in the tets (looked up in the small input sets, not a set of all tets)
    std::unordered_set<std::uint64_t> QE, E;
    std::unordered_set<std::array<int, 3>, H> QT, T;
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        std::array<int, 3> f{in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]};
        for (int k = 0; k < 3; ++k) QE.insert(k2(f[std::size_t(k)], f[std::size_t((k + 1) % 3)]));
        std::sort(f.begin(), f.end());
        QT.insert(f);
    }
    for (const TetVolume& v : in.volumes)
        for (auto& [a, b] : v.embeddedEdges) QE.insert(k2(a, b));
    auto scanEdges = [&] {
        dt.forEachTet([&](const int* v) {
            for (int i = 0; i < 4; ++i)
                for (int j = i + 1; j < 4; ++j)
                {
                    const std::uint64_t e = k2(v[i], v[j]);
                    if (QE.count(e)) E.insert(e);
                }
        });
    };
    auto scanFaces = [&] {
        dt.forEachTet([&](const int* v) {
            for (int i = 0; i < 4; ++i)
            {
                std::array<int, 3> f{v[Delaunay3::F[i][0]], v[Delaunay3::F[i][1]], v[Delaunay3::F[i][2]]};
                std::sort(f.begin(), f.end());
                if (QT.count(f)) T.insert(f);
            }
        });
    };
    dt.forEachTet([&](const int*) { ++r.tets; });
    scanEdges(), scanFaces();
    std::unordered_set<std::uint64_t> inEdges;
    std::map<int, std::size_t> missByFace;
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        std::array<int, 3> f{in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]};
        for (int k = 0; k < 3; ++k) inEdges.insert(k2(f[std::size_t(k)], f[std::size_t((k + 1) % 3)]));
        std::sort(f.begin(), f.end());
        ++r.triangles;
        if (!T.count(f)) ++r.missingTriangles, ++missByFace[in.triFace[t]];
    }
    r.edges = inEdges.size();
    for (auto e : inEdges) r.missingEdges += !E.count(e);
    for (const TetVolume& v : in.volumes)
        for (auto& [a, b] : v.embeddedEdges) ++r.embeddedEdges, r.missingEmbeddedEdges += !E.count(k2(a, b));
    std::vector<std::pair<std::size_t, int>> w;
    for (auto& [f, n] : missByFace) w.push_back({n, f});
    std::sort(w.rbegin(), w.rend());
    for (std::size_t i = 0; i < w.size() && i < 5; ++i) r.worstFaces.push_back(w[i].second);
    if (!recover) return r;
    // recovery: protect what is there, then edges, then triangles
    const auto t0 = std::chrono::steady_clock::now();
    r.recovered = true;
    dt.dropFar();
    std::vector<std::pair<int, int>> edges;
    for (auto e : inEdges) edges.push_back({int(e >> 32), int(e & 0xffffffffu)});
    for (const TetVolume& v : in.volumes)
        for (auto& e : v.embeddedEdges) edges.push_back(e);
    std::sort(edges.begin(), edges.end());
    edges.erase(std::unique(edges.begin(), edges.end()), edges.end());
    for (auto& [a, b] : edges)
        if (E.count(k2(a, b))) dt.protectEdge(a, b);
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        std::array<int, 3> f{in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]};
        std::sort(f.begin(), f.end());
        if (T.count(f)) dt.protectFace(f[0], f[1], f[2]);
    }
    // only the missing edges and triangles are worked on (the others are protected above); hasEdge walks a star
    std::vector<std::pair<int, int>> missE;
    for (auto& e : edges)
        if (!E.count(k2(e.first, e.second))) missE.push_back(e);
    std::vector<std::size_t> missT;
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        std::array<int, 3> f{in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]};
        std::sort(f.begin(), f.end());
        if (!T.count(f)) missT.push_back(t);
    }
    for (int pass = 0; pass < 3; ++pass)
        for (auto& [a, b] : missE)
        {
            if (dt.hasEdge(a, b))
            {
                dt.protectEdge(a, b);
                continue;
            }
            const auto res = dt.recoverEdge(a, b);
            if (res == Delaunay3::Rec::Recovered) dt.protectEdge(a, b), ++r.edgeRec;
        }
    // interior Steiner points for what the flips left: a point just inside the domain beside the missing edge (offset
    // from its midpoint along the inward normal of its two input triangles); the surface is not touched
    {
        std::map<int, bool> outward;
        for (const TetVolume& v : in.volumes)
            for (auto& [f, o] : v.faces) outward.emplace(f, o);
        std::unordered_map<std::uint64_t, std::array<double, 3>> inward;
        for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
        {
            const int a = in.tri[3 * t], b = in.tri[3 * t + 1], c = in.tri[3 * t + 2];
            const double *A = &in.xyz[std::size_t(3 * a)], *B = &in.xyz[std::size_t(3 * b)], *C = &in.xyz[std::size_t(3 * c)];
            const double u[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]}, w[3] = {C[0] - A[0], C[1] - A[1], C[2] - A[2]};
            double n[3] = {u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]};
            const double l = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
            if (l <= 0) continue;
            auto it = outward.find(in.triFace[t]);
            const double sg = (it == outward.end() || it->second) ? -1.0 / l : 1.0 / l; // inward
            for (int k = 0; k < 3; ++k)
            {
                auto& d = inward[k2(in.tri[3 * t + std::size_t(k)], in.tri[3 * t + std::size_t((k + 1) % 3)])];
                for (int q = 0; q < 3; ++q) d[std::size_t(q)] += sg * n[q];
            }
        }
        for (int pass = 0; pass < 2; ++pass)
            for (auto& [a, b] : missE)
            {
                if (dt.hasEdge(a, b)) continue;
                auto it = inward.find(k2(a, b));
                if (it == inward.end()) continue;
                const double *A = &in.xyz[std::size_t(3 * a)], *B = &in.xyz[std::size_t(3 * b)];
                const double L = std::sqrt((B[0] - A[0]) * (B[0] - A[0]) + (B[1] - A[1]) * (B[1] - A[1]) + (B[2] - A[2]) * (B[2] - A[2]));
                auto d = it->second;
                const double dl = std::sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
                if (dl <= 0 || L <= 0) continue;
                // beside the midpoint first, then beside the thirds and closer in (a point that leaves the ring
                // polygon around a crossing edge without a separating triangulation is followed by another one)
                static const double cand[][2] = {{0.5, 0.25}, {0.5, 0.12}, {0.5, 0.45}, {0.33, 0.2}, {0.67, 0.2}, {0.5, 0.06}, {0.25, 0.1}, {0.75, 0.1}};
                for (auto& [along, frac] : cand)
                {
                    const double x = A[0] + (B[0] - A[0]) * along + d[0] / dl * frac * L, y = A[1] + (B[1] - A[1]) * along + d[1] / dl * frac * L,
                                 z = A[2] + (B[2] - A[2]) * along + d[2] / dl * frac * L;
                    if (dt.addSteiner(x, y, z) < 0) continue;
                    ++r.steiner;
                    if (dt.recoverEdge(a, b) == Delaunay3::Rec::Recovered || dt.hasEdge(a, b))
                    {
                        dt.protectEdge(a, b), ++r.edgeRec;
                        break;
                    }
                }
            }
    }
    // final check over all edges and triangles from one pass over the tets
    E.clear(), T.clear();
    scanEdges();
    for (auto& [a, b] : edges)
        if (!E.count(k2(a, b)) && !dt.hasEdge(a, b)) (dt.recoverEdge(a, b) == Delaunay3::Rec::Collinear ? r.edgeCol : r.edgeStuck)++;
    for (int pass = 0; pass < 3; ++pass)
        for (std::size_t t : missT)
        {
            const int a = in.tri[3 * t], b = in.tri[3 * t + 1], c = in.tri[3 * t + 2];
            if (dt.hasFace(a, b, c))
            {
                dt.protectFace(a, b, c);
                continue;
            }
            if (!dt.hasEdge(a, b) || !dt.hasEdge(b, c) || !dt.hasEdge(c, a)) continue;
            if (dt.recoverFace(a, b, c) == Delaunay3::Rec::Recovered) dt.protectFace(a, b, c), ++r.faceRec;
        }
    scanFaces();
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        const int a = in.tri[3 * t], b = in.tri[3 * t + 1], c = in.tri[3 * t + 2];
        std::array<int, 3> f{a, b, c};
        std::sort(f.begin(), f.end());
        if (T.count(f)) continue;
        if (dt.hasEdge(a, b) && dt.hasEdge(b, c) && dt.hasEdge(c, a) && dt.recoverFace(a, b, c) == Delaunay3::Rec::Collinear) ++r.faceCol;
        else ++r.faceStuck;
    }
    r.flips = dt.flipStats().flips23 + dt.flipStats().flips32, r.undone = dt.flipStats().undone;
    r.structureAfter = dt.valid(&r.why);
    r.recoverSeconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return r;
}

inline ConformityReport harvestConformity(const TetInput& in, bool checkDelaunay = false, bool recover = false)
{
    Delaunay3 dt(in.xyz);
    return harvestConformity(in, dt, checkDelaunay, recover);
}

inline void printConformity(const char* model, const ConformityReport& r, const std::vector<TetFailure>& closed)
{
    std::fprintf(stderr,
                 "[MIMESH-TET] %s: %zu nokta (%zu cift), %zu tet, %.3f s; sinir ucgeni %zu / eksik %zu (%.2f%%), kenar %zu / eksik %zu (%.2f%%), gomulu kenar %zu / "
                 "eksik %zu; yapi %s%s; kapali olmayan hacim %zu\n",
                 model, r.points, r.duplicates, r.tets, r.seconds, r.triangles, r.missingTriangles, r.triangles ? 100.0 * double(r.missingTriangles) / double(r.triangles) : 0.0,
                 r.edges, r.missingEdges, r.edges ? 100.0 * double(r.missingEdges) / double(r.edges) : 0.0, r.embeddedEdges, r.missingEmbeddedEdges,
                 r.structureOk ? "gecerli" : "HATALI ", r.structureOk ? "" : r.why.c_str(), closed.size());
    if (r.recovered)
        std::fprintf(stderr,
                     "[MIMESH-TET] %s sinir kurtarma: kenar %zu kurtarildi, kalan %zu (%zu dogrusal nokta); ucgen %zu kurtarildi, kalan %zu (%zu duzlemsel); %zu takas "
                     "(%zu geri alindi), %zu ic Steiner noktasi, %.3f s; yapi %s\n",
                     model, r.edgeRec, r.edgeCol + r.edgeStuck, r.edgeCol, r.faceRec, r.faceCol + r.faceStuck, r.faceCol, r.flips, r.undone, r.steiner, r.recoverSeconds,
                     r.structureAfter ? "gecerli" : "HATALI");
    if (!r.worstFaces.empty())
    {
        std::fprintf(stderr, "[MIMESH-TET] en cok eksik ucgenli yuzler:");
        for (int f : r.worstFaces) std::fprintf(stderr, " %d", f);
        std::fprintf(stderr, "\n");
    }
}

}} // namespace pm::mimesh
