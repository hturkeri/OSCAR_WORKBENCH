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
#include <cstdint>
#include <cstdio>
#include <random>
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
    bool isFar(int v) const { return v >= int(n_); }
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

  private:
    std::size_t n_;
    std::vector<double> p_;   // input points + 4 far vertices
    std::vector<int> tv_, tn_; // 4 vertices, 4 neighbours (-1: none) per tet
    std::vector<char> alive_;
    std::vector<int> free_;
    Stats st_;
    int last_ = 0;
    std::mt19937_64 rng_{12345};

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
        const double far[4][3] = {{c[0] + L, c[1] + L, c[2] + L}, {c[0] - L, c[1] - L, c[2] + L}, {c[0] - L, c[1] + L, c[2] - L}, {c[0] + L, c[1] - L, c[2] - L}};
        for (auto& f : far) p_.insert(p_.end(), f, f + 3);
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
        std::size_t guard = 0;
        while (true)
        {
            const int r = int(rng_() & 3);
            int next = -1;
            for (int k = 0; k < 4 && next < 0; ++k)
            {
                const int i = (r + k) & 3;
                const int* v = &tv_[4 * std::size_t(t)];
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), p) < 0) next = tn_[4 * std::size_t(t) + std::size_t(i)];
            }
            if (next < 0) return t;
            t = next, ++st_.walkSteps;
            if (++guard > 4 * alive_.size() + 100) return t; // cannot happen with exact predicates; safety
        }
    }

    bool conflict(int t, const double* p) const
    {
        const int* v = &tv_[4 * std::size_t(t)];
        return pred::insphere(P(v[0]), P(v[1]), P(v[2]), P(v[3]), p) > 0;
    }

    void insert(int pv)
    {
        const double* p = P(pv);
        const int t0 = locate(p);
        for (int i = 0; i < 4; ++i)
        {
            const double* q = P(tv_[4 * std::size_t(t0) + std::size_t(i)]);
            if (q[0] == p[0] && q[1] == p[1] && q[2] == p[2])
            {
                ++st_.duplicates;
                return;
            }
        }
        // cavity: tets whose circumsphere contains p, connected to t0
        std::vector<int> cav{t0};
        std::unordered_set<int> in{t0};
        for (std::size_t k = 0; k < cav.size(); ++k)
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * std::size_t(cav[k]) + std::size_t(i)];
                if (u >= 0 && !in.count(u) && conflict(u, p)) in.insert(u), cav.push_back(u);
            }
        // star-shaped from p: every boundary face strictly faces p, else take the tet behind it into the cavity
        struct BF
        {
            int a, b, c, outside;
        };
        std::vector<BF> bnd;
        while (true)
        {
            bnd.clear();
            int grow = -1;
            for (int t : cav)
            {
                for (int i = 0; i < 4 && grow < 0; ++i)
                {
                    const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                    if (u >= 0 && in.count(u)) continue;
                    const int* v = &tv_[4 * std::size_t(t)];
                    const int a = v[F[i][0]], b = v[F[i][1]], c = v[F[i][2]];
                    // the face seen from inside t is (a, c, b); the new tet (a, c, b, p)... keep t's orientation:
                    // orient3d(a, b, c, v_i) > 0, so p must lie on the same side: orient3d(a, b, c, p) > 0
                    if (pred::orient3d(P(a), P(b), P(c), p) > 0) bnd.push_back({a, b, c, u});
                    else if (u >= 0) grow = u;
                    else return void(++st_.duplicates); // p outside the far tetrahedron: cannot happen
                }
                if (grow >= 0) break;
            }
            if (grow < 0) break;
            in.insert(grow), cav.push_back(grow), ++st_.cavityGrown;
        }
        st_.cavityTets += cav.size();
        for (int t : cav) alive_[std::size_t(t)] = 0; // their slots are reused only after the new tets are linked
        // new tets (a, b, c, p): face 3 = (a, b, c) towards the outside tet
        std::unordered_map<std::uint64_t, std::pair<int, int>> edgeFace; // edge -> (tet, face) of the first new tet
        auto key = [](int x, int y) { return x < y ? (std::uint64_t(std::uint32_t(x)) << 32) | std::uint32_t(y) : (std::uint64_t(std::uint32_t(y)) << 32) | std::uint32_t(x); };
        for (const BF& f : bnd)
        {
            const int t = newTet(f.a, f.b, f.c, pv);
            tn_[4 * std::size_t(t) + 3] = f.outside;
            if (f.outside >= 0)
                for (int j = 0; j < 4; ++j)
                {
                    const int w = tn_[4 * std::size_t(f.outside) + std::size_t(j)];
                    if (w >= 0 && !alive_[std::size_t(w)] && in.count(w))
                    {
                        // the outside tet's face towards the cavity: the one made of a, b, c
                        const int* ov = &tv_[4 * std::size_t(f.outside)];
                        const int opp = ov[j];
                        if (opp != f.a && opp != f.b && opp != f.c) tn_[4 * std::size_t(f.outside) + std::size_t(j)] = t;
                    }
                }
            // faces 0, 1, 2 contain p: face i is opposite vertex i of (a, b, c), i.e. made of the other two + p
            const int vv[3] = {f.a, f.b, f.c};
            for (int i = 0; i < 3; ++i)
            {
                const std::uint64_t k = key(vv[(i + 1) % 3], vv[(i + 2) % 3]);
                auto it = edgeFace.find(k);
                if (it == edgeFace.end()) edgeFace.emplace(k, std::make_pair(t, i));
                else
                {
                    tn_[4 * std::size_t(t) + std::size_t(i)] = it->second.first;
                    tn_[4 * std::size_t(it->second.first) + std::size_t(it->second.second)] = t;
                    edgeFace.erase(it);
                }
            }
            last_ = t;
        }
        for (int t : cav) free_.push_back(t);
        ++st_.inserted;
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
};

inline ConformityReport harvestConformity(const TetInput& in, bool checkDelaunay = false)
{
    ConformityReport r;
    Delaunay3 dt(in.xyz);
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
    std::unordered_set<std::uint64_t> E;
    std::unordered_set<std::array<int, 3>, H> T;
    dt.forEachTet([&](const int* v) {
        ++r.tets;
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j) E.insert(k2(v[i], v[j]));
        for (int i = 0; i < 4; ++i)
        {
            std::array<int, 3> f{v[Delaunay3::F[i][0]], v[Delaunay3::F[i][1]], v[Delaunay3::F[i][2]]};
            std::sort(f.begin(), f.end());
            T.insert(f);
        }
    });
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
    return r;
}

inline void printConformity(const char* model, const ConformityReport& r, const std::vector<TetFailure>& closed)
{
    std::fprintf(stderr,
                 "[MIMESH-TET] %s: %zu nokta (%zu cift), %zu tet, %.3f s; sinir ucgeni %zu / eksik %zu (%.2f%%), kenar %zu / eksik %zu (%.2f%%), gomulu kenar %zu / "
                 "eksik %zu; yapi %s%s; kapali olmayan hacim %zu\n",
                 model, r.points, r.duplicates, r.tets, r.seconds, r.triangles, r.missingTriangles, r.triangles ? 100.0 * double(r.missingTriangles) / double(r.triangles) : 0.0,
                 r.edges, r.missingEdges, r.edges ? 100.0 * double(r.missingEdges) / double(r.edges) : 0.0, r.embeddedEdges, r.missingEmbeddedEdges,
                 r.structureOk ? "gecerli" : "HATALI ", r.structureOk ? "" : r.why.c_str(), closed.size());
    if (!r.worstFaces.empty())
    {
        std::fprintf(stderr, "[MIMESH-TET] en cok eksik ucgenli yuzler:");
        for (int f : r.worstFaces) std::fprintf(stderr, " %d", f);
        std::fprintf(stderr, "\n");
    }
}

}} // namespace pm::mimesh
