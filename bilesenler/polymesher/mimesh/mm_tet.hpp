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
#include <atomic>
#include <chrono>
#include <climits>
#include <memory>
#ifdef _OPENMP
#include <omp.h>
#endif
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <random>
#include <set>
#include <stdexcept>
#include <condition_variable>
#include <mutex>
#include <thread>
#include <time.h>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace pm { namespace mimesh {

// Hash set with open addressing for the protected edges / faces (insert, count, erase; never iterated): one probe
// sequence in one array, where std::unordered_set follows two or three pointers per lookup. Millions of lookups per
// mesh (every cavity face and flip of the constrained insertion, the flood of classifyTets).
template <class K, class Ops> class FlatSet
{
  public:
    bool empty() const { return n_ == 0; }
    std::size_t size() const { return n_; }
    std::size_t count(const K& k) const
    {
        if (tab_.empty()) return 0;
        for (std::size_t i = Ops::hash(k) & mask_;; i = (i + 1) & mask_)
        {
            if (tab_[i] == k) return 1;
            if (tab_[i] == Ops::none()) return 0;
        }
    }
    std::pair<std::size_t, bool> insert(const K& k)
    {
        if (2 * (used_ + 1) > tab_.size()) rehash();
        std::size_t gone = ~std::size_t(0);
        for (std::size_t i = Ops::hash(k) & mask_;; i = (i + 1) & mask_)
        {
            if (tab_[i] == k) return {i, false};
            if (tab_[i] == Ops::gone() && gone == ~std::size_t(0)) gone = i;
            if (tab_[i] == Ops::none())
            {
                if (gone != ~std::size_t(0)) i = gone;
                else ++used_;
                tab_[i] = k, ++n_;
                return {i, true};
            }
        }
    }
    std::size_t erase(const K& k)
    {
        if (tab_.empty()) return 0;
        for (std::size_t i = Ops::hash(k) & mask_;; i = (i + 1) & mask_)
        {
            if (tab_[i] == k)
            {
                tab_[i] = Ops::gone(), --n_;
                return 1;
            }
            if (tab_[i] == Ops::none()) return 0;
        }
    }

  private:
    std::vector<K> tab_;
    std::size_t mask_ = 0, n_ = 0, used_ = 0; // used_: full + erased entries
    void rehash()
    {
        std::size_t cap = 64;
        while (cap < 4 * (n_ + 1)) cap *= 2;
        std::vector<K> old(cap, Ops::none());
        old.swap(tab_);
        mask_ = cap - 1, n_ = used_ = 0;
        for (const K& k : old)
            if (!(k == Ops::none()) && !(k == Ops::gone())) insert(k);
    }
};

// Delaunay tetrahedralization of a point set (indices 0..n-1 of the caller's array; 4 far vertices are added at n..n+3)
class Delaunay3
{
  public:
    // face i of a tet (a0 a1 a2 a3) is opposite vertex i, ordered so that orient3d(face, a_i) > 0 (seen from outside: ccw)
    static constexpr int F[4][3] = {{1, 3, 2}, {0, 2, 3}, {0, 3, 1}, {0, 1, 2}};

    struct Stats
    {
        std::size_t inserted = 0, duplicates = 0, walkSteps = 0, cavityTets = 0, cavityGrown = 0;
        std::size_t deferWalk = 0, deferCavity = 0, deferSlots = 0;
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
    static Tri tkey(int a, int b, int c) // sorted
    {
        if (a > b) std::swap(a, b);
        if (b > c) std::swap(b, c);
        if (a > b) std::swap(a, b);
        return Tri{a, b, c};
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
        farDropped_ = true;
    }
    // raw access for the mesher on top (mm_tetmesh.hpp)
    std::size_t slots() const { return alive_.size(); }
    bool alive(int t) const { return alive_[std::size_t(t)] != 0; }
    int vert(int t, int i) const { return tv_[4 * std::size_t(t) + std::size_t(i)]; }
    int nbr(int t, int i) const { return tn_[4 * std::size_t(t) + std::size_t(i)]; }
    // (the masks first: a triple without their bits is not in the set, so the answer is the set's)
    bool isProtectedFace(int a, int b, int c) const { return mayFace(a, b, c) && cFace_.count(tkey(a, b, c)) > 0; }
    int locateTet(const double* x) { return locate(x); }
    // walk only (no search of all tets): -1 when the walk leaves the triangulation (outside, or a concave hull between)
    int locateWalk(const double* x, int hint, std::size_t maxSteps = 20000)
    {
        if (hint >= 0 && std::size_t(hint) < alive_.size() && alive_[std::size_t(hint)]) last_ = hint;
        return locate(x, false, maxSteps);
    }
    // read-only walk for several threads at once (own random state): the tet containing x, -1 if the walk leaves
    // the triangulation or does not end
    int walkConst(const double* x, int t, std::uint64_t& rng) const
    {
        if (t < 0 || std::size_t(t) >= alive_.size() || !alive_[std::size_t(t)]) return -1;
        const double sb = sbFor(x);
        for (std::size_t guard = 0; guard < 20000; ++guard)
        {
            rng ^= rng << 13, rng ^= rng >> 7, rng ^= rng << 17;
            const int r = int(rng >> 32 & 3);
            int next = -1;
            bool blocked = false;
            for (int k = 0; k < 4 && next < 0; ++k)
            {
                const int i = (r + k) & 3;
                const int* v = &tv_[4 * std::size_t(t)];
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), x, sb) < 0)
                {
                    next = tn_[4 * std::size_t(t) + std::size_t(i)];
                    blocked = blocked || next < 0;
                }
            }
            if (next < 0) return blocked ? -1 : t;
            t = next;
        }
        return -1;
    }
    // the walk starts at tet 'hint' when it is alive (a tet near x: far shorter walks than from the last insertion)
    int locateTet(const double* x, int hint)
    {
        if (hint >= 0 && std::size_t(hint) < alive_.size() && alive_[std::size_t(hint)]) last_ = hint;
        return locate(x);
    }
    std::size_t numAllPoints() const { return p_.size() / 3; }
    // a Steiner point inside the tetrahedralization (boundary recovery); its index, or -1 if it could not be inserted
    // a Steiner point that only splits the tet containing it (for boundary recovery when the Delaunay cavity would
    // swallow a protected edge); the flips of recoverEdge/recoverFace then work around it
    int splitSteiner(double x, double y, double z)
    {
        splitOnly_ = true;
        const int v = addSteiner(x, y, z);
        splitOnly_ = false;
        return v;
    }
    // a live tet that has vertex v (its last known one), or -1
    int tetOf(int v) const
    {
        if (v < 0 || std::size_t(v) >= hint_.size()) return -1;
        const int t = hint_[std::size_t(v)];
        return t >= 0 && std::size_t(t) < alive_.size() && alive_[std::size_t(t)] && has(t, v) ? t : -1;
    }
    // one pass over the tets: the vertices >= from that have a live tet, highest first; their stale hints are set to
    // the tet star() would search for (its first live one). star() of a vertex without tets (a recovery point that
    // was removed again, a dropped far vertex) reads every slot before it gives up: ask only for these
    std::vector<int> liveFrom(int from)
    {
        const std::size_t nv = p_.size() / 3;
        std::vector<int> first(nv > std::size_t(from) ? nv - std::size_t(from) : 0, -1), out;
        for (std::size_t t = 0; t < alive_.size(); ++t)
            if (alive_[t])
                for (int i = 0; i < 4; ++i)
                {
                    const int v = tv_[4 * t + std::size_t(i)];
                    if (v >= from && std::size_t(v) < nv && first[std::size_t(v - from)] < 0) first[std::size_t(v - from)] = int(t);
                }
        if (hint_.size() < nv) hint_.resize(nv, -1);
        for (int v = int(nv) - 1; v >= from; --v)
        {
            const int t = first[std::size_t(v - from)];
            if (t < 0) continue;
            if (tetOf(v) < 0) hint_[std::size_t(v)] = t;
            out.push_back(v);
        }
        return out;
    }
    // the same as addSteiner, its walk starting at tet 'hint' (a tet near the point)
    int addSteinerNear(double x, double y, double z, int hint)
    {
        if (hint >= 0 && std::size_t(hint) < alive_.size() && alive_[std::size_t(hint)]) last_ = hint;
        return addSteiner(x, y, z);
    }
    int addSteiner(double x, double y, double z)
    {
        const int v = int(p_.size() / 3);
        p_.push_back(x), p_.push_back(y), p_.push_back(z);
        if (insert(v)) return v;
        p_.resize(p_.size() - 3);
        return -1;
    }
    // the tets that the missing edge ab passes through (around the tet edges and both sides of the tet faces it
    // crosses) lying on the side that direction d points to (every vertex on that side or in the plane through the
    // midpoint of ab normal to d); empty if ab runs through a vertex
    std::vector<int> sideChain(int a, int b, const double* d)
    {
        const Crossing c = segmentCrossings(a, b);
        if (c.vertex || c.count() == 0) return {};
        std::vector<int> cand;
        for (auto& [t, i] : c.faces)
        {
            cand.push_back(t);
            const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
            if (u >= 0) cand.push_back(u);
        }
        for (auto& [s, t] : c.edges)
        {
            std::vector<int> rt, rv;
            if (!ring(s, t, rt, rv)) return {};
            cand.insert(cand.end(), rt.begin(), rt.end());
        }
        std::sort(cand.begin(), cand.end());
        cand.erase(std::unique(cand.begin(), cand.end()), cand.end());
        const double *A = P(a), *B = P(b);
        const double M[3] = {0.5 * (A[0] + B[0]), 0.5 * (A[1] + B[1]), 0.5 * (A[2] + B[2])};
        const double L = std::sqrt((B[0] - A[0]) * (B[0] - A[0]) + (B[1] - A[1]) * (B[1] - A[1]) + (B[2] - A[2]) * (B[2] - A[2]));
        const double dl = std::sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
        std::vector<int> out;
        for (int t : cand)
        {
            bool side = true;
            for (int k = 0; k < 4 && side; ++k)
            {
                const double* V = P(tv_[4 * std::size_t(t) + std::size_t(k)]);
                side = ((V[0] - M[0]) * d[0] + (V[1] - M[1]) * d[1] + (V[2] - M[2]) * d[2]) / dl >= -1e-9 * L;
            }
            if (side) out.push_back(t);
        }
        return out;
    }
    // a Steiner point that replaces exactly the tets 'cav' (their union must be star-shaped from it: every outer face
    // strictly seen from inside); its index, or -1 (nothing changed). Protected edges / faces inside the union are refused.
    int addSteinerInto(double x, double y, double z, const std::vector<int>& cav)
    {
        const int v = int(p_.size() / 3);
        p_.push_back(x), p_.push_back(y), p_.push_back(z);
        std::vector<std::array<int, 4>> nv;
        bool ok = !cav.empty();
        for (std::size_t k = 0; ok && k < cav.size(); ++k)
        {
            const int t = cav[k];
            if (t < 0 || std::size_t(t) >= alive_.size() || !alive_[std::size_t(t)]) { ok = false; break; }
            const int* w = &tv_[4 * std::size_t(t)];
            for (int i = 0; ok && i < 4; ++i)
            {
                const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                if (u >= 0 && std::find(cav.begin(), cav.end(), u) != cav.end()) continue;
                std::array<int, 4> n{w[0], w[1], w[2], w[3]};
                n[std::size_t(i)] = v;
                ok = pred::orient3d(P(n[0]), P(n[1]), P(n[2]), P(n[3])) > 0;
                nv.push_back(n);
            }
        }
        std::vector<int> made;
        std::vector<std::array<int, 4>> old;
        if (!ok || !replace(cav, nv, made, old))
        {
            p_.resize(p_.size() - 3);
            return -1;
        }
        return v;
    }
    void protectEdge(int a, int b)
    {
        if (cEdge_.insert(ekey(a, b)).second && jr_.on) jr_.edges.push_back(ekey(a, b));
        maskAdd(cMaskE_, a, b), maskAdd(cMaskE_, b, a);
        markC(a), markC(b);
    }
    void protectFace(int a, int b, int c)
    {
        if (cFace_.insert(tkey(a, b, c)).second && jr_.on) jr_.faces.push_back(tkey(a, b, c));
        maskAdd(cMaskF_, a, b), maskAdd(cMaskF_, a, c), maskAdd(cMaskF_, b, a), maskAdd(cMaskF_, b, c), maskAdd(cMaskF_, c, a), maskAdd(cMaskF_, c, b);
        markC(a), markC(b), markC(c);
    }
    // ---- checkpoint / rollback: boundary recovery tries a strategy (Steiner points + flips) and takes it back when
    // the edge and its triangles do not all come out. Instead of a copy of the whole triangulation (hundreds of MB on
    // a mesh of millions of tets, per try) the slots, free list entries, vertex hints and protected entities changed
    // since the checkpoint are recorded and put back: rollback() leaves exactly the state at checkpoint() (same slot
    // numbers, free list order, hints, walk state), so the mesh is the one the copy gave. One level (no nesting).
    void checkpoint()
    {
        Journal& j = jr_;
        j.on = true;
        j.slots = alive_.size(), j.np = p_.size(), j.nHint = hint_.size(), j.freeLow = free_.size();
        j.freeSaved.clear(), j.slotId.clear(), j.slotData.clear(), j.hints.clear(), j.edges.clear(), j.faces.clear(), j.cverts.clear();
        j.st = st_, j.fs = fs_, j.last = last_, j.walkRng = walkRng_;
        if (j.mark.size() < j.slots) j.mark.resize(j.slots + j.slots / 2 + 16, 0u);
        if (++j.stamp == 0) std::fill(j.mark.begin(), j.mark.end(), 0u), j.stamp = 1;
    }
    void commit() { jr_.on = false; }
    void rollback()
    {
        Journal& j = jr_;
        if (!j.on) return;
        j.on = false;
        for (std::size_t k = 0; k < j.slotId.size(); ++k)
        {
            const std::size_t t = std::size_t(j.slotId[k]);
            const int* d = &j.slotData[9 * k];
            for (int i = 0; i < 4; ++i) tv_[4 * t + std::size_t(i)] = d[i], tn_[4 * t + std::size_t(i)] = d[4 + i];
            alive_[t] = char(d[8]);
            dropSphere(int(t)); // the cached sphere may be another tet's: computed again when asked (same answers)
            if (bbOn_ && alive_[t]) bbAdd(int(t));
        }
        alive_.resize(j.slots), tv_.resize(4 * j.slots), tn_.resize(4 * j.slots);
        free_.resize(j.freeLow);
        for (std::size_t k = j.freeSaved.size(); k-- > 0;) free_.push_back(j.freeSaved[k]);
        for (std::size_t k = j.hints.size(); k-- > 0;) hint_[std::size_t(j.hints[k].first)] = j.hints[k].second;
        if (hint_.size() > j.nHint) hint_.resize(j.nHint);
        p_.resize(j.np);
        for (std::uint64_t e : j.edges) cEdge_.erase(e);
        for (const Tri& t : j.faces) cFace_.erase(t);
        for (int v : j.cverts) cVert_[std::size_t(v)] = 0;
        st_ = j.st, fs_ = j.fs, last_ = j.last, walkRng_ = j.walkRng;
        splitOnly_ = false;
    }
    // vertices of protected entities (cheap filter before the hash lookups)
    std::vector<char> cVert_;
    void markC(int v)
    {
        if (cVert_.size() <= std::size_t(v)) cVert_.resize(std::size_t(v) + 1 + cVert_.size() / 2, 0);
        if (jr_.on && !cVert_[std::size_t(v)]) jr_.cverts.push_back(v);
        cVert_[std::size_t(v)] = 1;
    }
    bool isC(int v) const { return std::size_t(v) < cVert_.size() && cVert_[std::size_t(v)]; }
    // On suzgec (korunan kenar / yuz kumelerinin onunde): her dugumde 64 bitlik bir maske, korunan kenarlarinin
    // (yuzlerinin) diger uclarinin ozet biti. Maskede biti olmayan bir cift korunan kenar olamaz; biti olan cift
    // icin kume sorulur (cevap her zaman kumeninkiyle ayni). Geri alma (rollback) maskeyi silmez: fazla bit yalniz
    // gereksiz bir kume sorgusu demektir. Kume tablosu buyuk aglarda onbellek disidir; bosluk basina onlarca sorgu
    // ekleme suresinin ~%40'iydi.
    std::vector<std::uint64_t> cMaskE_, cMaskF_;
    static std::uint64_t maskBit(int w) { return std::uint64_t(1) << ((std::uint32_t(w) * 0x9E3779B1u) >> 26); }
    static void maskAdd(std::vector<std::uint64_t>& m, int v, int w)
    {
        if (m.size() <= std::size_t(v)) m.resize(std::size_t(v) + 1 + m.size() / 2, 0);
        m[std::size_t(v)] |= maskBit(w);
    }
    bool mayEdge(int a, int b) const
    {
        return std::size_t(a) < cMaskE_.size() && std::size_t(b) < cMaskE_.size() && (cMaskE_[std::size_t(a)] & maskBit(b)) && (cMaskE_[std::size_t(b)] & maskBit(a));
    }
    bool mayFace(int a, int b, int c) const
    {
        const std::size_t n = cMaskF_.size();
        if (std::size_t(a) >= n || std::size_t(b) >= n || std::size_t(c) >= n) return false;
        const std::uint64_t A = maskBit(a), B = maskBit(b), C = maskBit(c);
        return (cMaskF_[std::size_t(a)] & B) && (cMaskF_[std::size_t(a)] & C) && (cMaskF_[std::size_t(b)] & A) && (cMaskF_[std::size_t(b)] & C) && (cMaskF_[std::size_t(c)] & A) && (cMaskF_[std::size_t(c)] & B);
    }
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
    // the caller's shape measure (polyMesher: TETQ and the cap seed check): 6 sqrt(6) V / (longest edge x surface area);
    // 1 for the regular tet, 0 flat, negative inverted. Unlike quality() it does not punish a short edge twice (a
    // needle of length L and width e has e/L here, (e/L)^2 there), so it is the measure of the sliver repair
    double shape(int a, int b, int c, int d) const
    {
        const double* X[4] = {P(a), P(b), P(c), P(d)};
        double lmax2 = 0, A = 0;
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j)
                lmax2 = std::max(lmax2, (X[i][0] - X[j][0]) * (X[i][0] - X[j][0]) + (X[i][1] - X[j][1]) * (X[i][1] - X[j][1]) + (X[i][2] - X[j][2]) * (X[i][2] - X[j][2]));
        for (int k = 0; k < 4; ++k)
        {
            const double *o = X[k], *u = X[(k + 1) % 4], *w = X[(k + 2) % 4];
            const double e[3] = {u[0] - o[0], u[1] - o[1], u[2] - o[2]}, f[3] = {w[0] - o[0], w[1] - o[1], w[2] - o[2]};
            const double n[3] = {e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0]};
            A += 0.5 * std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
        }
        const double den = std::sqrt(lmax2) * A;
        if (!(den > 0)) return 0;
        return 6 * std::sqrt(6.0) * (pred::orient3d(X[0], X[1], X[2], X[3]) / 6) / den;
    }
    double shape(int t) const
    {
        const int* v = &tv_[4 * std::size_t(t)];
        return shape(v[0], v[1], v[2], v[3]);
    }
    struct ImproveStats
    {
        std::size_t edgeFlips = 0, faceFlips = 0, moves = 0, sweeps = 0;
    };
    // flips (edge removal with the best ring triangulation, 2-3 face flips) and moves of the free points (index >=
    // firstFree, e.g. the Steiner and refinement points) on the tets with quality below 'thresh'
    ImproveStats improve(std::vector<int>& region, double thresh, int sweeps, int firstFree, int threads = 1)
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
            {
                // the qualities on all threads (fixed chunks of slots, joined in slot order: the same list as one by one)
                const std::size_t CH = 16384, nCh = (alive_.size() + CH - 1) / CH;
                std::vector<std::vector<std::pair<double, int>>> part(nCh);
#pragma omp parallel for schedule(dynamic, 4) num_threads(std::max(1, threads))
                for (long c = 0; c < long(nCh); ++c)
                    for (std::size_t t = std::size_t(c) * CH; t < std::min(alive_.size(), (std::size_t(c) + 1) * CH); ++t)
                        if (alive_[t] && t < region.size() && region[t] >= 0)
                        {
                            const double q = quality(int(t));
                            if (q < thresh) part[std::size_t(c)].push_back({q, int(t)});
                        }
                for (auto& pc : part) bad.insert(bad.end(), pc.begin(), pc.end());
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
    // ---- slivers that no single flip removes: a short chain of ring re-triangulations (edge removal n -> 2(n-2))
    // Two layers of fixed points over one another (the nodes of a layer cap and the seed points behind them: every cap
    // edge and its two seeds are a planar, cyclic quadrilateral) give prisms cut in three tets; where the two prisms at
    // a quadrilateral took different diagonals, a flat tet of four fixed points lies between them. Removing one of
    // its diagonals is a 3-2 flip when that diagonal is in two tets of its prism; when it is in all three, the 4-4
    // flip only moves the flat tet to another side of the prism (the worst quality does not rise, so improve()
    // refuses it), where the next prism usually has the 3-2 flip. chainFix() searches such chains depth first: a step
    // may leave ONE tet at or below 'goal' (the moved sliver), which the next step has to remove; the chain is kept
    // when no tet it made is at or below 'goal', else undone completely. No point is added or moved.
    struct ChainStats
    {
        std::size_t bad = 0, fixed = 0, flips = 0, undone = 0;
    };
    // 'bad': (shape, tet) of the tets to remove, worst first; an entry whose tet is gone or no longer below 'thresh' is skipped
    ChainStats chainFix(std::vector<int>& region, const std::vector<std::pair<double, int>>& bad, double thresh, double goal, int depth, int budgetPerTet = 400)
    {
        ChainStats st;
        st.bad = bad.size();
        std::vector<std::array<int, 4>> path;
        for (auto& b : bad)
        {
            const int T = b.second;
            if (!alive_[std::size_t(T)] || std::size_t(T) >= region.size() || region[std::size_t(T)] < 0) continue; // replaced meanwhile
            const double q0 = shape(T);
            if (!(q0 < thresh)) continue;
            int budget = budgetPerTet;
            path.clear();
            if (chainStep(T, region, region[std::size_t(T)], std::max(goal, q0 + 1e-12), depth, budget, path, st)) ++st.fixed;
        }
        return st;
    }
    // every triangulation of the polygon i..k of a ring (apex lists), appended to 'out' as triangle lists
    static void ringTriangulations(int i, int k, std::vector<std::vector<std::array<int, 3>>>& out)
    {
        out.clear();
        if (k - i < 2)
        {
            out.push_back({});
            return;
        }
        std::vector<std::vector<std::array<int, 3>>> L, R;
        for (int j = i + 1; j < k; ++j)
        {
            ringTriangulations(i, j, L), ringTriangulations(j, k, R);
            for (auto& l : L)
                for (auto& r : R)
                {
                    std::vector<std::array<int, 3>> x{{i, j, k}};
                    x.insert(x.end(), l.begin(), l.end()), x.insert(x.end(), r.begin(), r.end());
                    out.push_back(std::move(x));
                }
        }
    }
    static std::array<int, 4> sorted4(std::array<int, 4> v)
    {
        std::sort(v.begin(), v.end());
        return v;
    }
    bool chainStep(int T, std::vector<int>& region, int reg, double goal, int depth, int& budget, std::vector<std::array<int, 4>>& path, ChainStats& st)
    {
        struct Cand
        {
            int s, t, worst; // worst: index in nv of the one tet at or below goal, -1: none
            double q;        // quality of that tet (-1: none)
            std::vector<std::array<int, 4>> nv;
        };
        std::vector<Cand> cands;
        const std::array<int, 4> v{tv_[4 * std::size_t(T)], tv_[4 * std::size_t(T) + 1], tv_[4 * std::size_t(T) + 2], tv_[4 * std::size_t(T) + 3]};
        path.push_back(sorted4(v));
        std::vector<int> Tr, V;
        std::vector<std::vector<std::array<int, 3>>> tris;
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j)
            {
                const int s = v[std::size_t(i)], t = v[std::size_t(j)];
                if (cEdge_.count(ekey(s, t))) continue;
                if (!ring(s, t, Tr, V) || V.size() != Tr.size() || V.size() < 3 || V.size() > 6) continue;
                bool same = true;
                for (int x : Tr) same = same && std::size_t(x) < region.size() && region[std::size_t(x)] == reg;
                if (!same) continue;
                ringTriangulations(0, int(V.size()) - 1, tris);
                for (auto& tr : tris)
                    for (int sigma : {1, -1})
                    {
                        Cand c{s, t, -1, -1.0, {}};
                        int nBad = 0;
                        bool ok = true;
                        for (std::size_t k = 0; k < tr.size() && ok; ++k)
                        {
                            const int A = V[std::size_t(tr[k][0])], B = V[std::size_t(tr[k][1])], C = V[std::size_t(tr[k][2])];
                            const std::array<int, 4> a = sigma > 0 ? std::array<int, 4>{A, B, C, s} : std::array<int, 4>{B, A, C, s};
                            const std::array<int, 4> b = sigma > 0 ? std::array<int, 4>{B, A, C, t} : std::array<int, 4>{A, B, C, t};
                            for (const auto& x : {a, b})
                            {
                                const double q = shape(x[0], x[1], x[2], x[3]);
                                if (!(q > 0)) ok = false;
                                else if (q <= goal)
                                {
                                    if (++nBad > 1 || std::find(path.begin(), path.end(), sorted4(x)) != path.end()) ok = false;
                                    c.worst = int(c.nv.size()), c.q = q;
                                }
                                c.nv.push_back(x);
                            }
                        }
                        if (!ok || (nBad == 1 && depth <= 0)) continue;
                        cands.push_back(std::move(c));
                    }
            }
        // the steps that end the chain first, then those that leave the better sliver (stable: the order above otherwise)
        std::stable_sort(cands.begin(), cands.end(), [](const Cand& a, const Cand& b) { return (a.worst < 0) != (b.worst < 0) ? a.worst < 0 : a.q > b.q; });
        std::vector<int> made, m2;
        std::vector<std::array<int, 4>> old, o2;
        for (Cand& c : cands)
        {
            if (budget <= 0) break;
            --budget;
            if (!ring(c.s, c.t, Tr, V) || V.size() != Tr.size()) continue; // the slots changed with an undone step
            if (!replace(Tr, c.nv, made, old)) continue;
            ++st.flips;
            if (region.size() < alive_.size()) region.resize(alive_.size(), -1);
            for (int m : made) region[std::size_t(m)] = reg;
            if (c.worst < 0) return true;
            if (chainStep(made[std::size_t(c.worst)], region, reg, goal, depth - 1, budget, path, st)) return true;
            if (!replace(made, old, m2, o2)) return true; // cannot happen (the old tets fill the same hole); keep the valid mesh
            ++st.undone;
            if (region.size() < alive_.size()) region.resize(alive_.size(), -1);
            for (int m : m2) region[std::size_t(m)] = reg;
        }
        path.pop_back();
        return false;
    }
    // last resort for a sliver that no flip chain removes: one point inside the ring of one of its edges (the ring
    // with the best worst new tet; the point is the mean of the ring's vertices and the edge's ends, e.g. the centre of
    // the prism beside a flat tet between two prisms). The ring's tets are replaced by the tets from its outer faces
    // to the point, so nothing outside the ring changes. Returns the new point (it is free), or -1.
    int ringSplit(int T, std::vector<int>& region, double goal)
    {
        const int reg = region[std::size_t(T)];
        const std::array<int, 4> v{tv_[4 * std::size_t(T)], tv_[4 * std::size_t(T) + 1], tv_[4 * std::size_t(T) + 2], tv_[4 * std::size_t(T) + 3]};
        std::vector<int> Tr, V, bestT;
        double bestQ = goal, best[3] = {0, 0, 0};
        const int np = int(p_.size() / 3);
        p_.resize(p_.size() + 3); // the candidate point, for shape()
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j)
            {
                const int s = v[std::size_t(i)], t = v[std::size_t(j)];
                if (cEdge_.count(ekey(s, t))) continue;
                if (!ring(s, t, Tr, V) || V.size() != Tr.size() || V.size() < 3 || V.size() > 8) continue;
                bool same = true;
                for (int x : Tr) same = same && std::size_t(x) < region.size() && region[std::size_t(x)] == reg;
                if (!same) continue;
                double c[3] = {0, 0, 0};
                for (int k = 0; k < 3; ++k)
                {
                    for (int x : V) c[k] += P(x)[k];
                    c[k] = (c[k] + P(s)[k] + P(t)[k]) / double(V.size() + 2);
                    p_[3 * std::size_t(np) + std::size_t(k)] = c[k];
                }
                double q = 1e300;
                for (int x : Tr)
                {
                    const int* w = &tv_[4 * std::size_t(x)];
                    for (int m = 0; m < 4; ++m)
                    {
                        if (w[m] != s && w[m] != t) continue; // the outer faces are those opposite s and opposite t
                        int n[4] = {w[0], w[1], w[2], w[3]};
                        n[m] = np;
                        q = std::min(q, shape(n[0], n[1], n[2], n[3]));
                    }
                }
                if (q > bestQ) bestQ = q, bestT = Tr, best[0] = c[0], best[1] = c[1], best[2] = c[2];
            }
        p_.resize(p_.size() - 3);
        if (bestT.empty()) return -1;
        const int nv = addSteinerInto(best[0], best[1], best[2], bestT);
        if (nv < 0) return -1;
        if (region.size() < alive_.size()) region.resize(alive_.size(), -1);
        for (int t : star(nv)) region[std::size_t(t)] = reg;
        return nv;
    }
    // on: every insertion lists the tets it makes (lastMade: those of the last successful insertion)
    void trackMade(bool on) { trackMade_ = on, made_.clear(); }
    const std::vector<int>& lastMade() const { return made_; }
    // A sliver held by a SHORT PROTECTED EDGE: two boundary nodes much closer to each other than the size around them
    // (a sliver face of the CAD model, a needle triangle of the surface mesh). A tet on such an edge of length e
    // whose longest edge is L has shape <= sqrt(6) e / L whatever its other angles are, so no flip and no move of a
    // far point repairs it: its other vertices have to be near the edge. Whether an inner point lies that near is
    // not decided by the size function (the point density follows the size, e is far below it), so it used to depend
    // on the order the points were inserted in. This puts one point in: inside T, on the segment from the middle of the
    // short edge to the middle of the opposite edge, by an ordinary (constrained Delaunay) insertion; of a few
    // places on the segment the one with the best worst new tet, and only when the tets it makes are better than
    // the ones it removes (worst shape higher, no more tets at or below 'goal' than before). A place closer than
    // 'minOff' x e to the short edge is not tried (a point that close to the surface would be a sliver of its own).
    // Returns the new point (free), or -1.
    int needleSplit(int T, std::vector<int>& region, double goal, double minOff = 3.0)
    {
        if (jr_.on || splitOnly_ || T < 0 || std::size_t(T) >= alive_.size() || !alive_[std::size_t(T)]) return -1;
        const int reg = region[std::size_t(T)];
        const std::array<int, 4> v{tv_[4 * std::size_t(T)], tv_[4 * std::size_t(T) + 1], tv_[4 * std::size_t(T) + 2], tv_[4 * std::size_t(T) + 3]};
        auto len = [&](int a, int b) { return std::sqrt((P(a)[0] - P(b)[0]) * (P(a)[0] - P(b)[0]) + (P(a)[1] - P(b)[1]) * (P(a)[1] - P(b)[1]) + (P(a)[2] - P(b)[2]) * (P(a)[2] - P(b)[2])); };
        int si = 0, sj = 1;
        double e = 1e300, L = 0;
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j)
            {
                const double l = len(v[std::size_t(i)], v[std::size_t(j)]);
                L = std::max(L, l);
                if (l < e) e = l, si = i, sj = j;
            }
        // held by the short edge: protected, and the bound sqrt(6) e / L is itself poor
        if (!(e > 0) || !cEdge_.count(ekey(v[std::size_t(si)], v[std::size_t(sj)])) || !(std::sqrt(6.0) * e / L < 2 * goal)) return -1;
        int o[2], k = 0;
        for (int i = 0; i < 4; ++i)
            if (i != si && i != sj) o[k++] = v[std::size_t(i)];
        double m[3], d[3], D = 0;
        for (int q = 0; q < 3; ++q)
        {
            m[q] = 0.5 * (P(v[std::size_t(si)])[q] + P(v[std::size_t(sj)])[q]);
            d[q] = 0.5 * (P(o[0])[q] + P(o[1])[q]) - m[q];
            D += d[q] * d[q];
        }
        D = std::sqrt(D);
        if (rctx_.empty()) rctx_.resize(1);
        ResCtx& c = rctx_[0];
        if (c.mark.size() < alive_.size()) c.mark.resize(alive_.size() + alive_.size() / 2 + 4096, 0u);
        if (cs_.size() < tv_.size()) cs_.resize(tv_.size(), std::numeric_limits<double>::quiet_NaN());
        const int np = int(p_.size() / 3);
        double best[3] = {0, 0, 0}, bestQ = -1;
        std::size_t bestBad = ~std::size_t(0);
        static const bool trace = std::getenv("MIMESH_TET_IGNE_IZ") != nullptr; // every place tried
        p_.resize(p_.size() + 3); // the candidate point, for shape()
        for (double f : {0.5, 0.35, 0.25, 0.18, 0.12, 0.08})
        {
            if (f * D < minOff * e) continue;
            double* w = &p_[3 * std::size_t(np)];
            for (int q = 0; q < 3; ++q) w[q] = m[q] + f * d[q];
            if (!resProbe(c, w, T))
            {
                if (trace) std::fprintf(stderr, "      [igne] tet %d f %.2f: eklenemez (bosluk %zu tet)\n", T, f, c.cav.size());
                continue; // (not in T to rounding, or not insertable)
            }
            double qOld = 1e300, qNew = 1e300;
            std::size_t badOld = 0, badNew = 0;
            bool same = true;
            for (int t : c.cav)
            {
                same = same && std::size_t(t) < region.size() && region[std::size_t(t)] == reg;
                const double q = shape(t);
                qOld = std::min(qOld, q), badOld += !(q > goal);
            }
            if (!same) continue;
            for (const RFace& bf : c.bnd)
            {
                const double q = shape(bf.a, bf.b, bf.c, np);
                qNew = std::min(qNew, q), badNew += !(q > goal);
            }
            if (trace) std::fprintf(stderr, "      [igne] tet %d f %.2f: bosluk %zu tet (en kotu %.4f, %zu kotu) -> %zu tet (en kotu %.4f, %zu kotu)\n", T, f, c.cav.size(), qOld, badOld, c.bnd.size(), qNew, badNew);
            if (!(qNew > qOld + 1e-9) || badNew > badOld) continue;
            if (badNew < bestBad || (badNew == bestBad && qNew > bestQ)) bestBad = badNew, bestQ = qNew, best[0] = w[0], best[1] = w[1], best[2] = w[2];
        }
        p_.resize(p_.size() - 3);
        if (bestQ < 0) return -1;
        const int nv = addSteinerNear(best[0], best[1], best[2], T);
        if (nv < 0) return -1;
        if (region.size() < alive_.size()) region.resize(alive_.size(), -1);
        for (int t : star(nv)) region[std::size_t(t)] = reg;
        return nv;
    }
    // diagnostics (MIMESH_TET_KOTU_IZ=1): why the sliver T stays - per edge: length, protected, ring (size, closed, one
    // region), the best worst shape of a single ring re-triangulation and of a point at the ring's centre
    void sliverDiag(int T, const std::vector<int>& region, std::FILE* f)
    {
        const int reg = region[std::size_t(T)];
        const std::array<int, 4> v{tv_[4 * std::size_t(T)], tv_[4 * std::size_t(T) + 1], tv_[4 * std::size_t(T) + 2], tv_[4 * std::size_t(T) + 3]};
        double g[3] = {0, 0, 0};
        for (int i = 0; i < 4; ++i)
            for (int k = 0; k < 3; ++k) g[k] += P(v[std::size_t(i)])[k] / 4;
        int nb = 0, npf = 0;
        for (int i = 0; i < 4; ++i)
        {
            const int u = tn_[4 * std::size_t(T) + std::size_t(i)];
            if (u < 0 || std::size_t(u) >= region.size() || region[std::size_t(u)] != reg) ++nb;
            int w[3], k = 0;
            for (int j = 0; j < 4; ++j)
                if (j != i) w[k++] = v[std::size_t(j)];
            if (cFace_.count(tkey(w[0], w[1], w[2]))) ++npf;
        }
        std::fprintf(f, "    [kotu] tet %d sekil %.4f merkez %.4f %.4f %.4f dugum %d %d %d %d sinir yuzu %d korunan yuz %d\n", T, shape(T), g[0], g[1], g[2], v[0], v[1], v[2], v[3], nb, npf);
        std::vector<int> Tr, V;
        std::vector<std::vector<std::array<int, 3>>> tris;
        const int np = int(p_.size() / 3);
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j)
            {
                const int s = v[std::size_t(i)], t = v[std::size_t(j)];
                const double L = std::sqrt((P(s)[0] - P(t)[0]) * (P(s)[0] - P(t)[0]) + (P(s)[1] - P(t)[1]) * (P(s)[1] - P(t)[1]) + (P(s)[2] - P(t)[2]) * (P(s)[2] - P(t)[2]));
                const bool prot = cEdge_.count(ekey(s, t)) != 0;
                const bool rg = ring(s, t, Tr, V);
                const bool closed = rg && V.size() == Tr.size();
                bool same = true;
                for (int x : Tr) same = same && std::size_t(x) < region.size() && region[std::size_t(x)] == reg;
                double qFlip = -1, qPt = -1, qRingMin = 1e300;
                for (int x : Tr) qRingMin = std::min(qRingMin, shape(x));
                if (closed && same && V.size() >= 3 && V.size() <= 8)
                {
                    if (V.size() <= 7)
                    {
                        ringTriangulations(0, int(V.size()) - 1, tris);
                        for (auto& tr : tris)
                            for (int sigma : {1, -1})
                            {
                                double q = 1e300;
                                for (std::size_t k = 0; k < tr.size(); ++k)
                                {
                                    const int A = V[std::size_t(tr[k][0])], B = V[std::size_t(tr[k][1])], C = V[std::size_t(tr[k][2])];
                                    q = std::min(q, sigma > 0 ? shape(A, B, C, s) : shape(B, A, C, s));
                                    q = std::min(q, sigma > 0 ? shape(B, A, C, t) : shape(A, B, C, t));
                                }
                                qFlip = std::max(qFlip, q);
                            }
                    }
                    p_.resize(p_.size() + 3);
                    for (int k = 0; k < 3; ++k)
                    {
                        double c = 0;
                        for (int x : V) c += P(x)[k];
                        p_[3 * std::size_t(np) + std::size_t(k)] = (c + P(s)[k] + P(t)[k]) / double(V.size() + 2);
                    }
                    qPt = 1e300;
                    for (int x : Tr)
                    {
                        const int* w = &tv_[4 * std::size_t(x)];
                        for (int m = 0; m < 4; ++m)
                        {
                            if (w[m] != s && w[m] != t) continue;
                            int n[4] = {w[0], w[1], w[2], w[3]};
                            n[m] = np;
                            qPt = std::min(qPt, shape(n[0], n[1], n[2], n[3]));
                        }
                    }
                    p_.resize(p_.size() - 3);
                }
                std::fprintf(f, "      kenar %d-%d boy %.4f %s halka %s n=%zu %s enKotuHalka %.3f | takas %.3f nokta %.3f\n", s, t, L, prot ? "KORUNAN" : "serbest", !rg ? "yok" : closed ? "kapali" : "acik", Tr.size(), same ? "tekBolge" : "cokBolge", qRingMin, qFlip, qPt);
            }
    }
    // move the free vertex x so that the worst SHAPE of its star rises: towards the mean of its neighbours, and away
    // from the opposite face of its worst tet (a sliver of three fixed points and x is only opened by lifting x off
    // their plane; the mean of the neighbours may lie in it). A few greedy steps; the connectivity does not change.
    bool shapeSmooth(int x, std::vector<int>& region)
    {
        const std::vector<int> S = star(x);
        if (S.empty()) return false;
        std::vector<int> nb;
        for (int t : S)
        {
            if (std::size_t(t) >= region.size() || region[std::size_t(t)] < 0 || region[std::size_t(t)] != region[std::size_t(S[0])]) return false;
            for (int i = 0; i < 4; ++i)
            {
                const int v = tv_[4 * std::size_t(t) + std::size_t(i)];
                if (v != x && isFar(v)) return false;
                if (v != x) nb.push_back(v);
            }
        }
        std::sort(nb.begin(), nb.end());
        nb.erase(std::unique(nb.begin(), nb.end()), nb.end());
        double* p = &p_[3 * std::size_t(x)];
        auto worst = [&](int& tw) {
            double q = 1e300;
            for (int t : S)
            {
                const double qt = shape(t);
                if (qt < q) q = qt, tw = t;
            }
            return q;
        };
        int tw = S[0];
        const double q0 = worst(tw);
        double qBest = q0;
        for (int it = 0; it < 6; ++it)
        {
            const double o[3] = {p[0], p[1], p[2]};
            double c[3] = {0, 0, 0}, L = 0;
            for (int v : nb)
            {
                for (int k = 0; k < 3; ++k) c[k] += P(v)[k] / double(nb.size());
                L += std::sqrt((P(v)[0] - o[0]) * (P(v)[0] - o[0]) + (P(v)[1] - o[1]) * (P(v)[1] - o[1]) + (P(v)[2] - o[2]) * (P(v)[2] - o[2])) / double(nb.size());
            }
            // unit normal of the worst tet's face opposite x, towards x
            double n[3] = {0, 0, 0};
            {
                const int* w = &tv_[4 * std::size_t(tw)];
                int f[3], k = 0;
                for (int i = 0; i < 4; ++i)
                    if (w[i] != x && k < 3) f[k++] = w[i];
                const double *A = P(f[0]), *B = P(f[1]), *C = P(f[2]);
                const double u[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]}, w2[3] = {C[0] - A[0], C[1] - A[1], C[2] - A[2]};
                n[0] = u[1] * w2[2] - u[2] * w2[1], n[1] = u[2] * w2[0] - u[0] * w2[2], n[2] = u[0] * w2[1] - u[1] * w2[0];
                const double l = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
                if (l > 0)
                {
                    const double sgn = (n[0] * (o[0] - A[0]) + n[1] * (o[1] - A[1]) + n[2] * (o[2] - A[2])) < 0 ? -1.0 : 1.0;
                    for (double& y : n) y *= sgn / l;
                }
            }
            double best[3] = {o[0], o[1], o[2]}, qIt = qBest;
            int twIt = tw;
            auto tryAt = [&](double X, double Y, double Z) {
                p[0] = X, p[1] = Y, p[2] = Z;
                int t2 = tw;
                const double q = worst(t2);
                if (q > qIt + 1e-12) qIt = q, twIt = t2, best[0] = X, best[1] = Y, best[2] = Z;
            };
            for (double w : {1.0, 0.5, 0.25, 0.1}) tryAt(o[0] + w * (c[0] - o[0]), o[1] + w * (c[1] - o[1]), o[2] + w * (c[2] - o[2]));
            for (double w : {0.4, 0.2, 0.1, 0.05}) tryAt(o[0] + w * L * n[0], o[1] + w * L * n[1], o[2] + w * L * n[2]);
            for (int k = 0; k < 3; ++k) // and along the axes (the two directions above may both lie in a fixed face's plane)
                for (double w : {0.15, -0.15, 0.05, -0.05})
                {
                    double y[3] = {o[0], o[1], o[2]};
                    y[k] += w * L;
                    tryAt(y[0], y[1], y[2]);
                }
            p[0] = best[0], p[1] = best[1], p[2] = best[2];
            if (!(qIt > qBest + 1e-12)) break;
            qBest = qIt, tw = twIt;
        }
        if (!(qBest > q0 + 1e-12)) return false;
        bbOn_ = false;
        for (int t : S) dropSphere(t);
        return true;
    }
    // ---- in-place smoothing with Delaunay repair (ODT without a new tetrahedralization)
    // move vertex x to m (or 1/2, 1/4 of the way) when its star stays positively oriented
    bool moveVertex(int x, const double* m, const std::vector<int>& S)
    {
        if (S.empty()) return false;
        double* p = &p_[3 * std::size_t(x)];
        const double o[3] = {p[0], p[1], p[2]};
        for (double w : {1.0, 0.5, 0.25})
        {
            for (int k = 0; k < 3; ++k) p[k] = o[k] + w * (m[k] - o[k]);
            bool ok = true;
            for (int t : S)
            {
                const int* v = &tv_[4 * std::size_t(t)];
                if (!(pred::orient3d(P(v[0]), P(v[1]), P(v[2]), P(v[3])) > 0))
                {
                    ok = false;
                    break;
                }
            }
            if (ok)
            {
                for (int t : S) dropSphere(t);
                bbOn_ = false;
                return true;
            }
        }
        p[0] = o[0], p[1] = o[1], p[2] = o[2];
        return false;
    }
    // the same for several threads at once: S[0..n) are ALL the tets of x (the caller's vertex -> tet lists). Safe when
    // no two vertices moved at the same time share a tet (an independent set of the vertex graph): a move reads and
    // writes only its own star. The slot boxes are not touched (dropBoxes() once, before).
    bool moveVertexShared(int x, const double* m, const int* S, std::size_t n)
    {
        if (!n) return false;
        double* p = &p_[3 * std::size_t(x)];
        const double o[3] = {p[0], p[1], p[2]};
        for (double w : {1.0, 0.5, 0.25})
        {
            for (int k = 0; k < 3; ++k) p[k] = o[k] + w * (m[k] - o[k]);
            bool ok = true;
            for (std::size_t j = 0; j < n && ok; ++j)
            {
                const int* v = &tv_[4 * std::size_t(S[j])];
                ok = pred::orient3d(P(v[0]), P(v[1]), P(v[2]), P(v[3])) > 0;
            }
            if (ok)
            {
                for (std::size_t j = 0; j < n; ++j) dropSphere(S[j]);
                return true;
            }
        }
        p[0] = o[0], p[1] = o[1], p[2] = o[2];
        return false;
    }
    void dropBoxes() { bbOn_ = false; }
    // The live tets renumbered in the Morton order of their centroids, the dead slots removed: tets near in space are
    // near in memory (the insertions and flips leave them in the order they were made; a walk, a cavity or a star then
    // reads a cold cache line per tet). Every tet index held outside is void afterwards (the caller classifies the
    // tets again). The mesh itself does not change; the order depends only on the mesh (not on the thread count).
    // Not while a checkpoint is open.
    // carry: an int per slot (the caller's region of every tet) that moves with the tets
    void sortTetsSpatially(int threads, std::vector<int>* carry = nullptr)
    {
        if (jr_.on) return;
        const std::size_t S = alive_.size();
        if (S >= (std::size_t(1) << 25)) return; // the sort key holds a 25-bit slot index (33 M slots): larger meshes stay as they are
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (std::size_t v = 0; 3 * v + 2 < p_.size(); ++v)
        {
            if (v >= n_ && v < n_ + 4) continue; // the far vertices
            for (int k = 0; k < 3; ++k) lo[k] = std::min(lo[k], p_[3 * v + std::size_t(k)]), hi[k] = std::max(hi[k], p_[3 * v + std::size_t(k)]);
        }
        double sc[3];
        for (int k = 0; k < 3; ++k) sc[k] = hi[k] > lo[k] ? 8191.0 / (hi[k] - lo[k]) : 0.0;
        // key: 39-bit Morton code of the centroid (13 bits per axis), then the old slot (a total order); dead slots last
        std::vector<std::uint64_t> key(S);
#pragma omp parallel for schedule(static) num_threads(std::max(1, threads))
        for (long tt = 0; tt < long(S); ++tt)
        {
            const std::size_t t = std::size_t(tt);
            if (!alive_[t])
            {
                key[t] = ~std::uint64_t(0);
                continue;
            }
            const int* v = &tv_[4 * t];
            std::uint64_t code = 0;
            for (int k = 0; k < 3; ++k)
            {
                const double c = (P(v[0])[k] + P(v[1])[k] + P(v[2])[k] + P(v[3])[k]) / 4;
                std::uint64_t x = std::uint64_t(std::min(8191.0, std::max(0.0, (c - lo[k]) * sc[k]))) & 0x1fff;
                // 13 bits spread to every third bit
                x = (x | x << 16) & 0x1f0000ff0000ffull, x = (x | x << 8) & 0x100f00f00f00f00full;
                x = (x | x << 4) & 0x10c30c30c30c30c3ull, x = (x | x << 2) & 0x1249249249249249ull;
                code |= x << (2 - k);
            }
            key[t] = code << 25 | std::uint64_t(t);
        }
        std::sort(key.begin(), key.end());
        std::size_t n = S;
        while (n > 0 && key[n - 1] == ~std::uint64_t(0)) --n;
        key.resize(n), key.shrink_to_fit();
        const std::uint64_t idMask = (std::uint64_t(1) << 25) - 1;
        std::vector<int> to(S, -1);
        for (std::size_t k = 0; k < n; ++k) to[std::size_t(key[k] & idMask)] = int(k);
        // (room for the tets the next flips / insertions add: without it the first new slot would copy every array)
        const std::size_t room = n + n / 8 + 64;
        if (carry)
        {
            std::vector<int> a(n, -1);
#pragma omp parallel for schedule(static) num_threads(std::max(1, threads))
            for (long k = 0; k < long(n); ++k)
            {
                const std::size_t old = std::size_t(key[std::size_t(k)] & idMask);
                if (old < carry->size()) a[std::size_t(k)] = (*carry)[old];
            }
            carry->swap(a);
        }
        {
            std::vector<int> a;
            a.reserve(4 * room), a.resize(4 * n);
#pragma omp parallel for schedule(static) num_threads(std::max(1, threads))
            for (long k = 0; k < long(n); ++k)
                for (int i = 0; i < 4; ++i) a[4 * std::size_t(k) + std::size_t(i)] = tv_[4 * std::size_t(key[std::size_t(k)] & idMask) + std::size_t(i)];
            tv_.swap(a);
        }
        {
            std::vector<int> a;
            a.reserve(4 * room), a.resize(4 * n);
#pragma omp parallel for schedule(static) num_threads(std::max(1, threads))
            for (long k = 0; k < long(n); ++k)
                for (int i = 0; i < 4; ++i)
                {
                    const int u = tn_[4 * std::size_t(key[std::size_t(k)] & idMask) + std::size_t(i)];
                    a[4 * std::size_t(k) + std::size_t(i)] = u < 0 ? -1 : to[std::size_t(u)];
                }
            tn_.swap(a);
        }
        // the cached spheres are dropped, not moved (computed again when asked, the same answers): no second copy
        std::vector<double>().swap(cs_);
        cs_.reserve(4 * room), cs_.assign(4 * n, std::numeric_limits<double>::quiet_NaN());
        {
            std::vector<char> a;
            a.reserve(room), a.assign(n, 1);
            alive_.swap(a);
        }
        std::vector<int>().swap(free_);
        last_ = last_ >= 0 && std::size_t(last_) < S ? to[std::size_t(last_)] : -1;
        mark_.assign(n, 0u), stamp_ = 0;
        bbOn_ = false;
        rebuildHints();
    }
    // tet t has a face inside its region that breaks the Delaunay property (the opposite vertex of the neighbour is
    // inside t's circumsphere) and is not protected: the test of delaunayFlips, without the flip. Writes only the
    // cached sphere of t itself, so different tets may be asked from different threads.
    bool breaksDelaunay(int t, const std::vector<int>& region)
    {
        auto reg = [&](int u) { return std::size_t(u) < region.size() ? region[std::size_t(u)] : -1; };
        const int r = reg(t);
        if (r < 0) return false;
        const int* v = &tv_[4 * std::size_t(t)];
        for (int i = 0; i < 4; ++i)
        {
            const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
            if (u < 0 || reg(u) != r) continue;
            if (!inSphere(t, P(opposite(u, t)))) continue;
            const int a = v[F[i][0]], b = v[F[i][1]], c = v[F[i][2]];
            if (isC(a) && isC(b) && isC(c) && cFace_.count(tkey(a, b, c))) continue;
            return true;
        }
        return false;
    }
    // Lawson flips towards the Delaunay property inside the regions: a face whose opposite vertex is inside the
    // circumsphere is flipped (2-3, or 3-2 through one of its edges of degree 3); protected faces / edges and faces
    // between regions stay. Every flip lowers the lifted surface, so this ends; faces that cannot be flipped stay.
    std::size_t delaunayFlips(std::vector<int>& region, std::vector<int> queue, std::size_t maxFlips)
    {
        std::size_t flips = 0;
        std::vector<int> made;
        std::vector<std::array<int, 4>> old, nv;
        std::vector<int> rt, rv;
        auto reg = [&](int t) { return std::size_t(t) < region.size() ? region[std::size_t(t)] : -1; };
        auto setReg = [&](int r) {
            if (region.size() < alive_.size()) region.resize(alive_.size(), -1);
            for (int m : made) region[std::size_t(m)] = r, queue.push_back(m);
        };
        while (!queue.empty() && flips < maxFlips)
        {
            const int t = queue.back();
            queue.pop_back();
            if (std::size_t(t) >= alive_.size() || !alive_[std::size_t(t)]) continue;
            const int r = reg(t);
            if (r < 0) continue;
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                if (u < 0 || reg(u) != r) continue;
                const int* v = &tv_[4 * std::size_t(t)];
                const int q = opposite(u, t);
                if (!inSphere(t, P(q))) continue;
                const int a = v[F[i][0]], b = v[F[i][1]], c = v[F[i][2]], ap = v[i];
                if (mayFace(a, b, c) && cFace_.count(tkey(a, b, c))) continue;
                if (flip23(t, i, made, old))
                {
                    setReg(r), ++flips;
                    break;
                }
                // 3-2 through an edge of the face whose ring is exactly 3 tets (t, u and one more)
                bool done = false;
                const int ed[3][2] = {{a, b}, {b, c}, {c, a}};
                for (auto& e : ed)
                {
                    if (mayEdge(e[0], e[1]) && cEdge_.count(ekey(e[0], e[1]))) continue;
                    if (!ringOf3(t, e[0], e[1])) continue; // three steps round the edge; ring() (a star search) only then
                    if (!ring(e[0], e[1], rt, rv) || rt.size() != 3 || rv.size() != 3) continue;
                    if (reg(rt[0]) != r || reg(rt[1]) != r || reg(rt[2]) != r) continue;
                    if (!ringTriangulation(e[0], e[1], rv, nv)) continue;
                    if (!replace(rt, nv, made, old)) continue;
                    ++fs_.flips32, setReg(r), ++flips, done = true;
                    break;
                }
                (void)ap;
                if (done) break;
            }
        }
        return flips;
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
        if (mark_.size() < alive_.size()) mark_.resize(alive_.size() + alive_.size() / 2 + 16, 0);
        if (++stamp_ == 0) std::fill(mark_.begin(), mark_.end(), 0u), stamp_ = 1;
        const unsigned st = stamp_;
        mark_[std::size_t(t0)] = st;
        for (std::size_t k = 0; k < out.size(); ++k)
            for (int i = 0; i < 4; ++i)
            {
                if (tv_[4 * std::size_t(out[k]) + std::size_t(i)] == a) continue; // the face opposite a does not contain a
                const int u = tn_[4 * std::size_t(out[k]) + std::size_t(i)];
                if (u >= 0 && mark_[std::size_t(u)] != st) mark_[std::size_t(u)] = st, out.push_back(u);
            }
        return out;
    }
    // the first tet of star(a), in its order, for which stop(t) holds (-1: none); the star is walked only that far and
    // nothing is allocated
    template <class Stop> int starFind(int a, Stop stop)
    {
        int t0 = hint_.size() > std::size_t(a) ? hint_[std::size_t(a)] : -1;
        if (t0 < 0 || !alive_[std::size_t(t0)] || !has(t0, a))
        {
            t0 = -1;
            for (std::size_t t = 0; t < alive_.size() && t0 < 0; ++t)
                if (alive_[t] && has(int(t), a)) t0 = int(t);
            if (t0 < 0) return -1;
        }
        if (mark_.size() < alive_.size()) mark_.resize(alive_.size() + alive_.size() / 2 + 16, 0);
        if (++stamp_ == 0) std::fill(mark_.begin(), mark_.end(), 0u), stamp_ = 1;
        const unsigned st = stamp_;
        std::vector<int>& out = starBuf_;
        out.assign(1, t0);
        mark_[std::size_t(t0)] = st;
        if (stop(t0)) return t0;
        for (std::size_t k = 0; k < out.size(); ++k)
            for (int i = 0; i < 4; ++i)
            {
                if (tv_[4 * std::size_t(out[k]) + std::size_t(i)] == a) continue;
                const int u = tn_[4 * std::size_t(out[k]) + std::size_t(i)];
                if (u >= 0 && mark_[std::size_t(u)] != st)
                {
                    mark_[std::size_t(u)] = st, out.push_back(u);
                    if (stop(u)) return u;
                }
            }
        return -1;
    }
    bool hasEdge(int a, int b)
    {
        return starFind(a, [&](int t) { return has(t, b); }) >= 0;
    }
    bool hasFace(int a, int b, int c)
    {
        return starFind(a, [&](int t) { return has(t, b) && has(t, c); }) >= 0;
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
    // ab runs outside the tetrahedralization (segmentCrossings finds nothing, recoverEdge: Stuck): on a flat part of the
    // hull whose nodes are coplanar only to rounding (periodic images, nodes moved with the boundary layer) the hull
    // after dropFar can fold the other way than the input diagonal, so ab lies just outside it, beyond the hull edge st
    // of the two hull faces (s, t, a) and (s, t, b). The open-ring flip of st (removeEdge) makes ab and the faces
    // (a, b, s), (a, b, t). Only st whose open ring runs from a to b is tried.
    Rec recoverEdgeOverHull(int a, int b)
    {
        if (hasEdge(a, b)) return Rec::Present;
        std::vector<std::pair<int, int>> cand;
        for (int T : star(a))
            for (int i = 0; i < 4; ++i)
            {
                const int* v = &tv_[4 * std::size_t(T)];
                if (tn_[4 * std::size_t(T) + std::size_t(i)] >= 0 || v[i] == a) continue; // a hull face through a
                int s = -1, t = -1;
                for (int j = 0; j < 3; ++j)
                {
                    const int w = v[F[i][j]];
                    if (w != a) (s < 0 ? s : t) = w;
                }
                if (s < 0 || t < 0 || s == b || t == b) continue;
                cand.push_back({std::min(s, t), std::max(s, t)});
            }
        std::sort(cand.begin(), cand.end());
        cand.erase(std::unique(cand.begin(), cand.end()), cand.end());
        for (auto& [s, t] : cand)
        {
            std::vector<int> rt, rv;
            if (!ring(s, t, rt, rv) || rv.size() != rt.size() + 1) continue;
            if (!((rv.front() == a && rv.back() == b) || (rv.front() == b && rv.back() == a))) continue;
            if (removeEdge(s, t, [&] { return hasEdge(a, b); }) || hasEdge(a, b)) return Rec::Recovered;
        }
        return Rec::Stuck;
    }
    // hull edge st with a single tet (s, t, u, v) on it: the tet is removed (its faces (s, t, u) and (s, t, v) were hull
    // faces; (u, v, s) and (u, v, t) become hull faces). Refused when a protected edge or face would go, or when the
    // tet is not flat (its removal would take volume off the hull: 1e-9 of the cube of its longest edge).
    bool peelHullTet(int s, int t)
    {
        if (cEdge_.count(ekey(s, t))) return false;
        std::vector<int> rt, rv;
        if (!ring(s, t, rt, rv) || rt.size() != 1 || rv.size() != 2) return false;
        const int T = rt[0], u = rv[0], v = rv[1];
        if (cFace_.count(tkey(s, t, u)) || cFace_.count(tkey(s, t, v))) return false;
        int inner = 0;
        for (int i = 0; i < 4; ++i) inner += tn_[4 * std::size_t(T) + std::size_t(i)] >= 0;
        if (inner != 2) return false;
        double l2 = 0;
        const int w[4] = {s, t, u, v};
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j)
            {
                const double *X = P(w[i]), *Y = P(w[j]);
                l2 = std::max(l2, (X[0] - Y[0]) * (X[0] - Y[0]) + (X[1] - Y[1]) * (X[1] - Y[1]) + (X[2] - Y[2]) * (X[2] - Y[2]));
            }
        if (!(std::abs(pred::orient3d(P(s), P(t), P(u), P(v))) <= 1e-9 * l2 * std::sqrt(l2))) return false;
        touch(T);
        for (int i = 0; i < 4; ++i)
        {
            const int n = tn_[4 * std::size_t(T) + std::size_t(i)];
            if (n < 0) continue;
            const int j = slotOf(n, T);
            if (j >= 0) touch(n), tn_[4 * std::size_t(n) + std::size_t(j)] = -1;
            for (int k = 0; k < 4; ++k)
            {
                const int x = tv_[4 * std::size_t(n) + std::size_t(k)];
                if (std::size_t(x) < hint_.size() && hint_[std::size_t(x)] == T)
                {
                    if (jr_.on && std::size_t(x) < jr_.nHint) jr_.hints.push_back({x, T});
                    hint_[std::size_t(x)] = n;
                }
            }
        }
        alive_[std::size_t(T)] = 0, free_.push_back(T);
        return true;
    }
    // The same when more than one hull edge lies between a and b (a flat hull part, coplanar to rounding, whose
    // triangulation differs from the input's by several diagonals: a periodic plane whose nodes moved with the boundary
    // layer): the hull faces from a towards b are walked in the plane of the hull at a, and the hull edges that the
    // segment crosses there are flipped one by one (the open-ring flip of removeEdge) wherever the two hull faces of
    // the edge make a strictly convex quad, as in the 2D recovery of a constrained edge. Only on a flat part: every
    // face walked has the normal of the first one (1e-6).
    Rec recoverEdgeOverHullWalk(int a, int b)
    {
        if (hasEdge(a, b)) return Rec::Present;
        double n[3] = {0, 0, 0};
        auto faceNormal = [&](int x, int y, int z, double* m) {
            const double *X = P(x), *Y = P(y), *Z = P(z);
            const double u[3] = {Y[0] - X[0], Y[1] - X[1], Y[2] - X[2]}, w[3] = {Z[0] - X[0], Z[1] - X[1], Z[2] - X[2]};
            m[0] = u[1] * w[2] - u[2] * w[1], m[1] = u[2] * w[0] - u[0] * w[2], m[2] = u[0] * w[1] - u[1] * w[0];
        };
        const double *A = P(a), *B = P(b);
        double e1[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]};
        const double L = std::sqrt(e1[0] * e1[0] + e1[1] * e1[1] + e1[2] * e1[2]);
        if (!(L > 0)) return Rec::Stuck;
        for (double& q : e1) q /= L;
        // the hull faces at a (third vertex index of each: the apex of the walk), their normals summed
        struct HF { int s, t; double m[3]; };
        auto hullFacesAt = [&](int v0) {
            std::vector<HF> out;
            for (int T : star(v0))
                for (int i = 0; i < 4; ++i)
                {
                    const int* v = &tv_[4 * std::size_t(T)];
                    if (tn_[4 * std::size_t(T) + std::size_t(i)] >= 0 || v[i] == v0) continue;
                    HF h{-1, -1, {0, 0, 0}};
                    for (int j = 0; j < 3; ++j)
                    {
                        const int w = v[F[i][j]];
                        if (w != v0) (h.s < 0 ? h.s : h.t) = w;
                    }
                    if (h.s < 0 || h.t < 0) continue;
                    faceNormal(v[F[i][0]], v[F[i][1]], v[F[i][2]], h.m);
                    out.push_back(h);
                }
            return out;
        };
        // the plane: the hull faces at a whose normal is perpendicular to ab (the others belong to another hull face)
        {
            const std::vector<HF> fa = hullFacesAt(a);
            if (fa.empty()) return Rec::Stuck;
            for (const HF& h : fa)
            {
                const double l = std::sqrt(h.m[0] * h.m[0] + h.m[1] * h.m[1] + h.m[2] * h.m[2]);
                if (!(l > 0)) continue;
                if (std::abs(h.m[0] * e1[0] + h.m[1] * e1[1] + h.m[2] * e1[2]) > 1e-6 * l) continue;
                if (n[0] * h.m[0] + n[1] * h.m[1] + n[2] * h.m[2] < 0) continue; // (the hull faces of one tetrahedralization are oriented alike)
                for (int q = 0; q < 3; ++q) n[q] += h.m[q];
            }
        }
        const double nl = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
        if (!(nl > 0)) return Rec::Stuck;
        for (double& q : n) q /= nl;
        const double e2[3] = {n[1] * e1[2] - n[2] * e1[1], n[2] * e1[0] - n[0] * e1[2], n[0] * e1[1] - n[1] * e1[0]};
        auto X2 = [&](int v) { const double* V = P(v); return (V[0] - A[0]) * e1[0] + (V[1] - A[1]) * e1[1] + (V[2] - A[2]) * e1[2]; };
        auto Y2 = [&](int v) { const double* V = P(v); return (V[0] - A[0]) * e2[0] + (V[1] - A[1]) * e2[1] + (V[2] - A[2]) * e2[2]; };
        auto flat = [&](const double* m) {
            const double l = std::sqrt(m[0] * m[0] + m[1] * m[1] + m[2] * m[2]);
            return l > 0 && std::abs(m[0] * n[0] + m[1] * n[1] + m[2] * n[2]) > (1 - 1e-6) * l;
        };
        // the two hull faces of hull edge st: their apexes (the ends of the open ring)
        auto apexes = [&](int s, int t, int& u, int& v) {
            std::vector<int> rt, rv;
            if (!ring(s, t, rt, rv) || rv.size() != rt.size() + 1) return false;
            u = rv.front(), v = rv.back();
            return true;
        };
        const double tol = 1e-9 * L;
        for (int iter = 0; iter < 256; ++iter)
        {
            if (hasEdge(a, b)) return Rec::Recovered;
            // the hull edges crossed by ab, from a
            std::vector<std::pair<int, int>> crossed;
            int s = -1, t = -1, apex = a;
            for (const HF& h : hullFacesAt(a))
            {
                if (!flat(h.m)) continue;
                const double ys = Y2(h.s), yt = Y2(h.t);
                if (!((ys > tol && yt < -tol) || (ys < -tol && yt > tol))) continue;
                const double xc = X2(h.s) + (X2(h.t) - X2(h.s)) * ys / (ys - yt);
                if (xc > tol) { s = h.s, t = h.t; break; }
            }
            if (s < 0) return Rec::Stuck;
            bool reached = false;
            for (int guard = 0; guard < 256; ++guard)
            {
                crossed.push_back({s, t});
                int u = -1, v = -1;
                if (!apexes(s, t, u, v)) return Rec::Stuck;
                const int w = u == apex ? v : u;
                if (u != apex && v != apex) return Rec::Stuck;
                if (w == b) { reached = true; break; }
                double m[3];
                faceNormal(s, t, w, m);
                if (!flat(m)) return Rec::Stuck;
                const double yw = Y2(w), ys = Y2(s);
                if (std::abs(yw) <= tol) return Rec::Stuck; // a hull vertex on the segment
                // w is on the side of s: the segment leaves through (w, t); else through (s, w). The apex of the
                // next step is the vertex left behind.
                if ((yw > 0) == (ys > 0)) apex = s, s = w;
                else apex = t, t = w;
            }
            if (!reached) return Rec::Stuck;
            bool flipped = false;
            for (auto& [p, q] : crossed)
            {
                int u = -1, v = -1;
                if (!apexes(p, q, u, v)) continue;
                // strictly convex quad (p, u, q, v) in the plane: p and q on opposite sides of the line uv
                const double ux = X2(u), uy = Y2(u), vx = X2(v), vy = Y2(v);
                const double sp = (vx - ux) * (Y2(p) - uy) - (vy - uy) * (X2(p) - ux), sq = (vx - ux) * (Y2(q) - uy) - (vy - uy) * (X2(q) - ux);
                const double sc = 1e-9 * L * L;
                if (!((sp > sc && sq < -sc) || (sp < -sc && sq > sc))) continue;
                // one tet on the hull edge and uv is its other edge: a flat tet lying on the hull (its four vertices
                // coplanar to rounding). It is taken off: its two inner faces become the hull faces.
                if (peelHullTet(p, q)) { flipped = true; break; }
                if (removeEdge(p, q, [&] { return hasEdge(u, v); })) { flipped = true; break; }
            }
            if (!flipped) return Rec::Stuck;
        }
        return hasEdge(a, b) ? Rec::Recovered : Rec::Stuck;
    }
    // ---- conforming last resort (harvestConformity): what the flips and the inner Steiner points could not recover is
    // first made conforming with points ON the missing edges and triangles (a point where the edge crosses a tet face,
    // where a tet edge pierces the triangle: each one removes a crossing, so it ends), then every such point is taken
    // off the surface again: it is parted in two (partVertex), one copy just inside and one just outside the surface,
    // and the gap between the two is filled with tets on a triangulation of the surface polygon around it that does not
    // use the point. The input triangles come out unchanged; the Steiner points left are strictly off the surface
    // (George, Borouchaki, Saltel 2003; Chen et al. 2017, step 2).
    struct SegHit
    {
        bool face = true;
        int t = -1, i = -1; // face i of tet t
        int s = -1, e = -1; // or the tet edge (s, e)
        double x[3] = {0, 0, 0}; // the point of the segment there
        double off = 0; // |parameter - 1/2|
    };
    // what the open segment ab crosses, the crossings nearest its middle first; false: it runs through a vertex
    bool segmentHits(int a, int b, std::vector<SegHit>& out)
    {
        out.clear();
        const Crossing c = segmentCrossings(a, b);
        if (c.vertex) return false;
        const double *A = P(a), *B = P(b);
        for (auto& [t, i] : c.faces)
        {
            const int* v = &tv_[4 * std::size_t(t)];
            const double sa = pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), A), sb = pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), B);
            SegHit h;
            h.t = t, h.i = i;
            const double w = sa / (sa - sb);
            for (int q = 0; q < 3; ++q) h.x[q] = A[q] + w * (B[q] - A[q]);
            h.off = std::abs(w - 0.5);
            out.push_back(h);
        }
        for (auto& [s, e] : c.edges)
        {
            // the point of ab nearest the line se
            const double *S = P(s), *E = P(e);
            const double u[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]}, w[3] = {E[0] - S[0], E[1] - S[1], E[2] - S[2]}, r[3] = {A[0] - S[0], A[1] - S[1], A[2] - S[2]};
            const double uu = u[0] * u[0] + u[1] * u[1] + u[2] * u[2], uw = u[0] * w[0] + u[1] * w[1] + u[2] * w[2], ww = w[0] * w[0] + w[1] * w[1] + w[2] * w[2];
            const double ur = u[0] * r[0] + u[1] * r[1] + u[2] * r[2], wr = w[0] * r[0] + w[1] * r[1] + w[2] * r[2];
            const double den = uu * ww - uw * uw;
            if (!(den > 0)) continue;
            // the point of se nearest ab (the split point of the tet edge; it lies on ab to rounding)
            const double te = (uu * wr - uw * ur) / den, ta = (uw * wr - ww * ur) / den;
            if (!(te > 0 && te < 1)) continue;
            SegHit h;
            h.face = false, h.s = s, h.e = e;
            for (int q = 0; q < 3; ++q) h.x[q] = S[q] + te * w[q];
            h.off = std::abs(ta - 0.5);
            out.push_back(h);
        }
        std::stable_sort(out.begin(), out.end(), [](const SegHit& p, const SegHit& q) { return p.off < q.off; });
        return true;
    }
    // a point on the crossing (it replaces the two tets of the face, or the ring of the edge); its index, or -1
    int addSteinerAt(const SegHit& h)
    {
        if (!h.face) return splitEdgeAt(h.s, h.e, h.x);
        const int u = tn_[4 * std::size_t(h.t) + std::size_t(h.i)];
        if (u < 0) return -1;
        return addSteinerInto(h.x[0], h.x[1], h.x[2], {h.t, u});
    }
    void unprotectEdge(int a, int b) { cEdge_.erase(ekey(a, b)); }
    void unprotectFace(int a, int b, int c) { cFace_.erase(tkey(a, b, c)); }
    // the tet edges that pierce the open triangle abc, with the piercing points; 'on' (sorted): the vertices that lie
    // on the triangle by construction (its corners, the points placed on its edges and on it): an edge from one of
    // them never pierces. false: degenerate (an edge through a side of the triangle, a foreign vertex on it)
    struct Pierce
    {
        int s, e;
        double x[3];
    };
    bool trianglePiercings(int a, int b, int c, const std::vector<int>& on, std::vector<Pierce>& out)
    {
        out.clear();
        auto isOn = [&](int v) { return std::binary_search(on.begin(), on.end(), v); };
        std::vector<int> todo;
        std::unordered_set<int> seen;
        for (int v : on)
            for (int t : star(v))
                if (seen.insert(t).second) todo.push_back(t);
        std::unordered_set<std::uint64_t> edgeSeen;
        bool ok = true;
        for (std::size_t k = 0; k < todo.size(); ++k)
        {
            const int t = todo[k];
            const int* v = &tv_[4 * std::size_t(t)];
            bool hit = false;
            for (int i = 0; i < 4; ++i)
                for (int j = i + 1; j < 4; ++j)
                {
                    const int s = v[i], u = v[j];
                    if (isOn(s) || isOn(u)) continue;
                    const double ss = pred::orient3d(P(a), P(b), P(c), P(s)), su = pred::orient3d(P(a), P(b), P(c), P(u));
                    if (!((ss > 0 && su < 0) || (ss < 0 && su > 0))) continue;
                    const double s1 = pred::orient3d(P(s), P(u), P(a), P(b)), s2 = pred::orient3d(P(s), P(u), P(b), P(c)), s3 = pred::orient3d(P(s), P(u), P(c), P(a));
                    if ((s1 > 0 && s2 > 0 && s3 > 0) || (s1 < 0 && s2 < 0 && s3 < 0))
                    {
                        hit = true;
                        if (edgeSeen.insert(ekey(s, u)).second)
                        {
                            Pierce p{s, u, {0, 0, 0}};
                            const double w = ss / (ss - su);
                            for (int q = 0; q < 3; ++q) p.x[q] = P(s)[q] + w * (P(u)[q] - P(s)[q]);
                            out.push_back(p);
                        }
                    }
                    else if (s1 == 0 || s2 == 0 || s3 == 0)
                    {
                        const int pos = (s1 > 0) + (s2 > 0) + (s3 > 0), neg = (s1 < 0) + (s2 < 0) + (s3 < 0);
                        if (!(pos && neg)) ok = false;
                    }
                }
            if (!hit) continue;
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                if (u >= 0 && seen.insert(u).second) todo.push_back(u);
            }
        }
        return ok;
    }
    // a point on the tet edge se: every tet around the edge becomes two (se may be a hull edge: its two hull faces are
    // split with it). Its index, or -1 (a new tet would not be positive, or se / a face on it is protected).
    int splitEdgeAt(int s, int e, const double* x)
    {
        std::vector<int> rt, rv;
        if (!ring(s, e, rt, rv)) return -1;
        const int v = int(p_.size() / 3);
        p_.push_back(x[0]), p_.push_back(x[1]), p_.push_back(x[2]);
        std::vector<std::array<int, 4>> nv;
        bool ok = true;
        for (std::size_t k = 0; ok && k < rt.size(); ++k)
        {
            const int* w = &tv_[4 * std::size_t(rt[k])];
            for (int end : {s, e})
            {
                std::array<int, 4> a{w[0], w[1], w[2], w[3]};
                for (int& y : a)
                    if (y == end) y = v;
                ok = ok && pred::orient3d(P(a[0]), P(a[1]), P(a[2]), P(a[3])) > 0;
                nv.push_back(a);
            }
        }
        std::vector<int> made;
        std::vector<std::array<int, 4>> old;
        if (!ok || !replace(rt, nv, made, old))
        {
            p_.resize(p_.size() - 3);
            return -1;
        }
        return v;
    }
    // the faces of the tets whose three vertices are all in 'on' (sorted)
    std::vector<Tri> facesAmong(const std::vector<int>& on)
    {
        std::vector<Tri> out;
        auto isOn = [&](int v) { return std::binary_search(on.begin(), on.end(), v); };
        for (int v0 : on)
            for (int t : star(v0))
            {
                const int* v = &tv_[4 * std::size_t(t)];
                for (int i = 0; i < 4; ++i)
                    if (isOn(v[F[i][0]]) && isOn(v[F[i][1]]) && isOn(v[F[i][2]])) out.push_back(tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]]));
            }
        std::sort(out.begin(), out.end());
        out.erase(std::unique(out.begin(), out.end()), out.end());
        return out;
    }
    // Vertex q lies on a surface whose triangles around it are the tet faces (q, ring[i], ring[i + 1]) (ring: closed).
    // q is parted: the tets on the side that d points to keep q, moved a little along d; those on the other side get a
    // new vertex moved the other way (q1, q2: the two vertices; q1 is q, except when there are tets on one side only
    // - the surface is on the hull - : then q1 is a new vertex, q is left unused and q2 is -1); the gap is filled with the tets (triangle, q) and (triangle, q2) over a triangulation of the ring polygon
    // without q ('tris': its triangles; the one with the best worst triangle among the valid ones). d0 < d1 >= 0: the
    // triangulation must hold the diagonal (ring[d0], ring[d1]) (q on an input edge: its two neighbours on it).
    // Protected edges / faces through q must be unprotected by the caller. Nothing changes on failure. q must have been
    // added after the open checkpoint (its coordinates are not journalled).
    bool partVertex(int q, const std::vector<int>& rg, const double* d, int d0, int d1, std::vector<Tri>& tris, int& q1, int& q2)
    {
        tris.clear(), q1 = q2 = -1;
        const int n = int(rg.size());
        if (n < 3 || n > 48) return false;
        const std::vector<int> S = star(q);
        if (S.empty()) return false;
        auto ringNext = [&](int x, int y) {
            for (int i = 0; i < n; ++i)
                if ((rg[std::size_t(i)] == x && rg[std::size_t((i + 1) % n)] == y) || (rg[std::size_t(i)] == y && rg[std::size_t((i + 1) % n)] == x)) return true;
            return false;
        };
        double h = 1e300;
        for (int v : rg)
        {
            const double *X = P(v), *Q = P(q);
            h = std::min(h, std::sqrt((X[0] - Q[0]) * (X[0] - Q[0]) + (X[1] - Q[1]) * (X[1] - Q[1]) + (X[2] - Q[2]) * (X[2] - Q[2])));
        }
        if (!(h > 0) || h > 1e299) return false;
        const double Q0[3] = {P(q)[0], P(q)[1], P(q)[2]};
        // sides: 1 = the side of d, 2 = the other one; the star is cut along the surface faces
        std::vector<char> side(S.size(), 0);
        auto idx = [&](int t) {
            for (std::size_t k = 0; k < S.size(); ++k)
                if (S[k] == t) return int(k);
            return -1;
        };
        bool hullAtQ = false;
        std::vector<int> todo;
        for (std::size_t k = 0; k < S.size(); ++k)
        {
            const int* v = &tv_[4 * std::size_t(S[k])];
            for (int i = 0; i < 4; ++i)
            {
                if (v[i] == q) continue;
                int x = -1, y = -1;
                for (int j = 0; j < 3; ++j)
                {
                    const int w = v[F[i][j]];
                    if (w != q) (x < 0 ? x : y) = w;
                }
                if (tn_[4 * std::size_t(S[k]) + std::size_t(i)] < 0) hullAtQ = true;
                if (!ringNext(x, y)) continue;
                // a surface face (q, x, y): this tet is on the side of its fourth vertex v[i]
                const double D[3] = {Q0[0] + h * d[0], Q0[1] + h * d[1], Q0[2] + h * d[2]};
                const double ow = pred::orient3d(Q0, P(x), P(y), P(v[i])), od = pred::orient3d(Q0, P(x), P(y), D);
                if (ow == 0 || od == 0) return false;
                const char sd = ((ow > 0) == (od > 0)) ? 1 : 2;
                if (side[k] && side[k] != sd) return false;
                if (!side[k]) side[k] = sd, todo.push_back(int(k));
            }
        }
        for (std::size_t z = 0; z < todo.size(); ++z)
        {
            const int k = todo[z];
            const int* v = &tv_[4 * std::size_t(S[std::size_t(k)])];
            for (int i = 0; i < 4; ++i)
            {
                if (v[i] == q) continue;
                int x = -1, y = -1;
                for (int j = 0; j < 3; ++j)
                {
                    const int w = v[F[i][j]];
                    if (w != q) (x < 0 ? x : y) = w;
                }
                if (ringNext(x, y)) continue;
                const int u = tn_[4 * std::size_t(S[std::size_t(k)]) + std::size_t(i)];
                if (u < 0) continue;
                const int m = idx(u);
                if (m < 0) return false;
                if (side[std::size_t(m)] && side[std::size_t(m)] != side[std::size_t(k)]) return false;
                if (!side[std::size_t(m)]) side[std::size_t(m)] = side[std::size_t(k)], todo.push_back(m);
            }
        }
        bool has1 = false, has2 = false;
        for (char c : side)
        {
            if (!c) return false;
            (c == 1 ? has1 : has2) = true;
        }
        if (has1 && has2 && hullAtQ) return false; // the copy on the outer side would leave the hull
        // one side only (the surface is on the hull): the point moves to the side that has the tets
        const double sg = has1 ? 1.0 : -1.0;
        const bool two = has1 && has2;
        const char sideA = has1 ? 1 : 2;
        // The tets of one side with q at X: the side's tets of the star, grown wherever a face does not see X (a flat
        // tet lying in the surface beside q, the tets around a tet edge that passes over the surface polygon: they
        // are in the way of the gap tets and go with the cavity). 'cav': the tets replaced, 'nt': the new ones with
        // vertex 'vid' at X. false: X is not reachable (hull, protected face, the other side).
        auto buildSide = [&](char sd, const double* X, int vid, std::vector<int>& cav, std::vector<std::array<int, 4>>& nt) {
            cav.clear(), nt.clear();
            for (std::size_t k = 0; k < S.size(); ++k)
                if (side[k] == sd) cav.push_back(S[k]);
            auto inCav = [&](int t) { return std::find(cav.begin(), cav.end(), t) != cav.end(); };
            for (bool grown = true; grown;)
            {
                grown = false;
                nt.clear();
                for (std::size_t k = 0; k < cav.size() && !grown; ++k)
                {
                    const int t = cav[k];
                    const int* v = &tv_[4 * std::size_t(t)];
                    const bool hasQ = v[0] == q || v[1] == q || v[2] == q || v[3] == q;
                    for (int i = 0; i < 4; ++i)
                    {
                        if (hasQ && v[i] != q) continue; // a face through q: inside the star, or on the surface
                        const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                        if (u >= 0 && inCav(u)) continue;
                        if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), X) > 0)
                        {
                            std::array<int, 4> a{v[0], v[1], v[2], v[3]};
                            a[std::size_t(i)] = vid;
                            nt.push_back(a);
                            continue;
                        }
                        if (u < 0 || idx(u) >= 0 || cav.size() >= 256) return false;
                        if (mayFace(v[F[i][0]], v[F[i][1]], v[F[i][2]]) && cFace_.count(tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]]))) return false;
                        cav.push_back(u), grown = true;
                        break;
                    }
                }
            }
            return true;
        };
        // triangulation of the ring polygon: every triangle (i < j < k) seen the same way round from X1 and the other
        // way round from X2; the worst triangle (area / sum of the squared sides) as large as possible
        std::vector<double> best(std::size_t(n) * std::size_t(n));
        std::vector<int> via(std::size_t(n) * std::size_t(n));
        auto triangulate = [&](const double* X1, const double* X2, int sigma) {
            std::fill(best.begin(), best.end(), -1.0), std::fill(via.begin(), via.end(), -1);
            auto B = [&](int i, int k) -> double& { return best[std::size_t(i) * std::size_t(n) + std::size_t(k)]; };
            auto good = [&](int i, int j, int k) -> double {
                if (d1 > d0 && d0 >= 0)
                {
                    const bool in = (i > d0 && i < d1) || (j > d0 && j < d1) || (k > d0 && k < d1);
                    const bool outv = (i < d0 || i > d1) || (j < d0 || j > d1) || (k < d0 || k > d1);
                    if (in && outv) return -1.0;
                }
                const double *R0 = P(rg[std::size_t(i)]), *R1 = P(rg[std::size_t(j)]), *R2 = P(rg[std::size_t(k)]);
                const double o1 = pred::orient3d(R0, R1, R2, X1);
                if (!(sigma > 0 ? o1 > 0 : o1 < 0)) return -1.0;
                if (X2)
                {
                    const double o2 = pred::orient3d(R0, R1, R2, X2);
                    if (!(sigma > 0 ? o2 < 0 : o2 > 0)) return -1.0;
                }
                const double u[3] = {R1[0] - R0[0], R1[1] - R0[1], R1[2] - R0[2]}, w[3] = {R2[0] - R0[0], R2[1] - R0[1], R2[2] - R0[2]}, z[3] = {R2[0] - R1[0], R2[1] - R1[1], R2[2] - R1[2]};
                const double c[3] = {u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]};
                const double den = u[0] * u[0] + u[1] * u[1] + u[2] * u[2] + w[0] * w[0] + w[1] * w[1] + w[2] * w[2] + z[0] * z[0] + z[1] * z[1] + z[2] * z[2];
                return den > 0 ? std::sqrt(c[0] * c[0] + c[1] * c[1] + c[2] * c[2]) / den : 0.0;
            };
            for (int i = 0; i + 1 < n; ++i) B(i, i + 1) = 1e300;
            for (int len = 2; len < n; ++len)
                for (int i = 0; i + len < n; ++i)
                {
                    const int k = i + len;
                    for (int j = i + 1; j < k; ++j)
                    {
                        if (B(i, j) < 0 || B(j, k) < 0) continue;
                        const double g = good(i, j, k);
                        if (g < 0) continue;
                        const double m = std::min(g, std::min(B(i, j), B(j, k)));
                        if (m > B(i, k)) B(i, k) = m, via[std::size_t(i) * std::size_t(n) + std::size_t(k)] = j;
                    }
                }
            return B(0, n - 1) >= 0;
        };
        static const double eps[] = {0.25, 0.15, 0.08, 0.04, 0.02, 0.01, 3e-3, 1e-3, 1e-4, 1e-5, 1e-6, 1e-7, 1e-8};
        const int nEps = int(sizeof eps / sizeof eps[0]);
        // two sides: q stays the vertex of the first side, the other side gets a new one. One side (the surface is on
        // the hull): the copy is a new vertex and q is left without a tet (its faces on the hull go, and the faces
        // of the new tets there must not be taken for them)
        const int vNew = int(p_.size() / 3);
        const int v1 = two ? q : vNew, v2 = two ? vNew : -1;
        for (int k = 0; k < nEps; ++k)
        {
            const double X1[3] = {Q0[0] + sg * eps[k] * h * d[0], Q0[1] + sg * eps[k] * h * d[1], Q0[2] + sg * eps[k] * h * d[2]};
            const double X2[3] = {Q0[0] - sg * eps[k] * h * d[0], Q0[1] - sg * eps[k] * h * d[1], Q0[2] - sg * eps[k] * h * d[2]};
            std::vector<int> cavA, cavB;
            std::vector<std::array<int, 4>> nv, nvB;
            if (!buildSide(sideA, X1, v1, cavA, nv) || (two && !buildSide(char(3 - sideA), X2, v2, cavB, nvB))) continue;
            bool ok = true;
            for (int t : cavB) ok = ok && std::find(cavA.begin(), cavA.end(), t) == cavA.end();
            if (!ok) continue;
            int sigma = 0;
            for (int sgn : {1, -1})
                if (!sigma && triangulate(X1, two ? X2 : nullptr, sgn)) sigma = sgn;
            if (!sigma) continue;
            // the new tets
            if (two)
            {
                p_.push_back(X2[0]), p_.push_back(X2[1]), p_.push_back(X2[2]);
                double* pq = &p_[3 * std::size_t(q)];
                pq[0] = X1[0], pq[1] = X1[1], pq[2] = X1[2];
            }
            else p_.push_back(X1[0]), p_.push_back(X1[1]), p_.push_back(X1[2]);
            nv.insert(nv.end(), nvB.begin(), nvB.end());
            cavA.insert(cavA.end(), cavB.begin(), cavB.end());
            std::vector<std::pair<int, int>> stack{{0, n - 1}};
            std::vector<Tri> made3;
            while (ok && !stack.empty())
            {
                auto [i, kk] = stack.back();
                stack.pop_back();
                if (kk - i < 2) continue;
                const int j = via[std::size_t(i) * std::size_t(n) + std::size_t(kk)];
                if (j < 0) { ok = false; break; }
                std::array<int, 4> a{rg[std::size_t(i)], rg[std::size_t(j)], rg[std::size_t(kk)], v1};
                ok = positive(a);
                nv.push_back(a);
                if (two)
                {
                    std::array<int, 4> b{rg[std::size_t(i)], rg[std::size_t(j)], rg[std::size_t(kk)], v2};
                    ok = ok && positive(b);
                    nv.push_back(b);
                }
                made3.push_back(Tri{rg[std::size_t(i)], rg[std::size_t(j)], rg[std::size_t(kk)]});
                stack.push_back({i, j}), stack.push_back({j, kk});
            }
            for (auto& a : nv) ok = ok && pred::orient3d(P(a[0]), P(a[1]), P(a[2]), P(a[3])) > 0;
            std::vector<int> made;
            std::vector<std::array<int, 4>> old;
            if (ok && replace(cavA, nv, made, old))
            {
                tris = made3, q1 = v1, q2 = v2;
                return true;
            }
            if (two)
            {
                double* pq = &p_[3 * std::size_t(q)];
                pq[0] = Q0[0], pq[1] = Q0[1], pq[2] = Q0[2];
            }
            p_.resize(p_.size() - 3);
        }
        return false;
    }
    // vertex x moved along the unit direction d to the offset (one of 'steps', lengths) where the worst shape of its
    // tets is best; it stays where it is when no step improves it. (x: added after the open checkpoint, see partVertex)
    bool slideVertex(int x, const double* d, const std::vector<double>& steps)
    {
        const std::vector<int> S = star(x);
        if (S.empty()) return false;
        double* p = &p_[3 * std::size_t(x)];
        const double o[3] = {p[0], p[1], p[2]};
        auto worst = [&] {
            double w = 1e300;
            for (int t : S) w = std::min(w, shape(t));
            return w;
        };
        double bestW = worst(), bestS = 0;
        for (double s : steps)
        {
            for (int k = 0; k < 3; ++k) p[k] = o[k] + s * d[k];
            const double w = worst();
            if (w > bestW) bestW = w, bestS = s;
        }
        for (int k = 0; k < 3; ++k) p[k] = o[k] + bestS * d[k];
        if (bestS == 0) return false;
        for (int t : S) dropSphere(t);
        bbOn_ = false;
        return true;
    }
    // an inner recovery point whose tets are poor leaves again when one of its neighbours can take its tets and the
    // worst of them gets better (edge collapse v -> u: the tets on the edge go, the others get u for v). The surface is
    // not touched: v is on no input edge / triangle, and protected edges / faces inside its tets refuse the step.
    // false: nothing changed. v stays in the point list without a tet.
    bool collapseInner(int v, double below)
    {
        const std::vector<int> S = star(v);
        if (S.empty() || S.size() > 96) return false;
        double oldW = 1e300;
        std::size_t oldBad = 0, bestBad = 0;
        std::vector<int> nb;
        for (int t : S)
        {
            const double q0 = shape(t);
            oldW = std::min(oldW, q0), oldBad += q0 < below;
            const int* w = &tv_[4 * std::size_t(t)];
            for (int i = 0; i < 4; ++i)
                if (w[i] != v)
                {
                    if (tn_[4 * std::size_t(t) + std::size_t(i)] < 0) return false; // v on the hull
                    nb.push_back(w[i]);
                }
        }
        if (!(oldW < below)) return false;
        std::sort(nb.begin(), nb.end());
        nb.erase(std::unique(nb.begin(), nb.end()), nb.end());
        int bestU = -1;
        double bestW = oldW;
        for (int u : nb)
        {
            double w = 1e300;
            std::size_t bad = 0;
            for (std::size_t k = 0; k < S.size() && w > oldW; ++k)
            {
                const int* x = &tv_[4 * std::size_t(S[k])];
                if (x[0] == u || x[1] == u || x[2] == u || x[3] == u) continue;
                int n[4] = {x[0], x[1], x[2], x[3]};
                for (int i = 0; i < 4; ++i)
                    if (n[i] == v) n[i] = u;
                if (!(pred::orient3d(P(n[0]), P(n[1]), P(n[2]), P(n[3])) > 0)) { w = -1; break; }
                const double q1 = shape(n[0], n[1], n[2], n[3]);
                w = std::min(w, q1), bad += q1 < below;
            }
            // (fewer poor tets first, then the better worst one; never more poor tets or a worse worst one)
            if (!(w > oldW) || w >= 1e300 || bad > oldBad) continue;
            if (bestU < 0 || bad < bestBad || (bad == bestBad && w > bestW)) bestW = w, bestBad = bad, bestU = u;
        }
        if (bestU < 0) return false;
        std::vector<std::array<int, 4>> nv, old;
        for (int t : S)
        {
            const int* x = &tv_[4 * std::size_t(t)];
            if (x[0] == bestU || x[1] == bestU || x[2] == bestU || x[3] == bestU) continue;
            std::array<int, 4> n{x[0], x[1], x[2], x[3]};
            for (int i = 0; i < 4; ++i)
                if (n[std::size_t(i)] == v) n[std::size_t(i)] = bestU;
            nv.push_back(n);
        }
        std::vector<int> made;
        return !nv.empty() && replace(S, nv, made, old);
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
    struct EdgeOps // keys of real vertex pairs never have all bits set
    {
        static std::uint64_t none() { return ~std::uint64_t(0); }
        static std::uint64_t gone() { return ~std::uint64_t(0) - 1; }
        static std::size_t hash(std::uint64_t k) { return std::size_t((k * 0x9E3779B97F4A7C15ull) >> 24); }
    };
    struct FaceOps
    {
        static Tri none() { return Tri{-1, -1, -1}; }
        static Tri gone() { return Tri{-2, -2, -2}; }
        static std::size_t hash(const Tri& t)
        {
            const std::uint64_t h = std::uint64_t(std::uint32_t(t[0])) * 0x9E3779B97F4A7C15ull ^ std::uint64_t(std::uint32_t(t[1])) * 0xC2B2AE3D27D4EB4Full ^
                                    std::uint64_t(std::uint32_t(t[2])) * 0x165667B19E3779F9ull;
            return std::size_t((h ^ (h >> 29)) * 0xBF58476D1CE4E5B9ull >> 24);
        }
    };
    FlatSet<std::uint64_t, EdgeOps> cEdge_;
    FlatSet<Tri, FaceOps> cFace_;
    std::vector<int> hint_; // a live tet of each vertex (may be stale)
    bool splitOnly_ = false;
    FlipStats fs_;
    struct Journal
    {
        bool on = false;
        std::size_t slots = 0, np = 0, nHint = 0, freeLow = 0;
        std::vector<int> freeSaved;                // free list entries below freeLow, in the order they were taken
        std::vector<int> slotId, slotData;         // slots changed (first change only): 4 vertices, 4 neighbours, alive
        std::vector<std::pair<int, int>> hints;    // (vertex, old hint)
        std::vector<std::uint64_t> edges;          // protected entities added
        std::vector<Tri> faces;
        std::vector<int> cverts;
        std::vector<unsigned> mark;
        unsigned stamp = 0;
        Stats st;
        FlipStats fs;
        int last = 0;
        std::uint64_t walkRng = 0;
    };
    Journal jr_;
    // before any change of slot t while a checkpoint is open
    void touch(int t)
    {
        Journal& j = jr_;
        if (!j.on || std::size_t(t) >= j.slots || j.mark[std::size_t(t)] == j.stamp) return;
        j.mark[std::size_t(t)] = j.stamp;
        j.slotId.push_back(t);
        const int *v = &tv_[4 * std::size_t(t)], *n = &tn_[4 * std::size_t(t)];
        j.slotData.insert(j.slotData.end(), v, v + 4), j.slotData.insert(j.slotData.end(), n, n + 4), j.slotData.push_back(alive_[std::size_t(t)]);
    }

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
        // small sets (a flip or a ring of a few tets): linear searches, no hashing
        std::vector<Tri>& newF = rF_;
        std::vector<std::uint64_t>& newE = rE_;
        newF.clear(), newE.clear();
        for (auto& v : nv)
        {
            for (int i = 0; i < 4; ++i) newF.push_back(tkey(v[std::size_t(F[i][0])], v[std::size_t(F[i][1])], v[std::size_t(F[i][2])]));
            for (int i = 0; i < 4; ++i)
                for (int j = i + 1; j < 4; ++j) newE.push_back(ekey(v[std::size_t(i)], v[std::size_t(j)]));
        }
        auto hasF = [&](const Tri& k) { return std::find(newF.begin(), newF.end(), k) != newF.end(); };
        auto hasE = [&](std::uint64_t k) { return std::find(newE.begin(), newE.end(), k) != newE.end(); };
        auto isOld = [&](int u) { return std::find(old.begin(), old.end(), u) != old.end(); };
        // outer faces of the old set: (key, outside tet, its slot)
        using OF = ROF;
        std::vector<OF>& outer = rO_;
        outer.clear();
        for (int t : old)
        {
            const int* v = &tv_[4 * std::size_t(t)];
            for (int i = 0; i < 4; ++i)
            {
                const Tri k = tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]]);
                const int u = tn_[4 * std::size_t(t) + std::size_t(i)];
                if (u >= 0 && isOld(u)) continue;
                outer.push_back({k, u, u >= 0 ? slotOf(u, t) : -1});
                // an interior outer face must stay (same region); a hull face may change (open edge rings)
                if (u >= 0 && !hasF(k)) return false;
            }
            for (int i = 0; i < 4; ++i)
            {
                if (mayFace(v[F[i][0]], v[F[i][1]], v[F[i][2]]))
                {
                    const Tri k = tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]]);
                    if (cFace_.count(k) && !hasF(k)) return false;
                }
                for (int j = i + 1; j < 4; ++j)
                    if (mayEdge(v[i], v[j]) && cEdge_.count(ekey(v[i], v[j])) && !hasE(ekey(v[i], v[j]))) return false;
            }
        }
        oldv.clear();
        for (int t : old)
        {
            const int* v = &tv_[4 * std::size_t(t)];
            oldv.push_back({v[0], v[1], v[2], v[3]});
            touch(t);
            alive_[std::size_t(t)] = 0;
        }
        made.clear();
        using IF = RIF;
        std::vector<IF>& inner = rI_;
        inner.clear();
        for (auto& v : nv)
        {
            const int t = newTet(v[0], v[1], v[2], v[3]);
            made.push_back(t);
            for (int i = 0; i < 4; ++i)
            {
                const Tri k = tkey(v[std::size_t(F[i][0])], v[std::size_t(F[i][1])], v[std::size_t(F[i][2])]);
                auto o = std::find_if(outer.begin(), outer.end(), [&](const OF& f) { return f.k == k; });
                if (o != outer.end())
                {
                    tn_[4 * std::size_t(t) + std::size_t(i)] = o->u;
                    if (o->u >= 0) touch(o->u), tn_[4 * std::size_t(o->u) + std::size_t(o->slot)] = t;
                    continue;
                }
                auto in = std::find_if(inner.begin(), inner.end(), [&](const IF& f) { return f.k == k; });
                if (in == inner.end()) inner.push_back({k, t, i});
                else
                {
                    tn_[4 * std::size_t(t) + std::size_t(i)] = in->t;
                    tn_[4 * std::size_t(in->t) + std::size_t(in->i)] = t;
                    *in = inner.back(), inner.pop_back();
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
            double q[7][7]; // n <= 7 (checked above)
            int via[7][7];
            for (int i = 0; i < n; ++i)
                for (int k = 0; k < n; ++k) q[i][k] = -1, via[i][k] = -1;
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
        bbOn_ = false;
        for (int t : S) dropSphere(t);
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
        if (mayFace(a, b, c) && cFace_.count(tkey(a, b, c))) return false;
        // valid iff the segment pq crosses the triangle abc in its interior: the three new tets have one orientation
        std::array<int, 4> n1{a, b, p, q}, n2{b, c, p, q}, n3{c, a, p, q};
        const double o1 = pred::orient3d(P(a), P(b), P(p), P(q)), o2 = pred::orient3d(P(b), P(c), P(p), P(q)), o3 = pred::orient3d(P(c), P(a), P(p), P(q));
        if (!((o1 > 0 && o2 > 0 && o3 > 0) || (o1 < 0 && o2 < 0 && o3 < 0))) return false;
        if (!positive(n1) || !positive(n2) || !positive(n3)) return false;
        if (!replace({t, u2}, {n1, n2, n3}, made, old)) return false;
        ++fs_.flips23;
        return true;
    }
    // edge ab of tet T has exactly three tets around it (a closed ring)
    bool ringOf3(int T, int a, int b) const
    {
        int cur = T, from = -1;
        for (int j = 0; j < 4 && from < 0; ++j)
            if (tv_[4 * std::size_t(T) + std::size_t(j)] != a && tv_[4 * std::size_t(T) + std::size_t(j)] != b) from = tv_[4 * std::size_t(T) + std::size_t(j)];
        for (int step = 0; step < 3; ++step)
        {
            // cross the face opposite 'from' (it holds a, b and the other vertex 'to'), which is 'from' of the next tet
            const int* v = &tv_[4 * std::size_t(cur)];
            int slot = -1, to = -1;
            for (int j = 0; j < 4; ++j)
            {
                if (v[j] == from) slot = j;
                else if (v[j] != a && v[j] != b) to = v[j];
            }
            if (slot < 0 || to < 0) return false;
            const int u = tn_[4 * std::size_t(cur) + std::size_t(slot)];
            if (u < 0 || (u == T && step < 2)) return false;
            cur = u, from = to;
        }
        return cur == T;
    }
    // the tets around edge st in rotation order, and the ring vertices between them
    // the tets around edge st in rotation order and the ring vertices between them; on the boundary of the
    // tetrahedralization (after dropFar) the ring is open: n tets, n + 1 vertices from one boundary face to the other
    bool ring(int s, int t, std::vector<int>& tets, std::vector<int>& verts)
    {
        tets.clear(), verts.clear();
        const int t0 = starFind(s, [&](int x) { return has(x, t); });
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
        std::vector<int>&fwdT = ringF_[0], &fwdV = ringF_[1];
        fwdT.assign(1, t0), fwdV.assign({x, y});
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
        std::vector<int>&bwdT = ringF_[2], &bwdV = ringF_[3];
        bwdT.clear(), bwdV.clear();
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
            // (tables on the stack for the usual small rings)
            char okS[81];
            int viaS[81];
            std::vector<char> okV;
            std::vector<int> viaV;
            if (n > 9) okV.resize(std::size_t(n) * std::size_t(n)), viaV.resize(std::size_t(n) * std::size_t(n));
            char* const okP = n > 9 ? okV.data() : okS;
            int* const viaP = n > 9 ? viaV.data() : viaS;
            for (int i = 0; i < n * n; ++i) okP[i] = 0, viaP[i] = -1;
            struct Row
            {
                char* p;
                char& operator[](std::size_t k) const { return p[k]; }
            };
            struct RowI
            {
                int* p;
                int& operator[](std::size_t k) const { return p[k]; }
            };
            struct Tab
            {
                char* p;
                int n;
                Row operator[](std::size_t i) const { return Row{p + i * std::size_t(n)}; }
            } ok{okP, n};
            struct TabI
            {
                int* p;
                int n;
                RowI operator[](std::size_t i) const { return RowI{p + i * std::size_t(n)}; }
            } via{viaP, n};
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
    std::vector<int> cavBuf_, starBuf_, ringF_[4];
    std::vector<BF> bndBuf_;
    std::vector<std::pair<std::uint64_t, int>> pairBuf_; // (edge key, 4 * tet + face)
    std::vector<std::pair<std::uint64_t, int>> ptab_;    // pairing table
    std::vector<std::uint64_t> edgeBuf_;
    bool trackMade_ = false; // insert() lists its new tets in made_ (trackMade / lastMade)
    std::vector<int> made_;
    // replace() scratch
    std::vector<std::array<int, 3>> rF_;
    std::vector<std::uint64_t> rE_;
    struct ROF { std::array<int, 3> k; int u, slot; };
    struct RIF { std::array<int, 3> k; int t, i; };
    std::vector<ROF> rO_;
    std::vector<RIF> rI_;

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
        if (!free_.empty())
        {
            t = free_.back();
            if (jr_.on && free_.size() == jr_.freeLow) jr_.freeSaved.push_back(t), --jr_.freeLow;
            free_.pop_back(), touch(t), alive_[std::size_t(t)] = 1;
        }
        else t = int(alive_.size()), alive_.push_back(1), tv_.resize(tv_.size() + 4), tn_.resize(tn_.size() + 4);
        tv_[4 * std::size_t(t)] = a, tv_[4 * std::size_t(t) + 1] = b, tv_[4 * std::size_t(t) + 2] = c, tv_[4 * std::size_t(t) + 3] = d;
        if (cs_.size() < tv_.size()) cs_.resize(tv_.size());
        dropSphere(t);
        for (int i = 0; i < 4; ++i) tn_[4 * std::size_t(t) + std::size_t(i)] = -1;
        for (int v : {a, b, c, d})
        {
            if (hint_.size() <= std::size_t(v)) hint_.resize(std::size_t(v) + 1, -1);
            if (jr_.on && std::size_t(v) < jr_.nHint) jr_.hints.push_back({v, hint_[std::size_t(v)]});
            hint_[std::size_t(v)] = t;
        }
        if (bbOn_) bbAdd(t);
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
        alive_.reserve(7 * n_ + 64), tv_.reserve(4 * (7 * n_ + 64)), tn_.reserve(4 * (7 * n_ + 64));
        hint_.assign(n_ + 4, -1);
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
    int locate(const double* p, bool scan = true, std::size_t maxSteps = 20000)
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
        const double sb = sbFor(p);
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
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), p, sb) < 0)
                {
                    next = tn_[4 * std::size_t(t) + std::size_t(i)];
                    blocked = blocked || next < 0;
                }
            }
            if (next < 0 && !blocked) return t;
            ++guard;
            // the walk is exact in a convex triangulation; after dropFar the hull is the domain's and may be
            // concave (the walk leaves it or circles): search all tets
            if (next < 0 || guard > maxSteps)
            {
                if (!scan) return -1;
                if (next < 0 && outsideHull(t, p)) return t; // as the search below ends: outside every tet
                // the first live tet holding p (in slot order, as a plain search of all tets gives). The slots are
                // grouped in blocks of 16 with a bounding box of their tets, the blocks in groups of 64 with a box
                // (bbBuild; kept up by newTet): only the blocks whose box holds p are searched, there a tet whose cached circumsphere (inSphere: the same
                // 1e-6 margin) does not hold p is skipped, the exact test decides the rest
                if (!bbOn_) bbBuild();
                const std::size_t nb = (alive_.size() + 15) / 16;
                auto out = [&](const double* B) { return p[0] < B[0] || p[1] < B[1] || p[2] < B[2] || p[0] > B[3] || p[1] > B[4] || p[2] > B[5]; };
                for (std::size_t g = 0; 64 * g < nb; ++g)
                {
                    if (out(&bb2_[6 * g])) continue;
                    const std::size_t be = std::min(nb, 64 * g + 64);
                    for (std::size_t b = 64 * g; b < be; ++b)
                    {
                        if (out(&bb_[6 * b])) continue;
                        const std::size_t e = std::min(alive_.size(), 16 * b + 16);
                        for (std::size_t k = 16 * b; k < e; ++k)
                        {
                            if (!alive_[k]) continue;
                            const double* s = &cs_[4 * k];
                            if (s[3] > 0)
                            {
                                const double dx = p[0] - s[0], dy = p[1] - s[1], dz = p[2] - s[2];
                                if (dx * dx + dy * dy + dz * dz > s[3] * (1 + 1e-6)) continue;
                            }
                            // outside the tet's own box (a flat tet between far points has a huge sphere)
                            const int* v = &tv_[4 * k];
                            const double *x0 = P(v[0]), *x1 = P(v[1]), *x2 = P(v[2]), *x3 = P(v[3]);
                            bool off = false;
                            for (int q = 0; q < 3 && !off; ++q)
                                off = p[q] < std::min(std::min(x0[q], x1[q]), std::min(x2[q], x3[q])) || p[q] > std::max(std::max(x0[q], x1[q]), std::max(x2[q], x3[q]));
                            if (off) continue;
                            if (inside(int(k))) return int(k);
                        }
                    }
                }
                return t; // outside every tet
            }
            t = next, ++st_.walkSteps;
        }
    }

    // static filter of the orient3d calls of the walks and cavities (pred::staticOrient3d; staticFilter() below): the
    // bound holds for a query point inside the box of the points (the vertices of the live tets all are, once the far
    // tets are gone); for any other query point the filter is off (infinity). The answers are those of pred::orient3d.
    double o3s_ = std::numeric_limits<double>::infinity();
    double sbLo_[3] = {0, 0, 0}, sbHi_[3] = {0, 0, 0};
    double sbFor(const double* p) const
    {
        return (p[0] >= sbLo_[0] && p[0] <= sbHi_[0] && p[1] >= sbLo_[1] && p[1] <= sbHi_[1] && p[2] >= sbLo_[2] && p[2] <= sbHi_[2]) ? o3s_ : std::numeric_limits<double>::infinity();
    }
    bool conflict(int t, const double* p) { return inSphere(t, p); }
    // p strictly inside the circumsphere of tet t (= pred::insphere > 0 of a positive tet). The circumsphere of a
    // well-conditioned positive tet is cached per slot: a point clearly inside or outside (1e-6 relative margin on
    // the squared distance, ~1e3 x the floating-point error of the centre) is decided by it, the rest by the exact
    // predicate, so every answer equals the exact one.
    std::vector<double> cs_; // cx, cy, cz, r^2 per slot; r^2 NaN: not computed yet, -1: always exact
    bool inSphere(int t, const double* p)
    {
        const int* v = &tv_[4 * std::size_t(t)];
        double* s = &cs_[4 * std::size_t(t)];
        if (s[3] != s[3]) sphere(v, s);
        if (s[3] > 0)
        {
            const double dx = p[0] - s[0], dy = p[1] - s[1], dz = p[2] - s[2], d2 = dx * dx + dy * dy + dz * dz;
            if (d2 < s[3] * (1 - 1e-6)) return true;
            if (d2 > s[3] * (1 + 1e-6)) return false;
        }
        return pred::insphere(P(v[0]), P(v[1]), P(v[2]), P(v[3]), p) > 0;
    }
    void sphere(const int* v, double* s) const
    {
        s[3] = -1;
        const double *a = P(v[0]), *b = P(v[1]), *c = P(v[2]), *d = P(v[3]);
        const double B[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]}, C[3] = {c[0] - a[0], c[1] - a[1], c[2] - a[2]},
                     D[3] = {d[0] - a[0], d[1] - a[1], d[2] - a[2]};
        const double CxD[3] = {C[1] * D[2] - C[2] * D[1], C[2] * D[0] - C[0] * D[2], C[0] * D[1] - C[1] * D[0]};
        const double DxB[3] = {D[1] * B[2] - D[2] * B[1], D[2] * B[0] - D[0] * B[2], D[0] * B[1] - D[1] * B[0]};
        const double BxC[3] = {B[1] * C[2] - B[2] * C[1], B[2] * C[0] - B[0] * C[2], B[0] * C[1] - B[1] * C[0]};
        const double det = B[0] * CxD[0] + B[1] * CxD[1] + B[2] * CxD[2];
        const double b2 = B[0] * B[0] + B[1] * B[1] + B[2] * B[2], c2 = C[0] * C[0] + C[1] * C[1] + C[2] * C[2], d2 = D[0] * D[0] + D[1] * D[1] + D[2] * D[2];
        const double L2 = std::max({b2, c2, d2});
        if (!(std::abs(det) >= 1e-4 * L2 * std::sqrt(L2))) return; // badly conditioned centre
        if (!(pred::orient3d(a, b, c, d) > 0)) return;              // the insphere sign means 'inside' only for positive tets
        const double k = 0.5 / det;
        double o[3];
        for (int i = 0; i < 3; ++i) o[i] = k * (b2 * CxD[i] + c2 * DxB[i] + d2 * BxC[i]);
        s[0] = a[0] + o[0], s[1] = a[1] + o[1], s[2] = a[2] + o[2];
        s[3] = o[0] * o[0] + o[1] * o[1] + o[2] * o[2];
        if (!(s[3] > 0) || !std::isfinite(s[3])) s[3] = -1;
    }
    void dropSphere(int t) { cs_[4 * std::size_t(t) + 3] = std::numeric_limits<double>::quiet_NaN(); }
    // bounding boxes of the slot blocks (16 slots each) for the search of all tets in locate(): built at the first
    // search, then every new tet widens its block's box (never narrowed: a box may be larger than its live tets).
    // Dropped (bbOn_ = false; built again when needed) where points move or tets are made by several threads.
    // p beyond a plane that has every point on its other side is outside every tet (the tets lie in the convex hull of
    // the points; after dropFar only). The recovery places many points just outside a hull face, each one a walk that
    // ends at the hull: the plane of that hull face of tet t is checked against all points once and kept (the next
    // points beside the same edge meet it again). New points go into tets and moved points stay in their stars, so a
    // kept plane stays valid. false: not shown (the search of the tets decides).
    std::vector<std::array<double, 4>> hullPlane_; // unit normal, offset: n . x <= d for every point
    std::vector<int> hullVert_;
    std::size_t hullNext_ = 0;
    double hullTol_ = 0;
    bool farDropped_ = false;
    bool outsideHull(int t, const double* p)
    {
        if (!farDropped_) return false;
        for (std::size_t k = hullPlane_.size(); k-- > 0;)
        {
            const auto& h = hullPlane_[k];
            if (h[0] * p[0] + h[1] * p[1] + h[2] * p[2] > h[3] + hullTol_) return true;
        }
        const int* v = &tv_[4 * std::size_t(t)];
        for (int i = 0; i < 4; ++i)
        {
            if (tn_[4 * std::size_t(t) + std::size_t(i)] >= 0) continue;
            const double *a = P(v[F[i][0]]), *b = P(v[F[i][1]]), *c = P(v[F[i][2]]);
            if (!(pred::orient3d(a, b, c, p) < 0)) continue;
            const double u[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]}, w[3] = {c[0] - a[0], c[1] - a[1], c[2] - a[2]};
            double n[3] = {u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]};
            const double l = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
            if (!(l > 0) || !std::isfinite(l)) continue;
            for (double& x : n) x /= l;
            if ((p[0] - a[0]) * n[0] + (p[1] - a[1]) * n[1] + (p[2] - a[2]) * n[2] < 0)
                for (double& x : n) x = -x;
            // offset and tolerance: the largest n . x over the points; rounding of a dot product is far below 1e-10 x
            // the largest coordinate
            // (the largest is at a corner of the convex hull, and those are among the vertices of the faces without a
            // neighbour when the far tets were dropped: hullVert_)
            if (hullVert_.empty())
            {
                std::vector<char> on(p_.size() / 3, 0);
                double m = 0;
                for (std::size_t T = 0; T < alive_.size(); ++T)
                    if (alive_[T])
                        for (int f = 0; f < 4; ++f)
                            if (tn_[4 * T + std::size_t(f)] < 0)
                                for (int q = 0; q < 3; ++q) on[std::size_t(tv_[4 * T + std::size_t(F[f][q])])] = 1;
                for (std::size_t k = 0; k < on.size(); ++k)
                    if (on[k])
                    {
                        hullVert_.push_back(int(k));
                        const double* x = &p_[3 * k];
                        m = std::max(m, std::max(std::abs(x[0]), std::max(std::abs(x[1]), std::abs(x[2]))));
                    }
                hullTol_ = 1e-10 * m;
            }
            const double dp = n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - hullTol_;
            double d = -1e300;
            for (int k : hullVert_)
            {
                const double* x = &p_[3 * std::size_t(k)];
                d = std::max(d, n[0] * x[0] + n[1] * x[1] + n[2] * x[2]);
                if (!(d < dp)) break; // a point as far out as p: this plane does not show it
            }
            if (!(d < dp)) continue;
            const std::array<double, 4> h{n[0], n[1], n[2], d};
            if (hullPlane_.size() < 64) hullPlane_.push_back(h);
            else hullPlane_[hullNext_++ % 64] = h;
            return true;
        }
        return false;
    }
    std::vector<double> bb_, bb2_; // xmin, ymin, zmin, xmax, ymax, zmax per block of 16 slots / per group of 64 blocks
    bool bbOn_ = false;
    static void bbGrow(std::vector<double>& v, std::size_t n) // n empty boxes at least
    {
        const std::size_t n0 = v.size() / 6;
        if (n0 >= n) return;
        v.resize(6 * n);
        for (std::size_t k = n0; k < n; ++k)
            for (int q = 0; q < 3; ++q) v[6 * k + std::size_t(q)] = 1e300, v[6 * k + 3 + std::size_t(q)] = -1e300;
    }
    void bbAdd(int t)
    {
        const std::size_t b = std::size_t(t) / 16;
        bbGrow(bb_, b + 1), bbGrow(bb2_, b / 64 + 1);
        double *B = &bb_[6 * b], *G = &bb2_[6 * (b / 64)];
        for (int i = 0; i < 4; ++i)
        {
            const double* x = P(tv_[4 * std::size_t(t) + std::size_t(i)]);
            for (int q = 0; q < 3; ++q) B[q] = std::min(B[q], x[q]), B[3 + q] = std::max(B[3 + q], x[q]);
        }
        for (int q = 0; q < 3; ++q) G[q] = std::min(G[q], B[q]), G[3 + q] = std::max(G[3 + q], B[3 + q]);
    }
    void bbBuild()
    {
        bb_.clear(), bb2_.clear();
        bbGrow(bb_, (alive_.size() + 15) / 16), bbGrow(bb2_, (alive_.size() + 1023) / 1024);
        for (std::size_t t = 0; t < alive_.size(); ++t)
            if (alive_[t]) bbAdd(int(t));
        bbOn_ = true;
    }

    // Bowyer-Watson insertion; with protected entities (boundary recovery) the cavity does not cross a protected face
    // and must keep every protected edge, else nothing changes and false is returned
    bool insert(int pv)
    {
        if (trackMade_) made_.clear();
        const double* p = P(pv);
        const int t0 = locate(p);
        if (t0 < 0) return false;
        const double sb = sbFor(p);
        for (int i = 0; i < 4; ++i) // outside the (dropFar-trimmed) triangulation: not inserted
            if (pred::orient3d(P(tv_[4 * std::size_t(t0) + std::size_t(F[i][0])]), P(tv_[4 * std::size_t(t0) + std::size_t(F[i][1])]),
                               P(tv_[4 * std::size_t(t0) + std::size_t(F[i][2])]), p, sb) < 0)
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
            if (!mayFace(v[F[i][0]], v[F[i][1]], v[F[i][2]])) return false;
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
        std::vector<BF>& bnd = bndBuf_;
        if (splitOnly_)
        {
            // the containing tet only (1-4 split; p strictly inside): no edge or face disappears
            bnd.clear();
            for (int i = 0; i < 4; ++i)
            {
                const int* v = &tv_[4 * std::size_t(t0)];
                const int a = v[F[i][0]], b = v[F[i][1]], c = v[F[i][2]];
                if (!(pred::orient3d(P(a), P(b), P(c), p) > 0)) return false;
                bnd.push_back({a, b, c, tn_[4 * std::size_t(t0) + std::size_t(i)]});
            }
        }
        else
        {
            for (std::size_t k = 0; k < cav.size(); ++k)
                for (int i = 0; i < 4; ++i)
                {
                    const int u = tn_[4 * std::size_t(cav[k]) + std::size_t(i)];
                    if (u >= 0 && !inCav(u) && !protectedFace(cav[k], i) && conflict(u, p)) addCav(u), cav.push_back(u);
                }
            // star-shaped from p: every boundary face strictly faces p, else take the tet behind it into the cavity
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
                        if (pred::orient3d(P(a), P(b), P(c), p, sb) > 0) bnd.push_back({a, b, c, u});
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
                std::vector<std::uint64_t>& onB = edgeBuf_;
                onB.clear();
                for (const BF& f : bnd) onB.push_back(ekey(f.a, f.b)), onB.push_back(ekey(f.b, f.c)), onB.push_back(ekey(f.c, f.a));
                bool sorted = false;
                for (int t : cav)
                {
                    const int* v = &tv_[4 * std::size_t(t)];
                    for (int i = 0; i < 4; ++i)
                        for (int j = i + 1; j < 4; ++j)
                        {
                            if (!mayEdge(v[i], v[j])) continue;
                            const std::uint64_t e = ekey(v[i], v[j]);
                            if (!cEdge_.count(e)) continue;
                            if (!sorted) std::sort(onB.begin(), onB.end()), sorted = true;
                            if (!std::binary_search(onB.begin(), onB.end(), e)) return false;
                        }
                }
            }
        }
        st_.cavityTets += cav.size();
        if (jr_.on)
            for (int t : cav) touch(t);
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
                        if (opp != f.a && opp != f.b && opp != f.c) touch(f.outside), tn_[4 * std::size_t(f.outside) + std::size_t(j)] = t;
                    }
                }
            // faces 0, 1, 2 contain p: face i is opposite vertex i of (a, b, c), i.e. made of the other two + p
            const int vv[3] = {f.a, f.b, f.c};
            for (int i = 0; i < 3; ++i) pairs.push_back({key(vv[(i + 1) % 3], vv[(i + 2) % 3]), 4 * t + i});
            last_ = t;
            if (trackMade_) made_.push_back(t);
        }
        // pair by an open-addressing table (each edge key comes twice)
        {
            std::size_t cap = 64;
            while (cap < 2 * pairs.size()) cap *= 2;
            if (ptab_.size() < cap) ptab_.resize(cap);
            const std::uint64_t mask = cap - 1;
            for (std::size_t k = 0; k < cap; ++k) ptab_[k].second = -1;
            for (auto& [key2, slot] : pairs)
            {
                std::uint64_t hsh = (key2 * 0x9E3779B97F4A7C15ull) >> 20;
                while (true)
                {
                    auto& e = ptab_[hsh & mask];
                    if (e.second < 0)
                    {
                        e = {key2, slot};
                        break;
                    }
                    if (e.first == key2)
                    {
                        tn_[std::size_t(slot)] = e.second / 4, tn_[std::size_t(e.second)] = slot / 4;
                        e.first = ~0ull; // keep the probe chain; the key is consumed
                        break;
                    }
                    ++hsh;
                }
            }
        }
        for (int t : cav) free_.push_back(t);
        ++st_.inserted;
        return true;
    }
  public:
    // ---- parallel insertion (mm_parallel.hpp threads): the points are split into K fixed spatial blocks (k-d median
    // splits of the points), every live tet belongs to the block of its centroid. A block inserts its points with its
    // own scratch, its own tet slots and only into its own tets: a walk or cavity that reaches a tet of another block,
    // or whose new tets would link to one, is deferred (nothing changes). Deferred points get a second round on new
    // blocks (k-d of the deferred points), the rest are inserted one by one. A block reads and writes only its own tets
    // (the frozen layer between blocks is never changed in a round), so the result does not depend on the thread
    // count or the schedule.
    // pts: point indices already in the point array (addPoint); inserted[i] = 1 when pts[i] became a vertex.
    struct BatchStats
    {
        std::size_t points = 0, inserted = 0, deferred1 = 0, deferred2 = 0, failed = 0;
        double seconds = 0;
    };
    // Turns the static filter of the walk / cavity orient3d calls on (after dropFar only: the far vertices are a
    // thousand boxes away, a bound that holds for them filters nothing). The box is the one of the points now; points
    // added later lie inside tets, moved points stay in their stars, so the box keeps holding every vertex.
    // MIMESH_STATIK_SUZGEC=0 leaves it off (the mesh is the same either way).
    void staticFilter()
    {
        o3s_ = std::numeric_limits<double>::infinity();
        if (!farDropped_) return;
        if (const char* e = std::getenv("MIMESH_STATIK_SUZGEC"))
            if (std::atoi(e) == 0) return;
        double M = 0;
        for (int k = 0; k < 3; ++k) sbLo_[k] = 1e300, sbHi_[k] = -1e300;
        for (std::size_t v = 0; 3 * v + 2 < p_.size(); ++v)
        {
            if (v >= n_ && v < n_ + 4) continue; // the far vertices (in no tet any more)
            for (int k = 0; k < 3; ++k) sbLo_[k] = std::min(sbLo_[k], p_[3 * v + std::size_t(k)]), sbHi_[k] = std::max(sbHi_[k], p_[3 * v + std::size_t(k)]);
        }
        for (int k = 0; k < 3; ++k) M = std::max(M, sbHi_[k] - sbLo_[k]);
        if (M > 0 && std::isfinite(M)) o3s_ = pred::staticOrient3d(M);
    }
    int addPoint(double x, double y, double z)
    {
        p_.push_back(x), p_.push_back(y), p_.push_back(z);
        return int(p_.size() / 3 - 1);
    }
    BatchStats insertBatch(const std::vector<int>& pts, std::vector<char>& inserted, int K, int threads)
    {
        const auto t0 = std::chrono::steady_clock::now();
        BatchStats bs;
        bbOn_ = false; // the blocks make tets on their own threads (newTetOwned)
        bs.points = pts.size();
        inserted.assign(pts.size(), 0);
        // BRIO-like: a random order (fixed seed); the first points one by one (the empty volume has tets across
        // the whole domain, every cavity would cross the blocks), then rounds of doubling size in parallel; the
        // deferred points of a round go into the next one
        std::vector<std::size_t> perm(pts.size());
        for (std::size_t i = 0; i < pts.size(); ++i) perm[i] = i;
        std::mt19937_64 rr(0x5EED);
        for (std::size_t i = perm.size(); i > 1; --i) std::swap(perm[i - 1], perm[std::size_t(rr() % i)]);
        const std::size_t first = std::min(pts.size(), std::size_t(K > 1 ? 24 * K : pts.size()));
        rebuildHints();
        for (std::size_t k = 0; k < first; ++k)
            if (insert(pts[perm[k]])) inserted[perm[k]] = 1;
        std::vector<std::size_t> todo;
        std::size_t at = first, chunk = first;
        while (at < perm.size())
        {
            chunk *= 2;
            const std::size_t e = std::min(perm.size(), at + chunk);
            for (std::size_t k = at; k < e; ++k) todo.push_back(perm[k]);
            at = e;
            if (todo.size() < std::size_t(16 * K)) continue;
            const std::size_t nIn = todo.size();
            const Stats s0 = st_;
            todo = blockRound(pts, todo, inserted, K, threads, int(bs.deferred2 % 2));
            if (std::getenv("MIMESH_TET_ZAMAN"))
                std::fprintf(stderr, "    [blok tur %zu] %zu nokta -> ertelenen %zu (yuruyus %zu, bosluk %zu)\n", bs.deferred2, nIn, todo.size(), st_.deferWalk - s0.deferWalk, st_.deferCavity - s0.deferCavity);
            bs.deferred1 += todo.size(), ++bs.deferred2;
        }
        if (todo.size() >= std::size_t(16 * K)) todo = blockRound(pts, todo, inserted, K, threads, int(bs.deferred2 % 2)), bs.deferred1 += todo.size(), ++bs.deferred2;
        // the rest one by one (serial path)
        rebuildHints();
        for (std::size_t i : todo)
            if (insert(pts[i])) inserted[i] = 1;
        for (char c : inserted) bs.inserted += std::size_t(c != 0);
        bs.failed = bs.points - bs.inserted;
        bs.seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        return bs;
    }

  private:
    std::vector<int> owner_; // block of each tet slot during a parallel round
    struct Ctx
    {
        std::vector<unsigned> mark;
        unsigned stamp = 0;
        std::vector<int> cav;
        std::vector<BF> bnd;
        std::vector<std::pair<std::uint64_t, int>> pairs, ptab;
        std::vector<std::uint64_t> edges;
        std::vector<int> freeL; // own free slots
        std::size_t nextSlot = 0, endSlot = 0;
        int last = -1, block = -1;
        std::uint64_t rng = 0x9E3779B97F4A7C15ull;
        Stats st;
    };
    void rebuildHints()
    {
        hint_.assign(p_.size() / 3, -1);
        for (std::size_t t = 0; t < alive_.size(); ++t)
            if (alive_[t])
                for (int i = 0; i < 4; ++i) hint_[std::size_t(tv_[4 * t + std::size_t(i)])] = int(t);
        if (last_ < 0 || std::size_t(last_) >= alive_.size() || !alive_[std::size_t(last_)])
            for (std::size_t t = 0; t < alive_.size(); ++t)
                if (alive_[t])
                {
                    last_ = int(t);
                    break;
                }
    }
    // one round: returns the deferred entries of todo (in their order)
    std::vector<std::size_t> blockRound(const std::vector<int>& pts, const std::vector<std::size_t>& todo, std::vector<char>& inserted, int K, int threads, int shift)
    {
        std::vector<std::array<double, 3>> xs(todo.size());
        for (std::size_t i = 0; i < todo.size(); ++i)
        {
            const double* p = P(pts[todo[i]]);
            xs[i] = {p[0], p[1], p[2]};
        }
        // a grid of blocks: n slabs per axis at the quantiles of the points (shift: cuts half a slab further, n + 1
        // slabs; the points deferred near the previous cuts lie inside the new blocks)
        // slabs per axis: K split over the axes in proportion to the extent of the points (a thin domain is not cut
        // across its thickness)
        int cnt[3] = {1, 1, 1};
        {
            double ext[3];
            for (int k = 0; k < 3; ++k)
            {
                double lo = 1e300, hi = -1e300;
                for (auto& x : xs) lo = std::min(lo, x[std::size_t(k)]), hi = std::max(hi, x[std::size_t(k)]);
                ext[k] = hi - lo;
            }
            while (2 * cnt[0] * cnt[1] * cnt[2] <= K)
            {
                int best = 0;
                for (int k = 1; k < 3; ++k)
                    if (ext[k] / cnt[k] > ext[best] / cnt[best]) best = k;
                cnt[best] *= 2;
            }
        }
        std::array<std::vector<double>, 3> cuts;
        for (int k = 0; k < 3; ++k)
        {
            if (cnt[k] < 2) continue;
            std::vector<double> c(xs.size());
            for (std::size_t i = 0; i < xs.size(); ++i) c[i] = xs[i][std::size_t(k)];
            for (int j = 0; j < cnt[k] + shift; ++j)
            {
                const double q = (double(j) + (shift ? 0.5 : 1.0)) / double(cnt[k]);
                if (q >= 1) break;
                const std::size_t m = std::min(c.size() - 1, std::size_t(q * double(c.size())));
                std::nth_element(c.begin(), c.begin() + long(m), c.end());
                cuts[std::size_t(k)].push_back(c[m]);
            }
            std::sort(cuts[std::size_t(k)].begin(), cuts[std::size_t(k)].end());
        }
        const int nx = int(cuts[0].size()) + 1, ny = int(cuts[1].size()) + 1, nz = int(cuts[2].size()) + 1, nl = nx * ny * nz;
        auto blockOf = [&](const double* p) {
            int id[3];
            for (int k = 0; k < 3; ++k) id[k] = int(std::upper_bound(cuts[std::size_t(k)].begin(), cuts[std::size_t(k)].end(), p[k]) - cuts[std::size_t(k)].begin());
            return (id[2] * ny + id[1]) * nx + id[0];
        };
        std::vector<std::vector<std::size_t>> mine(static_cast<std::size_t>(nl));
        for (std::size_t i : todo) mine[std::size_t(blockOf(P(pts[i])))].push_back(i);
        // each block in Morton order of its points (short walks from the last new tet)
        {
            double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
            for (auto& x : xs)
                for (int k = 0; k < 3; ++k) lo[k] = std::min(lo[k], x[std::size_t(k)]), hi[k] = std::max(hi[k], x[std::size_t(k)]);
            auto morton = [&](const double* p) {
                std::uint64_t code = 0;
                std::uint32_t q[3];
                for (int k = 0; k < 3; ++k)
                {
                    const double s = hi[k] > lo[k] ? (p[k] - lo[k]) / (hi[k] - lo[k]) : 0.0;
                    q[k] = std::uint32_t(std::min(1.0, std::max(0.0, s)) * 2097151.0);
                }
                for (int bit = 20; bit >= 0; --bit)
                    for (int k = 0; k < 3; ++k) code = code << 1 | ((q[k] >> bit) & 1u);
                return code;
            };
            for (auto& m : mine)
            {
                std::vector<std::pair<std::uint64_t, std::size_t>> kk;
                for (std::size_t i : m) kk.push_back({morton(P(pts[i])), i});
                std::sort(kk.begin(), kk.end());
                for (std::size_t j = 0; j < m.size(); ++j) m[j] = kk[j].second;
            }
        }
        // owners of the live tets (centroid), the start tet of each block, slot ranges for the new tets
        const std::size_t S0 = alive_.size();
        owner_.assign(S0, -1);
        std::vector<int> start(static_cast<std::size_t>(nl), -1);
        for (std::size_t t = 0; t < S0; ++t)
        {
            if (!alive_[t]) continue;
            const int* v = &tv_[4 * t];
            double c[3] = {0, 0, 0};
            for (int i = 0; i < 4; ++i)
                for (int k = 0; k < 3; ++k) c[k] += P(v[i])[k] / 4;
            const int b = blockOf(c);
            owner_[t] = b;
            if (start[std::size_t(b)] < 0) start[std::size_t(b)] = int(t);
        }
        std::vector<Ctx> ctx(static_cast<std::size_t>(nl));
        std::size_t end = S0;
        for (int b = 0; b < nl; ++b)
        {
            Ctx& c = ctx[std::size_t(b)];
            c.block = b, c.last = start[std::size_t(b)];
            c.nextSlot = end, end += 8 * mine[std::size_t(b)].size() + 64, c.endSlot = end;
        }
        alive_.resize(end, 0), tv_.resize(4 * end, 0), tn_.resize(4 * end, -1), owner_.resize(end, -1);
        cs_.resize(4 * end, std::numeric_limits<double>::quiet_NaN());
        for (int b = 0; b < nl; ++b)
            for (std::size_t t = ctx[std::size_t(b)].nextSlot; t < ctx[std::size_t(b)].endSlot; ++t) owner_[t] = b;
        // a block's first walk starts at its tet nearest to (containing) its first point
        for (int b = 0; b < nl; ++b)
            if (!mine[std::size_t(b)].empty() && ctx[std::size_t(b)].last >= 0)
            {
                const int t = locateWalk(P(pts[mine[std::size_t(b)][0]]), ctx[std::size_t(b)].last);
                if (t >= 0 && owner_[std::size_t(t)] == b) ctx[std::size_t(b)].last = t;
            }
        std::vector<std::vector<std::size_t>> deferred(static_cast<std::size_t>(nl));
        const int T = std::max(1, std::min(threads, nl));
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 1) num_threads(T) if (T > 1)
#endif
        for (int b = 0; b < nl; ++b)
        {
            Ctx& c = ctx[std::size_t(b)];
            c.mark.assign(alive_.size(), 0u);
            for (std::size_t i : mine[std::size_t(b)])
            {
                const int r = c.last < 0 ? -1 : insertOwned(c, pts[i]);
                if (r == 1) inserted[i] = 1;
                else if (r < 0) deferred[std::size_t(b)].push_back(i);
            }
        }
        // merge: own free lists and the unused slot ranges back to the common free list (block order)
        for (int b = 0; b < nl; ++b)
        {
            Ctx& c = ctx[std::size_t(b)];
            for (int t : c.freeL) free_.push_back(t);
            for (std::size_t t = c.nextSlot; t < c.endSlot; ++t) free_.push_back(int(t));
            st_.inserted += c.st.inserted, st_.duplicates += c.st.duplicates, st_.walkSteps += c.st.walkSteps;
            st_.cavityTets += c.st.cavityTets, st_.cavityGrown += c.st.cavityGrown;
            st_.deferWalk += c.st.deferWalk, st_.deferCavity += c.st.deferCavity, st_.deferSlots += c.st.deferSlots;
        }
        if (mark_.size() < alive_.size()) mark_.resize(alive_.size(), 0);
        owner_.clear();
        rebuildHints();
        std::vector<std::size_t> left;
        for (auto& d : deferred) left.insert(left.end(), d.begin(), d.end());
        std::sort(left.begin(), left.end());
        return left;
    }
    int newTetOwned(Ctx& c, int a, int b, int cc, int d)
    {
        int t;
        if (!c.freeL.empty()) t = c.freeL.back(), c.freeL.pop_back();
        else t = int(c.nextSlot++);
        alive_[std::size_t(t)] = 1;
        tv_[4 * std::size_t(t)] = a, tv_[4 * std::size_t(t) + 1] = b, tv_[4 * std::size_t(t) + 2] = cc, tv_[4 * std::size_t(t) + 3] = d;
        dropSphere(t);
        for (int i = 0; i < 4; ++i) tn_[4 * std::size_t(t) + std::size_t(i)] = -1;
        return t;
    }
    // Bowyer-Watson inside block c.block: 1 inserted, 0 not insertable (as insert()), -1 deferred (another block)
    int insertOwned(Ctx& c, int pv)
    {
        const double* p = P(pv);
        const int B = c.block;
        auto own = [&](int u) { return owner_[std::size_t(u)] == B; };
        // walk inside the block
        int t0 = c.last;
        if (t0 < 0 || !alive_[std::size_t(t0)] || !own(t0)) return -1;
        const double sb = sbFor(p);
        for (std::size_t guard = 0;; ++guard)
        {
            c.rng ^= c.rng << 13, c.rng ^= c.rng >> 7, c.rng ^= c.rng << 17;
            const int r = int(c.rng >> 32 & 3);
            int next = -1;
            bool blocked = false;
            for (int k = 0; k < 4 && next < 0; ++k)
            {
                const int i = (r + k) & 3;
                const int* v = &tv_[4 * std::size_t(t0)];
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), p, sb) < 0)
                {
                    next = tn_[4 * std::size_t(t0) + std::size_t(i)];
                    blocked = blocked || next < 0;
                }
            }
            if (next < 0 && !blocked) break;
            if (next < 0 || guard > 20000 || !own(next)) return ++c.st.deferWalk, -1; // outside / concave hull / another block: later
            t0 = next, ++c.st.walkSteps;
        }
        for (int i = 0; i < 4; ++i)
        {
            const double* q = P(tv_[4 * std::size_t(t0) + std::size_t(i)]);
            if (q[0] == p[0] && q[1] == p[1] && q[2] == p[2])
            {
                ++c.st.duplicates;
                return 0;
            }
        }
        const bool constrained = !cFace_.empty() || !cEdge_.empty();
        auto protectedFace = [&](int t, int i) {
            if (!constrained) return false;
            const int* v = &tv_[4 * std::size_t(t)];
            if (!mayFace(v[F[i][0]], v[F[i][1]], v[F[i][2]])) return false;
            return cFace_.count(tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]])) > 0;
        };
        if (++c.stamp == 0) std::fill(c.mark.begin(), c.mark.end(), 0u), c.stamp = 1;
        const unsigned stamp = c.stamp;
        auto inCav = [&](int u) { return c.mark[std::size_t(u)] == stamp; };
        auto addCav = [&](int u) { c.mark[std::size_t(u)] = stamp; };
        std::vector<int>& cav = c.cav;
        cav.assign(1, t0), addCav(t0);
        for (std::size_t k = 0; k < cav.size(); ++k)
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * std::size_t(cav[k]) + std::size_t(i)];
                if (u < 0 || inCav(u)) continue;
                if (!own(u)) return ++c.st.deferCavity, -1; // the cavity or its new tets would touch another block
                if (!protectedFace(cav[k], i) && inSphere(u, p)) addCav(u), cav.push_back(u);
            }
        std::vector<BF>& bnd = c.bnd;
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
                    if (u >= 0 && !own(u)) return ++c.st.deferCavity, -1;
                    const int* v = &tv_[4 * std::size_t(t)];
                    const int a = v[F[i][0]], b = v[F[i][1]], cc = v[F[i][2]];
                    if (pred::orient3d(P(a), P(b), P(cc), p, sb) > 0) bnd.push_back({a, b, cc, u});
                    else if (u >= 0 && !protectedFace(t, i)) grow = u;
                    else return 0;
                }
                if (grow >= 0) break;
            }
            if (grow < 0) break;
            addCav(grow), cav.push_back(grow), ++c.st.cavityGrown;
        }
        if (constrained && !cEdge_.empty())
        {
            std::vector<std::uint64_t>& onB = c.edges;
            onB.clear();
            for (const BF& f : bnd) onB.push_back(ekey(f.a, f.b)), onB.push_back(ekey(f.b, f.c)), onB.push_back(ekey(f.c, f.a));
            bool sorted = false;
            for (int t : cav)
            {
                const int* v = &tv_[4 * std::size_t(t)];
                for (int i = 0; i < 4; ++i)
                    for (int j = i + 1; j < 4; ++j)
                    {
                        if (!mayEdge(v[i], v[j])) continue;
                        const std::uint64_t e = ekey(v[i], v[j]);
                        if (!cEdge_.count(e)) continue;
                        if (!sorted) std::sort(onB.begin(), onB.end()), sorted = true;
                        if (!std::binary_search(onB.begin(), onB.end(), e)) return 0;
                    }
            }
        }
        if (bnd.size() > c.freeL.size() + (c.endSlot - c.nextSlot)) return ++c.st.deferSlots, -1; // out of own slots
        c.st.cavityTets += cav.size();
        for (int t : cav) alive_[std::size_t(t)] = 0;
        std::vector<std::pair<std::uint64_t, int>>& pairs = c.pairs;
        pairs.clear();
        auto key = [](int x, int y) { return x < y ? (std::uint64_t(std::uint32_t(x)) << 32) | std::uint32_t(y) : (std::uint64_t(std::uint32_t(y)) << 32) | std::uint32_t(x); };
        for (const BF& f : bnd)
        {
            const int t = newTetOwned(c, f.a, f.b, f.c, pv);
            tn_[4 * std::size_t(t) + 3] = f.outside;
            if (f.outside >= 0)
                for (int j = 0; j < 4; ++j)
                {
                    const int w = tn_[4 * std::size_t(f.outside) + std::size_t(j)];
                    if (w >= 0 && !alive_[std::size_t(w)] && inCav(w))
                    {
                        const int* ov = &tv_[4 * std::size_t(f.outside)];
                        const int opp = ov[j];
                        if (opp != f.a && opp != f.b && opp != f.c) tn_[4 * std::size_t(f.outside) + std::size_t(j)] = t;
                    }
                }
            const int vv[3] = {f.a, f.b, f.c};
            for (int i = 0; i < 3; ++i) pairs.push_back({key(vv[(i + 1) % 3], vv[(i + 2) % 3]), 4 * t + i});
            c.last = t;
        }
        {
            std::size_t cap = 64;
            while (cap < 2 * pairs.size()) cap *= 2;
            if (c.ptab.size() < cap) c.ptab.resize(cap);
            const std::uint64_t mask = cap - 1;
            for (std::size_t k = 0; k < cap; ++k) c.ptab[k].second = -1;
            for (auto& [key2, slot] : pairs)
            {
                std::uint64_t hsh = (key2 * 0x9E3779B97F4A7C15ull) >> 20;
                while (true)
                {
                    auto& e = c.ptab[hsh & mask];
                    if (e.second < 0)
                    {
                        e = {key2, slot};
                        break;
                    }
                    if (e.first == key2)
                    {
                        tn_[std::size_t(slot)] = e.second / 4, tn_[std::size_t(e.second)] = slot / 4;
                        e.first = ~0ull;
                        break;
                    }
                    ++hsh;
                }
            }
        }
        for (int t : cav) c.freeL.push_back(t);
        ++c.st.inserted;
        return 1;
    }

  public:
    // ================= parallel insertion by deterministic reservations =================
    // (Blelloch, Fineman, Gibbons, Shun, "Internally deterministic parallel algorithms can be fast", PPoPP 2012: the
    // idea only, written here from the paper's description.) A round takes a list of points in priority order (the
    // index in the list). On the mesh as it is at the start of the round (nothing changes meanwhile) every point is
    // located by a walk and its cavity is found exactly as insert() finds it (protected faces and edges included),
    // on all threads. Every point then reserves the tets of its cavity and the tets behind the cavity's faces with
    // its index (the smallest index wins a tet). A point is DECIDED in this round when no point before it in the list
    // touches its cavity: none has a tet of the cavity in its own cavity or behind it, and none has a tet behind this
    // cavity in its own cavity. The decided points are independent of each other (their cavities are disjoint and no
    // new tet of one is seen by another: a new tet lies in the union of the spheres of the cavity tet and the outer
    // tet of its face), so they are put in at once, on all threads, each into its own tets; the new tets get their slots
    // from a count made in list order (a point's own cavity slots first, then the free list, then new slots). The
    // other points come back as resLater and are given again in a later round. Nothing depends on which thread does
    // what or when: the mesh, the slot numbers, the point numbers and the vertex hints are those of the list order.
    // Only pure insertion (no checkpoint open, no split-only points).
    struct ResItem
    {
        double x[3] = {0, 0, 0};
        int start = -1;      // in: the tet the walk starts at
        int state = 2;       // out: resInserted ... resLater
        int pv = -1;         // out: the new vertex (resInserted)
        int tet = -1;        // out: the tet holding x at the start of the round (-1: the walk did not get there)
        int tid_ = 0, nc_ = 0, nb_ = 0; // (round scratch: thread of the cavity lists, their sizes and places)
        std::size_t oc_ = 0, ob_ = 0, os_ = 0;
        char ok_ = 0, win_ = 0;
    };
    // resInserted: a vertex now. resRefused: not insertable (as insert() returning false). resNoWalk: the walk left
    // the mesh or took more than maxSteps. resFiltered: the caller's test on the located tet said no. resVetoed: the
    // caller's test in list order said no. resLater: not decided in this round (a point before it is in the way)
    enum { resInserted = 1, resRefused = 0, resNoWalk = -1, resFiltered = -2, resVetoed = -3, resLater = 2 };
    struct ResStats
    {
        std::size_t rounds = 0, probes = 0, later = 0, inserted = 0, refused = 0, noWalk = 0, filtered = 0, vetoed = 0;
        std::size_t cavTets = 0, newTets = 0; // of the inserted points
        double tProbe = 0, tReserve = 0, tCount = 0, tCommit = 0, tHint = 0;
    };
    const ResStats& resStats() const { return rs_; }
    // before the first round of a batch: the spheres of all live tets (the rounds read them from several threads) and
    // the scratch of the threads
    void resBegin(int threads)
    {
        if (jr_.on) throw std::logic_error("Delaunay3::resBegin: checkpoint open");
        const int T = std::max(1, threads);
        (void)T;
        bbOn_ = false; // new tets are made on several threads (the boxes are built again when a search needs them)
        if (rctx_.size() < std::size_t(T)) rctx_.resize(std::size_t(T));
        if (cs_.size() < tv_.size()) cs_.resize(tv_.size(), std::numeric_limits<double>::quiet_NaN());
#pragma omp parallel for schedule(static) num_threads(T)
        for (long t = 0; t < long(alive_.size()); ++t)
            if (alive_[std::size_t(t)] && cs_[4 * std::size_t(t) + 3] != cs_[4 * std::size_t(t) + 3]) sphere(&tv_[4 * std::size_t(t)], &cs_[4 * std::size_t(t)]);
        rs_ = ResStats();
    }
    // A batch of rounds: drv() runs on the calling thread and calls resRound; the other threads of the team take
    // pieces of each round's loops as they come. One team for the whole batch, and no loop waits for a thread that
    // has not started on it: a round is a few hundred points, far less work than the time a thread of a busy machine
    // may wait for its turn (a parallel loop per round, which ends only when every thread of the team has come by,
    // took several times longer than one thread alone when the machine had other work).
    template <class Drv>
    void resBatch(int threads, Drv drv)
    {
        resBegin(threads);
        const int T = std::max(1, threads);
        (void)T;
        if (!ra_.v.pool) ra_.v.pool.reset(new ResPool);
        ResPool& rp = *ra_.v.pool;
        rp.quit.store(0), rp.epoch.store(0), rp.active.store(0), rp.on = false;
        rp.cpuM.store(0), rp.cpuH.store(0), rp.waitS = 0, rp.cuts = 0;
#ifdef _OPENMP
        if (T > 1)
        {
            std::exception_ptr err;
#pragma omp parallel num_threads(T)
            {
                const int tid = omp_get_thread_num();
                if (tid == 0)
                {
                    rp.team = omp_get_num_threads(), rp.good = 0, rp.allow.store(rp.team - 1);
                    rp.on = rp.team > 1;
                    try
                    {
                        drv();
                    }
                    catch (...)
                    {
                        err = std::current_exception();
                    }
                    rp.on = false;
                    rp.quit.store(1);
                    {
                        std::lock_guard<std::mutex> lk(rp.m);
                    }
                    rp.cv.notify_all();
                }
                else resHelp(tid);
            }
            if (err) std::rethrow_exception(err);
            return;
        }
#endif
        drv();
    }
    // One round. pre(k, tet): called on several threads for item k once its tet is known; false: resFiltered.
    // post(k): called for the decided insertable items in list order, on one thread, before anything changes; false:
    // resVetoed. carry: an int per slot (the caller's region of every tet): the new tets of a point get the value of
    // its cavity (one value: a cavity never crosses a protected face). inherit: the same kind of array, with
    // inheritFresh as carry; without it a new tet that takes a slot of the cavity keeps the value of the slot and one
    // on a new slot gets -1 (the region array as one-by-one insertion left it; mm_tetmesh.hpp, refinement). spatial: the items are worked in the Morton order
    // of their points (nearby memory), their priority stays the list order. Returns the number of inserted points.
    template <class Pre, class Post>
    std::size_t resRound(std::vector<ResItem>& items, int threads, std::size_t maxSteps, std::vector<int>* inherit, bool inheritFresh, std::vector<int>* carry, bool spatial, Pre pre, Post post)
    {
        if (jr_.on || splitOnly_) throw std::logic_error("Delaunay3::resRound: checkpoint open");
        const auto tA = std::chrono::steady_clock::now();
        const long n = long(items.size());
        if (rctx_.size() < std::size_t(std::max(1, threads))) rctx_.resize(std::size_t(std::max(1, threads)));
        const std::size_t S = alive_.size();
        if (ra_.v.cap < S || ra_.v.stamp >= 0xfffffff0u)
        {
            ra_.v.cap = std::max(ra_.v.cap, S + S / 2 + 4096);
            ra_.v.cav.reset(new std::atomic<std::uint64_t>[ra_.v.cap]), ra_.v.ring.reset(new std::atomic<std::uint64_t>[ra_.v.cap]);
            for (std::size_t t = 0; t < ra_.v.cap; ++t) ra_.v.cav[t].store(~std::uint64_t(0), std::memory_order_relaxed), ra_.v.ring[t].store(~std::uint64_t(0), std::memory_order_relaxed);
            ra_.v.stamp = 0;
        }
        // keys of this round: below every key of an earlier round, in the order of the item index
        const std::uint64_t base = std::uint64_t(0xffffffffu - ++ra_.v.stamp) << 32;
        for (ResCtx& c : rctx_)
        {
            if (c.mark.size() < S) c.mark.resize(S + S / 2 + 4096, 0u);
            c.acav.clear(), c.abnd.clear();
        }
        // working order
        std::vector<int>& ord = resOrd_;
        ord.resize(std::size_t(n));
        for (long k = 0; k < n; ++k) ord[std::size_t(k)] = int(k);
        if (spatial && n > 1)
        {
            double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
            for (const ResItem& it : items)
                for (int q = 0; q < 3; ++q) lo[q] = std::min(lo[q], it.x[q]), hi[q] = std::max(hi[q], it.x[q]);
            std::vector<std::pair<std::uint64_t, int>>& key = resKey_;
            key.resize(std::size_t(n));
            for (long k = 0; k < n; ++k) key[std::size_t(k)] = {mortonOf(items[std::size_t(k)].x, lo, hi), int(k)};
            std::sort(key.begin(), key.end());
            for (long k = 0; k < n; ++k) ord[std::size_t(k)] = key[std::size_t(k)].second;
        }
        auto amin = [](std::atomic<std::uint64_t>& a, std::uint64_t k) {
            std::uint64_t cur = a.load(std::memory_order_relaxed);
            while (k < cur && !a.compare_exchange_weak(cur, k, std::memory_order_relaxed)) {}
        };
        // 1. walks and cavities on the frozen mesh; every tet of a cavity / behind a cavity gets the smallest key
        resFor(n, 8, [&](long kk, int tid) {
            const int k = ord[std::size_t(kk)];
            ResCtx& c = rctx_[std::size_t(tid)];
            ResItem& it = items[std::size_t(k)];
            it.ok_ = it.win_ = 0, it.nc_ = it.nb_ = 0, it.state = resLater, it.pv = -1, it.tid_ = tid;
            std::uint64_t rng = 0x9E3779B97F4A7C15ull; // the walk's face order: from the point alone
            for (int q = 0; q < 3; ++q)
            {
                std::uint64_t b;
                std::memcpy(&b, &it.x[q], 8);
                rng = (rng ^ b) * 0xBF58476D1CE4E5B9ull, rng ^= rng >> 31;
            }
            rng |= 1;
            it.tet = walkRO(it.x, it.start, rng, maxSteps, c.st.walkSteps);
            if (it.tet < 0)
            {
                it.state = resNoWalk;
                return;
            }
            if (!pre(std::size_t(k), it.tet))
            {
                it.state = resFiltered;
                return;
            }
            it.ok_ = char(resProbe(c, it.x, it.tet));
            it.oc_ = c.acav.size(), it.nc_ = int(c.cav.size());
            c.acav.insert(c.acav.end(), c.cav.begin(), c.cav.end());
            if (it.ok_) it.ob_ = c.abnd.size(), it.nb_ = int(c.bnd.size()), c.abnd.insert(c.abnd.end(), c.bnd.begin(), c.bnd.end());
            const std::uint64_t key = base | std::uint64_t(std::uint32_t(k));
            for (int t : c.cav) amin(ra_.v.cav[std::size_t(t)], key);
            if (it.ok_)
                for (const RFace& f : c.bnd)
                    if (f.outside >= 0) amin(ra_.v.ring[std::size_t(f.outside)], key);
        });
        const auto tB = std::chrono::steady_clock::now();
        // 2. decided: nobody before it on its cavity or behind it, nobody before it with a cavity behind its own
        resFor(n, 32, [&](long kk, int) {
            const int k = ord[std::size_t(kk)];
            ResItem& it = items[std::size_t(k)];
            if (it.state != resLater) return;
            const ResCtx& c = rctx_[std::size_t(it.tid_)];
            const std::uint64_t key = base | std::uint64_t(std::uint32_t(k));
            bool win = true;
            for (int j = 0; j < it.nc_ && win; ++j)
            {
                const std::size_t t = std::size_t(c.acav[it.oc_ + std::size_t(j)]);
                win = ra_.v.cav[t].load(std::memory_order_relaxed) == key && ra_.v.ring[t].load(std::memory_order_relaxed) >= key;
            }
            for (int j = 0; j < it.nb_ && win; ++j)
            {
                const int u = c.abnd[it.ob_ + std::size_t(j)].outside;
                win = u < 0 || ra_.v.cav[std::size_t(u)].load(std::memory_order_relaxed) >= key;
            }
            it.win_ = char(win);
        });
        const auto tC = std::chrono::steady_clock::now();
        // 3. in list order: the caller's last word, point numbers, slots of the new tets
        std::vector<int>& todo = resTodo_;
        std::vector<int>& slot = resSlot_;
        todo.clear(), slot.clear();
        std::size_t fresh = S;
        for (long k = 0; k < n; ++k)
        {
            ResItem& it = items[std::size_t(k)];
            ++rs_.probes;
            if (it.state == resNoWalk) ++rs_.noWalk;
            else if (it.state == resFiltered) ++rs_.filtered;
            if (it.state != resLater) continue;
            if (!it.win_)
            {
                ++rs_.later;
                continue;
            }
            if (!it.ok_)
            {
                it.state = resRefused, ++rs_.refused;
                continue;
            }
            if (!post(std::size_t(k)))
            {
                it.state = resVetoed, ++rs_.vetoed;
                continue;
            }
            it.state = resInserted, ++rs_.inserted, rs_.cavTets += std::size_t(it.nc_), rs_.newTets += std::size_t(it.nb_);
        }
        // (numbers and slots in the working order: points near each other get numbers and tets near each other, which
        // the loops over the vertices and tets afterwards - smoothing, quality - read as nearby memory)
        for (long kk = 0; kk < n; ++kk)
        {
            const int k = ord[std::size_t(kk)];
            ResItem& it = items[std::size_t(k)];
            if (it.state != resInserted) continue;
            it.pv = int(p_.size() / 3);
            p_.push_back(it.x[0]), p_.push_back(it.x[1]), p_.push_back(it.x[2]);
            it.os_ = slot.size();
            const ResCtx& c = rctx_[std::size_t(it.tid_)];
            for (int j = 0; j < it.nb_; ++j)
            {
                if (j < it.nc_) slot.push_back(c.acav[it.oc_ + std::size_t(j)]);
                else if (!free_.empty()) slot.push_back(free_.back()), free_.pop_back();
                else slot.push_back(int(fresh++));
            }
            todo.push_back(k);
        }
        if (fresh > S)
        {
            alive_.resize(fresh, 0), tv_.resize(4 * fresh, 0), tn_.resize(4 * fresh, -1);
            cs_.resize(4 * fresh, std::numeric_limits<double>::quiet_NaN());
        }
        if (inherit && inherit->size() < alive_.size()) inherit->resize(alive_.size(), -1);
        if (carry && carry->size() < alive_.size()) carry->resize(alive_.size(), -1);
        if (hint_.size() < p_.size() / 3) hint_.resize(p_.size() / 3, -1);
        const auto tD = std::chrono::steady_clock::now();
        // 4. the decided points go in, each into its own tets
        const long nt = long(todo.size());
        resFor(nt, 4, [&](long q, int tid) {
            ResCtx& me = rctx_[std::size_t(tid)];
            const ResItem& it = items[std::size_t(todo[std::size_t(q)])];
            const ResCtx& c = rctx_[std::size_t(it.tid_)];
            const int* cav = &c.acav[it.oc_];
            const RFace* bnd = &c.abnd[it.ob_];
            const int* ns = &slot[it.os_];
            const int reg = inherit ? (*inherit)[std::size_t(cav[0])] : 0, regC = carry ? (*carry)[std::size_t(cav[0])] : 0;
            for (int j = 0; j < it.nc_; ++j) alive_[std::size_t(cav[j])] = 0;
            std::vector<std::pair<std::uint64_t, int>>& pairs = me.pairs;
            pairs.clear();
            for (int j = 0; j < it.nb_; ++j)
            {
                const RFace& f = bnd[j];
                const std::size_t t = std::size_t(ns[j]);
                alive_[t] = 1;
                tv_[4 * t] = f.a, tv_[4 * t + 1] = f.b, tv_[4 * t + 2] = f.c, tv_[4 * t + 3] = it.pv;
                tn_[4 * t] = tn_[4 * t + 1] = tn_[4 * t + 2] = -1, tn_[4 * t + 3] = f.outside;
                if (f.outside >= 0) tn_[4 * std::size_t(f.outside) + std::size_t(f.oface)] = int(t);
                sphere(&tv_[4 * t], &cs_[4 * t]);
                if (inherit && (inheritFresh || j >= it.nc_)) (*inherit)[t] = inheritFresh ? reg : -1;
                if (carry) (*carry)[t] = regC;
                const int vv[3] = {f.a, f.b, f.c};
                for (int i = 0; i < 3; ++i) pairs.push_back({ekey(vv[(i + 1) % 3], vv[(i + 2) % 3]), 4 * int(t) + i});
            }
            // faces through the new point: paired by their edge of the cavity boundary (each comes twice)
            std::size_t cap = 64;
            while (cap < 2 * pairs.size()) cap *= 2;
            if (me.ptab.size() < cap) me.ptab.resize(cap);
            const std::uint64_t mask = cap - 1;
            for (std::size_t k = 0; k < cap; ++k) me.ptab[k].second = -1;
            for (auto& [key2, sl] : pairs)
            {
                std::uint64_t hsh = (key2 * 0x9E3779B97F4A7C15ull) >> 20;
                while (true)
                {
                    auto& e = me.ptab[hsh & mask];
                    if (e.second < 0)
                    {
                        e = {key2, sl};
                        break;
                    }
                    if (e.first == key2)
                    {
                        tn_[std::size_t(sl)] = e.second / 4, tn_[std::size_t(e.second)] = sl / 4;
                        e.first = ~0ull;
                        break;
                    }
                    ++hsh;
                }
            }
            ++me.st.inserted, me.st.cavityTets += std::size_t(it.nc_);
        });
        const auto tE = std::chrono::steady_clock::now();
        // 5. vertex hints and the free list, in list order
        for (long q = 0; q < nt; ++q)
        {
            const ResItem& it = items[std::size_t(todo[std::size_t(q)])];
            const ResCtx& c = rctx_[std::size_t(it.tid_)];
            const int* ns = &slot[it.os_];
            for (int j = 0; j < it.nb_; ++j)
            {
                const int* v = &tv_[4 * std::size_t(ns[j])];
                hint_[std::size_t(v[0])] = ns[j], hint_[std::size_t(v[1])] = ns[j], hint_[std::size_t(v[2])] = ns[j], hint_[std::size_t(v[3])] = ns[j];
            }
            for (int j = it.nb_; j < it.nc_; ++j) free_.push_back(c.acav[it.oc_ + std::size_t(j)]);
            if (it.nb_ > 0) last_ = ns[it.nb_ - 1];
        }
        for (ResCtx& c : rctx_)
        {
            st_.inserted += c.st.inserted, st_.duplicates += c.st.duplicates, st_.walkSteps += c.st.walkSteps;
            st_.cavityTets += c.st.cavityTets, st_.cavityGrown += c.st.cavityGrown;
            c.st = Stats();
        }
        const auto tF = std::chrono::steady_clock::now();
        auto sec = [](std::chrono::steady_clock::time_point a, std::chrono::steady_clock::time_point b) { return std::chrono::duration<double>(b - a).count(); };
        ++rs_.rounds, rs_.tProbe += sec(tA, tB), rs_.tReserve += sec(tB, tC), rs_.tCount += sec(tC, tD), rs_.tCommit += sec(tD, tE), rs_.tHint += sec(tE, tF);
        return std::size_t(nt);
    }
    // The size of the next round from the outcome of the last one (the same numbers for every thread count): half
    // as many points when more than 30 % of them were in the way of each other, twice as many below 12 %
    static std::size_t resNextSize(std::size_t w, std::size_t given, std::size_t later, std::size_t lo, std::size_t hi)
    {
        if (given && 100 * later > 30 * given) w = w / 2;
        else if (given && 100 * later < 12 * given) w = 2 * w;
        return std::max(lo, std::min(hi, w));
    }
    // The grid points of the fill (xyz: 3 per point) into the recovered mesh by reservation rounds: a random order
    // (fixed seed) is the priority; rounds of the next points in that order together with the points the round before
    // left (resNextSize: one point at a time while the cavities are large - the empty volume has tets across the whole
    // domain - and more as the mesh fills). A walk starts at a tet of the nearest point already inserted along the
    // Morton curve of all the points, else at startTet[i] (the tet that held point i before the fill; its slot is a
    // tet nearby afterwards). The points whose walk does not arrive are inserted one by one at the end (search of
    // all tets); bs.failed counts the points that are no vertex. vertexOf[i]: the vertex of point i, -1.
    // carry: see resRound; oneByOne: points that went in one by one (carry does not cover their tets).
    BatchStats insertReserved(const std::vector<double>& xyz, const std::vector<int>& startTet, std::vector<int>& vertexOf, int threads, int grow, std::vector<int>* carry, std::size_t& oneByOne)
    {
        const auto t0 = std::chrono::steady_clock::now();
        BatchStats bs;
        const std::size_t n = xyz.size() / 3;
        bs.points = n, oneByOne = 0;
        vertexOf.assign(n, -1);
        if (!n) return bs;
        std::vector<std::size_t> perm(n);
        for (std::size_t i = 0; i < n; ++i) perm[i] = i;
        std::mt19937_64 rr(0x5EED);
        for (std::size_t i = n; i > 1; --i) std::swap(perm[i - 1], perm[std::size_t(rr() % i)]);
        // Morton rank of every point
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (std::size_t i = 0; i < n; ++i)
            for (int k = 0; k < 3; ++k) lo[k] = std::min(lo[k], xyz[3 * i + std::size_t(k)]), hi[k] = std::max(hi[k], xyz[3 * i + std::size_t(k)]);
        std::vector<std::pair<std::uint64_t, std::size_t>> key(n);
        for (std::size_t i = 0; i < n; ++i) key[i] = {mortonOf(&xyz[3 * i], lo, hi), i};
        std::sort(key.begin(), key.end());
        std::vector<std::size_t> rank(n);
        for (std::size_t r = 0; r < n; ++r) rank[key[r].second] = r;
        std::vector<std::pair<std::uint64_t, std::size_t>>().swap(key);
        std::vector<int> rankVert(n, -1); // by rank: the vertex of an inserted point
        rebuildHints();
        auto start = [&](std::size_t i) {
            const std::size_t r = rank[i];
            for (std::size_t d = 1; d <= 4096; ++d)
            {
                if (r >= d && rankVert[r - d] >= 0)
                {
                    const int t = tetOf(rankVert[r - d]);
                    if (t >= 0) return t;
                }
                if (r + d < n && rankVert[r + d] >= 0)
                {
                    const int t = tetOf(rankVert[r + d]);
                    if (t >= 0) return t;
                }
                if (d >= 64 && i < startTet.size() && startTet[i] >= 0) break;
            }
            if (i < startTet.size() && startTet[i] >= 0 && std::size_t(startTet[i]) < alive_.size() && alive_[std::size_t(startTet[i])]) return startTet[i];
            if (last_ >= 0 && std::size_t(last_) < alive_.size() && alive_[std::size_t(last_)]) return last_;
            for (std::size_t d = 1; d < n; ++d) // (rare: the slot is free and so is the last tet)
            {
                if (r >= d && rankVert[r - d] >= 0 && tetOf(rankVert[r - d]) >= 0) return tetOf(rankVert[r - d]);
                if (r + d < n && rankVert[r + d] >= 0 && tetOf(rankVert[r + d]) >= 0) return tetOf(rankVert[r + d]);
            }
            return last_;
        };
        std::vector<std::size_t> cur, later, tail; // positions in perm, ascending (the priority)
        std::vector<ResItem> items;
        std::size_t at = 0, W = 1;
        resBatch(threads, [&]() {
            while (at < n || !later.empty())
            {
                cur.clear();
                const std::size_t keep = std::min(later.size(), W);
                cur.assign(later.begin(), later.begin() + long(keep));
                later.erase(later.begin(), later.begin() + long(keep));
                while (cur.size() < W && at < n) cur.push_back(at++);
                items.resize(cur.size());
                for (std::size_t q = 0; q < cur.size(); ++q)
                {
                    const std::size_t i = perm[cur[q]];
                    const double* x = &xyz[3 * i];
                    items[q].x[0] = x[0], items[q].x[1] = x[1], items[q].x[2] = x[2];
                    items[q].start = start(i);
                }
                resRound(items, threads, 20000, nullptr, true, carry, true, [](std::size_t, int) { return true; }, [](std::size_t) { return true; });
                std::size_t nl = 0;
                std::vector<std::size_t> again;
                for (std::size_t q = 0; q < cur.size(); ++q)
                {
                    const ResItem& it = items[q];
                    const std::size_t i = perm[cur[q]];
                    if (it.state == resInserted) vertexOf[i] = it.pv, rankVert[rank[i]] = it.pv;
                    else if (it.state == resLater) again.push_back(cur[q]), ++nl;
                    else if (it.state == resNoWalk) tail.push_back(i);
                }
                later.insert(later.begin(), again.begin(), again.end()); // (they come before the ones not given this time)
                bs.deferred1 += nl, ++bs.deferred2;
                W = resNextSize(W, cur.size(), nl, 1, std::max<std::size_t>(64, at / std::size_t(std::max(1, grow))));
            }
        });
        // the rest one by one (walk from the last tet, then the search of all tets)
        std::sort(tail.begin(), tail.end(), [&](std::size_t a, std::size_t b) { return rank[a] < rank[b]; });
        for (std::size_t i : tail) vertexOf[i] = addSteiner(xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]), ++oneByOne;
        for (int v : vertexOf) bs.inserted += std::size_t(v >= 0);
        bs.failed = bs.points - bs.inserted;
        bs.seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        return bs;
    }

  private:
    struct RFace
    {
        int a, b, c, outside, oface; // oface: the face of 'outside' towards the cavity
    };
    struct alignas(64) ResCtx // (own cache lines: the counters of one thread are not on a line another thread reads)
    {
        std::vector<unsigned> mark;
        unsigned stamp = 0;
        std::vector<int> cav, acav;       // cavity of the point at hand; all cavities of the round (this thread's)
        std::vector<RFace> bnd, abnd;     // the same for the cavity faces
        std::vector<std::uint64_t> edges;
        std::vector<std::pair<std::uint64_t, int>> pairs, ptab;
        Stats st;
    };
    std::vector<ResCtx> rctx_;
    // smallest key per slot: (2^32 - 1 - round) << 32 | item index; a key of an earlier round is above every key of
    // the round at hand, so nothing is cleared between rounds
    // (round scratch, not part of the triangulation: a copy of the triangulation starts with none, an assignment
    // leaves the target's own as it is)
    template <class T> struct Scratch
    {
        T v{};
        Scratch() = default;
        Scratch(const Scratch&) {}
        Scratch(Scratch&&) noexcept {}
        Scratch& operator=(const Scratch&) { return *this; }
        Scratch& operator=(Scratch&&) noexcept { return *this; }
    };
    struct ResPool;
    struct ResArrays
    {
        std::unique_ptr<std::atomic<std::uint64_t>[]> cav, ring;
        std::size_t cap = 0;
        std::uint32_t stamp = 0;
        std::unique_ptr<ResPool> pool; // (made by resBatch)
    };
    Scratch<ResArrays> ra_;
    // the team of resBatch: a loop is published (fn, n, chunk; epoch odd = open), every thread takes chunks of it
    // from 'next', 'done' counts the finished items. The caller takes chunks too and waits only for chunks a helper
    // has begun; fn / n / chunk change only while the epoch is even and no helper is inside (active == 0)
    struct ResPool
    {
        std::atomic<std::uint64_t> epoch{0};
        std::atomic<long> next{0}, done{0};
        std::atomic<int> active{0}, quit{0};
        // helpers allowed to take chunks (threads 1..allow). Lowered when the caller had to wait long for a chunk a
        // helper held (a busy machine: the helper lost its core in the middle), raised again while loops go well.
        // Only who does the work changes, never the result.
        std::atomic<int> allow{0};
        int team = 1, good = 0;
        std::atomic<long> cpuM{0}, cpuH{0}; double waitS = 0; long cuts = 0;
        long n = 0, chunk = 1;
        void (*fn)(void*, long, int) = nullptr;
        void* arg = nullptr;
        bool on = false;
        std::mutex m; // helpers with nothing to do sleep on cv (a spinning helper would take a core from a thread that works)
        std::condition_variable cv;
    };
    static double tcpu() // processor time of this thread (diagnostics of MIMESH_TET_ZAMAN only; 0 where there is no such clock)
    {
#if defined(__linux__)
        timespec ts;
        clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts);
        return double(ts.tv_sec) + 1e-9 * double(ts.tv_nsec);
#else
        return 0;
#endif
    }
  public:
    void resDiag() const { if (const ResPool* rp_ = ra_.v.pool.get()) std::fprintf(stderr, "    [havuz] govde islemci: ana %.3f s, yardimci %.3f s; ana bekleme %.3f s; kisma %ld; izin %d\n", 1e-9 * double(rp_->cpuM.load()), 1e-9 * double(rp_->cpuH.load()), rp_->waitS, rp_->cuts, rp_->allow.load()); }
  private:
    static void resPause(unsigned& spins)
    {
        if (++spins < 2000)
        {
#if defined(__x86_64__) || defined(__i386__)
            __builtin_ia32_pause();
#endif
        }
        else std::this_thread::yield();
    }
    void resHelp(int tid)
    {
        ResPool& rp_ = *ra_.v.pool;
        std::uint64_t seen = 0;
        auto ready = [&]() {
            const std::uint64_t e = rp_.epoch.load();
            return rp_.quit.load() != 0 || ((e & 1) && e != seen && tid <= rp_.allow.load(std::memory_order_relaxed));
        };
        while (!rp_.quit.load())
        {
            bool go = false;
            for (int spin = 0; spin < 400 && !(go = ready()); ++spin)
            {
#if defined(__x86_64__) || defined(__i386__)
                __builtin_ia32_pause();
#endif
            }
            if (!go)
            {
                std::unique_lock<std::mutex> lk(rp_.m);
                rp_.cv.wait(lk, ready);
            }
            if (rp_.quit.load()) break;
            rp_.active.fetch_add(1);
            const std::uint64_t e = rp_.epoch.load();
            if (e & 1)
            {
                const long n = rp_.n, chunk = rp_.chunk;
                for (long b; (b = rp_.next.fetch_add(chunk)) < n;)
                {
                    const long e2 = std::min(n, b + chunk);
                    const double c0 = tcpu();
                    for (long k = b; k < e2; ++k) rp_.fn(rp_.arg, k, tid);
                    rp_.cpuH.fetch_add(long((tcpu() - c0) * 1e9));
                    rp_.done.fetch_add(e2 - b);
                }
                seen = e;
            }
            rp_.active.fetch_sub(1);
        }
    }
    // fn(k, thread) for k in [0, n): on the team of resBatch when there is one, else here
    template <class Fn>
    void resFor(long n, long chunk, Fn fn)
    {
        if (!ra_.v.pool || !ra_.v.pool->on || n < 2 * chunk)
        {
            const double c0 = tcpu();
            for (long k = 0; k < n; ++k) fn(k, 0);
            if (ra_.v.pool) ra_.v.pool->cpuM.fetch_add(long((tcpu() - c0) * 1e9));
            return;
        }
        ResPool& rp_ = *ra_.v.pool;
        unsigned spins = 0;
        while (rp_.active.load() != 0) resPause(spins);
        rp_.fn = [](void* a, long k, int tid) { (*static_cast<Fn*>(a))(k, tid); };
        rp_.arg = &fn, rp_.n = n, rp_.chunk = chunk;
        rp_.done.store(0), rp_.next.store(0);
        const auto t0 = std::chrono::steady_clock::now();
        rp_.epoch.fetch_add(1); // open
        {
            std::lock_guard<std::mutex> lk(rp_.m);
        }
        rp_.cv.notify_all();
        for (long b; (b = rp_.next.fetch_add(chunk)) < n;)
        {
            const long e2 = std::min(n, b + chunk);
            const double c0 = tcpu();
            for (long k = b; k < e2; ++k) fn(k, 0);
            rp_.cpuM.fetch_add(long((tcpu() - c0) * 1e9));
            rp_.done.fetch_add(e2 - b);
        }
        const auto t1 = std::chrono::steady_clock::now();
        spins = 0;
        while (rp_.done.load() < n) resPause(spins);
        rp_.epoch.fetch_add(1); // closed
        const double work = std::chrono::duration<double>(t1 - t0).count(), wait = std::chrono::duration<double>(std::chrono::steady_clock::now() - t1).count();
        const int allow = rp_.allow.load(std::memory_order_relaxed);
        rp_.waitS += wait;
        if (wait > 2e-4 && wait > work) rp_.allow.store(allow / 2, std::memory_order_relaxed), rp_.good = 0, ++rp_.cuts;
        else if (++rp_.good >= (allow ? 16 : 256) && allow < rp_.team - 1) rp_.allow.store(allow + 1, std::memory_order_relaxed), rp_.good = 0;
    }
    std::vector<int> resOrd_, resTodo_, resSlot_;
    std::vector<std::pair<std::uint64_t, int>> resKey_;
    ResStats rs_;
    static int resTid()
    {
#ifdef _OPENMP
        return omp_get_thread_num();
#else
        return 0;
#endif
    }
    static std::uint64_t mortonOf(const double* p, const double* lo, const double* hi)
    {
        std::uint64_t code = 0;
        for (int k = 0; k < 3; ++k)
        {
            const double s = hi[k] > lo[k] ? (p[k] - lo[k]) / (hi[k] - lo[k]) : 0.0;
            std::uint64_t x = std::uint64_t(std::min(1.0, std::max(0.0, s)) * 2097151.0) & 0x1fffff;
            x = (x | x << 32) & 0x1f00000000ffffull, x = (x | x << 16) & 0x1f0000ff0000ffull, x = (x | x << 8) & 0x100f00f00f00f00full;
            x = (x | x << 4) & 0x10c30c30c30c30c3ull, x = (x | x << 2) & 0x1249249249249249ull;
            code |= x << (2 - k);
        }
        return code;
    }
    // the walk of locate() without a change of anything (own random state, no search of all tets): the tet holding
    // x, -1 when the walk leaves the mesh or takes more than maxSteps
    int walkRO(const double* x, int t, std::uint64_t& rng, std::size_t maxSteps, std::size_t& steps) const
    {
        if (t < 0 || std::size_t(t) >= alive_.size() || !alive_[std::size_t(t)]) return -1;
        const double sb = sbFor(x);
        struct Count // (the steps are added once, at the end)
        {
            std::size_t n = 0, &to;
            ~Count() { to += n; }
        } cnt{0, steps};
        for (std::size_t guard = 0;;)
        {
            rng ^= rng << 13, rng ^= rng >> 7, rng ^= rng << 17;
            const int r = int(rng >> 32 & 3);
            int next = -1;
            bool blocked = false;
            const int* v = &tv_[4 * std::size_t(t)];
            for (int k = 0; k < 4 && next < 0; ++k)
            {
                const int i = (r + k) & 3;
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), x, sb) < 0)
                {
                    next = tn_[4 * std::size_t(t) + std::size_t(i)];
                    blocked = blocked || next < 0;
                }
            }
            if (next < 0) return blocked ? -1 : t;
            if (++guard > maxSteps) return -1;
            t = next, ++cnt.n;
        }
    }
    // inSphere() without writing the cached sphere
    bool inSphereRO(int t, const double* p) const
    {
        const int* v = &tv_[4 * std::size_t(t)];
        const double* s = &cs_[4 * std::size_t(t)];
        double own[4];
        if (s[3] != s[3]) sphere(v, own), s = own;
        if (s[3] > 0)
        {
            const double dx = p[0] - s[0], dy = p[1] - s[1], dz = p[2] - s[2], d2 = dx * dx + dy * dy + dz * dz;
            if (d2 < s[3] * (1 - 1e-6)) return true;
            if (d2 > s[3] * (1 + 1e-6)) return false;
        }
        return pred::insphere(P(v[0]), P(v[1]), P(v[2]), P(v[3]), p) > 0;
    }
    // the cavity of p (in tet t0) as insert() finds it, nothing changed: c.cav, c.bnd; true: insertable (false: c.cav
    // holds the tets looked at so far)
    bool resProbe(ResCtx& c, const double* p, int t0) const
    {
        const double sb = sbFor(p);
        std::vector<int>& cav = c.cav;
        std::vector<RFace>& bnd = c.bnd;
        cav.assign(1, t0), bnd.clear();
        {
            const int* v = &tv_[4 * std::size_t(t0)];
            for (int i = 0; i < 4; ++i)
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), p, sb) < 0) return false;
            for (int i = 0; i < 4; ++i)
            {
                const double* q = P(v[i]);
                if (q[0] == p[0] && q[1] == p[1] && q[2] == p[2]) return ++c.st.duplicates, false;
            }
        }
        const bool constrained = !cFace_.empty() || !cEdge_.empty();
        auto protectedFace = [&](int t, int i) {
            if (!constrained) return false;
            const int* v = &tv_[4 * std::size_t(t)];
            if (!mayFace(v[F[i][0]], v[F[i][1]], v[F[i][2]])) return false;
            return cFace_.count(tkey(v[F[i][0]], v[F[i][1]], v[F[i][2]])) > 0;
        };
        if (++c.stamp == 0) std::fill(c.mark.begin(), c.mark.end(), 0u), c.stamp = 1;
        const unsigned stamp = c.stamp;
        auto inCav = [&](int u) { return c.mark[std::size_t(u)] == stamp; };
        auto addCav = [&](int u) { c.mark[std::size_t(u)] = stamp; };
        addCav(t0);
        for (std::size_t k = 0; k < cav.size(); ++k)
            for (int i = 0; i < 4; ++i)
            {
                const int u = tn_[4 * std::size_t(cav[k]) + std::size_t(i)];
                if (u >= 0 && !inCav(u) && !protectedFace(cav[k], i) && inSphereRO(u, p)) addCav(u), cav.push_back(u);
            }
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
                    const int a = v[F[i][0]], b = v[F[i][1]], cc = v[F[i][2]];
                    if (pred::orient3d(P(a), P(b), P(cc), p, sb) > 0) bnd.push_back({a, b, cc, u, u >= 0 ? slotOf(u, t) : -1});
                    else if (u >= 0 && !protectedFace(t, i)) grow = u;
                    else return false;
                }
                if (grow >= 0) break;
            }
            if (grow < 0) break;
            addCav(grow), cav.push_back(grow), ++c.st.cavityGrown;
        }
        if (constrained && !cEdge_.empty())
        {
            std::vector<std::uint64_t>& onB = c.edges;
            onB.clear();
            for (const RFace& f : bnd) onB.push_back(ekey(f.a, f.b)), onB.push_back(ekey(f.b, f.c)), onB.push_back(ekey(f.c, f.a));
            bool sorted = false;
            for (int t : cav)
            {
                const int* v = &tv_[4 * std::size_t(t)];
                for (int i = 0; i < 4; ++i)
                    for (int j = i + 1; j < 4; ++j)
                    {
                        if (!mayEdge(v[i], v[j])) continue;
                        // (an edge of a face of t on the cavity boundary is on the boundary: no lookup, no sorted list)
                        bool onFace = false;
                        for (int q = 0; q < 4 && !onFace; ++q)
                        {
                            if (q == i || q == j) continue;
                            const int u = tn_[4 * std::size_t(t) + std::size_t(q)];
                            onFace = u < 0 || !inCav(u);
                        }
                        if (onFace) continue;
                        const std::uint64_t e = ekey(v[i], v[j]);
                        if (!cEdge_.count(e)) continue;
                        if (!sorted) std::sort(onB.begin(), onB.end()), sorted = true;
                        if (!std::binary_search(onB.begin(), onB.end(), e)) return false;
                    }
            }
        }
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
    std::size_t hullFlips = 0; // edges recovered by recoverEdgeOverHull (rounding-level fold of a flat hull part)
    std::size_t steiner = 0, outsideSplit = 0, edgeRec = 0, edgeCol = 0, edgeStuck = 0, faceRec = 0, faceCol = 0, faceStuck = 0, flips = 0, undone = 0;
    bool structureAfter = false;
    double recoverSeconds = 0;
    std::size_t lastResortEdges = 0, lastResortFaces = 0, lastResortPoints = 0, steinerRemoved = 0; // the conforming last resort: edges, triangles, surface points parted
};

inline ConformityReport harvestConformity(const TetInput& in, Delaunay3& dt, bool checkDelaunay, bool recover)
{
    const bool hz = std::getenv("MIMESH_TET_ZAMAN") != nullptr;
    // MIMESH_TET_KURTARMA_ESKI=1: without the hull walk and the conforming last resort (the recovery before them)
    const bool oldRecovery = [] { const char* e = std::getenv("MIMESH_TET_KURTARMA_ESKI"); return e && e[0] == '1'; }();
    const bool trace = std::getenv("MIMESH_TET_KURTARMA_IZ") != nullptr;
    // MIMESH_TET_KURTARMA_ERKEN=1: the hull walk and the conforming way are tried as soon as the flips leave an edge
    // (before the rows of points; recovery of a hard input several times faster). Off by default: the meshes that the
    // older strategies recover stay exactly as they were, the new steps act only where the run would have ended.
    const bool early = [] { const char* e = std::getenv("MIMESH_TET_KURTARMA_ERKEN"); return e && e[0] == '1'; }();
    bool lastNeeded = false;
    auto H0 = std::chrono::steady_clock::now();
    auto hp = [&](const char* w) {
        if (!hz) return;
        const auto n = std::chrono::steady_clock::now();
        std::fprintf(stderr, "    [sinir] %-10s %.3f\n", w, std::chrono::duration<double>(n - H0).count());
        H0 = n;
    };
    ConformityReport r;
    r.points = in.numPoints(), r.duplicates = dt.stats().duplicates, r.seconds = dt.stats().seconds;
    r.cavityMean = dt.stats().inserted ? double(dt.stats().cavityTets) / double(dt.stats().inserted) : 0;
    r.walkMean = dt.stats().inserted ? double(dt.stats().walkSteps) / double(dt.stats().inserted) : 0;
    r.structureOk = dt.valid(&r.why);
    hp("gecerlilik");
    if (checkDelaunay) r.nonDelaunay = dt.nonDelaunayFaces();
    auto k2 = [](int a, int b) { return a < b ? (std::uint64_t(std::uint32_t(a)) << 32) | std::uint32_t(b) : (std::uint64_t(std::uint32_t(b)) << 32) | std::uint32_t(a); };
    // the input edges (triangle edges + embedded edges) and triangles as sorted lists, the entries of a vertex (the
    // smaller index of an edge, the smallest of a triangle) side by side: a lookup reads one offset and a few
    // neighbours (hash sets of a million entries cost a cache miss or two per lookup, ten lookups per tet). eHas /
    // tHas: the entry is an edge / face of the tets (set by scanEdges / scanFaces).
    std::vector<std::pair<int, int>> ue;
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
        for (int k = 0; k < 3; ++k)
        {
            const int a = in.tri[3 * t + std::size_t(k)], b = in.tri[3 * t + std::size_t((k + 1) % 3)];
            ue.push_back({std::min(a, b), std::max(a, b)});
        }
    for (const TetVolume& v : in.volumes)
        for (auto& [a, b] : v.embeddedEdges) ue.push_back({std::min(a, b), std::max(a, b)});
    std::sort(ue.begin(), ue.end());
    ue.erase(std::unique(ue.begin(), ue.end()), ue.end());
    std::vector<std::array<int, 3>> tris;
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        std::array<int, 3> f{in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]};
        std::sort(f.begin(), f.end());
        tris.push_back(f);
    }
    std::sort(tris.begin(), tris.end());
    tris.erase(std::unique(tris.begin(), tris.end()), tris.end());
    const std::size_t nV = dt.numAllPoints() + 8;
    std::vector<int> eOff(nV + 1, 0), tOff(nV + 1, 0);
    for (auto& e : ue)
        if (e.first >= 0 && std::size_t(e.first) < nV) ++eOff[std::size_t(e.first) + 1];
    for (auto& f : tris)
        if (f[0] >= 0 && std::size_t(f[0]) < nV) ++tOff[std::size_t(f[0]) + 1];
    for (std::size_t v = 0; v < nV; ++v) eOff[v + 1] += eOff[v], tOff[v + 1] += tOff[v];
    auto findE = [&](int a, int b) -> int { // index in ue, -1: not an input edge
        if (a > b) std::swap(a, b);
        if (a < 0 || std::size_t(a) >= nV) return -1;
        for (int k = eOff[std::size_t(a)]; k < eOff[std::size_t(a) + 1]; ++k)
            if (ue[std::size_t(k)].second == b) return k;
        return -1;
    };
    auto findT = [&](const std::array<int, 3>& f) -> int { // f sorted; index in tris, -1: not an input triangle
        if (f[0] < 0 || std::size_t(f[0]) >= nV) return -1;
        for (int k = tOff[std::size_t(f[0])]; k < tOff[std::size_t(f[0]) + 1]; ++k)
            if (tris[std::size_t(k)][1] == f[1] && tris[std::size_t(k)][2] == f[2]) return k;
        return -1;
    };
    std::vector<char> eHas(ue.size(), 0), tHas(tris.size(), 0), eTri(ue.size(), 0);
    std::vector<int> triIdx(in.triFace.size(), -1); // input triangle -> index in tris
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        std::array<int, 3> f{in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]};
        for (int k = 0; k < 3; ++k)
        {
            const int e = findE(f[std::size_t(k)], f[std::size_t((k + 1) % 3)]);
            if (e >= 0) eTri[std::size_t(e)] = 1;
        }
        std::sort(f.begin(), f.end());
        if (t < triIdx.size()) triIdx[t] = findT(f);
    }
    auto hasE = [&](int a, int b) {
        const int e = findE(a, b);
        return e >= 0 && eHas[std::size_t(e)] != 0;
    };
    auto hasT = [&](std::size_t t) { return t < triIdx.size() && triIdx[t] >= 0 && tHas[std::size_t(triIdx[t])]; };
    // only vertices of input edges / triangles can make them (most tets have an inner vertex: skipped cheaply)
    std::vector<char> onB(nV, 0);
    for (auto& e : ue)
        if (e.first >= 0 && std::size_t(e.second) < nV) onB[std::size_t(e.first)] = onB[std::size_t(e.second)] = 1;
    auto isB = [&](int v) { return std::size_t(v) < onB.size() && onB[std::size_t(v)]; };
    auto scanEdges = [&] {
        dt.forEachTet([&](const int* v) {
            const bool b[4] = {isB(v[0]), isB(v[1]), isB(v[2]), isB(v[3])};
            for (int i = 0; i < 4; ++i)
                for (int j = i + 1; j < 4; ++j)
                {
                    if (!b[i] || !b[j]) continue;
                    const int e = findE(v[i], v[j]);
                    if (e >= 0) eHas[std::size_t(e)] = 1;
                }
        });
    };
    auto scanFaces = [&] {
        dt.forEachTet([&](const int* v) {
            const bool b[4] = {isB(v[0]), isB(v[1]), isB(v[2]), isB(v[3])};
            for (int i = 0; i < 4; ++i)
            {
                if (!b[Delaunay3::F[i][0]] || !b[Delaunay3::F[i][1]] || !b[Delaunay3::F[i][2]]) continue;
                std::array<int, 3> f{v[Delaunay3::F[i][0]], v[Delaunay3::F[i][1]], v[Delaunay3::F[i][2]]};
                std::sort(f.begin(), f.end());
                const int k = findT(f);
                if (k >= 0) tHas[std::size_t(k)] = 1;
            }
        });
    };
    dt.forEachTet([&](const int*) { ++r.tets; });
    scanEdges(), scanFaces();
    hp("tarama");
    std::map<int, std::size_t> missByFace;
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        ++r.triangles;
        if (!hasT(t)) ++r.missingTriangles, ++missByFace[in.triFace[t]];
    }
    for (std::size_t e = 0; e < ue.size(); ++e)
        if (eTri[e]) ++r.edges, r.missingEdges += !eHas[e];
    for (const TetVolume& v : in.volumes)
        for (auto& [a, b] : v.embeddedEdges) ++r.embeddedEdges, r.missingEmbeddedEdges += !hasE(a, b);
    std::vector<std::pair<std::size_t, int>> w;
    for (auto& [f, n] : missByFace) w.push_back({n, f});
    std::sort(w.rbegin(), w.rend());
    for (std::size_t i = 0; i < w.size() && i < 5; ++i) r.worstFaces.push_back(w[i].second);
    if (!recover) return r;
    // recovery: protect what is there, then edges, then triangles
    const auto t0 = std::chrono::steady_clock::now();
    r.recovered = true;
    dt.dropFar();
    hp("uzak");
    // the work list: triangle edges (smaller index first) and embedded edges (as given), sorted
    std::vector<std::pair<int, int>> edges;
    for (std::size_t e = 0; e < ue.size(); ++e)
        if (eTri[e]) edges.push_back(ue[e]);
    for (const TetVolume& v : in.volumes)
        for (auto& e : v.embeddedEdges) edges.push_back(e);
    std::sort(edges.begin(), edges.end());
    edges.erase(std::unique(edges.begin(), edges.end()), edges.end());
    for (auto& [a, b] : edges)
        if (hasE(a, b)) dt.protectEdge(a, b);
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        std::array<int, 3> f{in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]};
        std::sort(f.begin(), f.end());
        if (hasT(t)) dt.protectFace(f[0], f[1], f[2]);
    }
    // only the missing edges and triangles are worked on (the others are protected above); hasEdge walks a star
    std::vector<std::pair<int, int>> missE;
    for (auto& e : edges)
        if (!hasE(e.first, e.second)) missE.push_back(e);
    std::vector<std::size_t> missT;
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
        if (!hasT(t)) missT.push_back(t);
    // The conforming last resort (see Delaunay3::partVertex) for the edges LE and the triangles LT that are still
    // missing. All or nothing: on any failure the triangulation is put back as it was.
    auto conforming = [&](const std::vector<std::pair<int, int>>& LE, const std::vector<std::size_t>& LT) -> bool {
        dt.checkpoint();
        const ConformityReport rs = r;
        // (MIMESH_TET_KURTARMA_IZ=1: where it gave up. 1-3 edge pieces, 4-9 triangle faces, 10 a point could not leave
        // the surface, 11-12 final check)
        auto fail = [&](int why) {
            if (trace) std::fprintf(stderr, "[MIMESH-TET] uyumlu kurtarma birakti: neden %d (%zu kenar, %zu ucgen)\n", why, LE.size(), LT.size());
            dt.rollback(), r = rs;
            return false;
        };
        using Tri = std::array<int, 3>;
        auto key = [](int a, int b) { return std::make_pair(std::min(a, b), std::max(a, b)); };
        std::map<std::pair<int, int>, std::vector<int>> chain; // input edge (min, max) -> its vertices from min to max
        struct Tag { int kind, a, b; std::size_t tr; }; // kind 0: on the input edge (a, b); 1: on triangle TRs[tr]
        std::map<int, Tag> tag;
        std::vector<int> order;
        // 1. the edges: a point at a crossing until every piece is a tet edge
        for (auto e : LE)
        {
            const auto k2e = key(e.first, e.second);
            if (chain.count(k2e)) continue;
            std::vector<int> ch{k2e.first, k2e.second};
            for (int guard = 0;; ++guard)
            {
                std::size_t k = 0;
                for (; k + 1 < ch.size(); ++k)
                {
                    if (dt.hasEdge(ch[k], ch[k + 1]) || dt.recoverEdge(ch[k], ch[k + 1]) == Delaunay3::Rec::Recovered) dt.protectEdge(ch[k], ch[k + 1]);
                    else break;
                }
                if (k + 1 >= ch.size()) break;
                if (guard >= 64) return fail(1);
                std::vector<Delaunay3::SegHit> hits;
                if (!dt.segmentHits(ch[k], ch[k + 1], hits)) return fail(2);
                int v = -1;
                for (const auto& h : hits)
                    if ((v = dt.addSteinerAt(h)) >= 0) break;
                if (v < 0) return fail(3);
                ch.insert(ch.begin() + std::ptrdiff_t(k) + 1, v), tag[v] = Tag{0, k2e.first, k2e.second, 0}, order.push_back(v), ++r.steiner;
            }
            chain[k2e] = ch;
        }
        // 2. the triangles: a point where a tet edge pierces one, until its faces tile it
        struct TR
        {
            std::size_t t;
            int c[3];
            std::vector<int> inner;
            std::vector<Tri> faces;
        };
        std::vector<TR> TRs;
        auto chainOf = [&](int a, int b) {
            auto it = chain.find(key(a, b));
            return it == chain.end() ? std::vector<int>{std::min(a, b), std::max(a, b)} : it->second;
        };
        auto onVerts = [&](const TR& T) {
            std::vector<int> on(T.inner);
            for (int k = 0; k < 3; ++k)
                for (int v : chainOf(T.c[k], T.c[(k + 1) % 3])) on.push_back(v);
            std::sort(on.begin(), on.end());
            on.erase(std::unique(on.begin(), on.end()), on.end());
            return on;
        };
        for (std::size_t t : LT)
        {
            TR T{t, {in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]}, {}, {}};
            for (int guard = 0;; ++guard)
            {
                std::vector<Delaunay3::Pierce> pc;
                if (!dt.trianglePiercings(T.c[0], T.c[1], T.c[2], onVerts(T), pc)) return fail(4);
                if (pc.empty()) break;
                if (guard >= 400) return fail(5);
                int v = -1;
                for (const auto& p : pc)
                    if ((v = dt.splitEdgeAt(p.s, p.e, p.x)) >= 0) break;
                if (v < 0) return fail(6);
                T.inner.push_back(v), tag[v] = Tag{1, 0, 0, TRs.size()}, order.push_back(v), ++r.steiner;
            }
            // its faces: the tet faces between the vertices on it, without the flat ones along one side
            const std::vector<int> on = onVerts(T);
            std::vector<std::vector<int>> sides;
            for (int k = 0; k < 3; ++k) sides.push_back(chainOf(T.c[k], T.c[(k + 1) % 3]));
            std::map<std::pair<int, int>, int> cnt;
            for (const Tri& f : dt.facesAmong(on))
            {
                bool flat = false;
                for (const auto& sd : sides)
                    flat = flat || (std::find(sd.begin(), sd.end(), f[0]) != sd.end() && std::find(sd.begin(), sd.end(), f[1]) != sd.end() && std::find(sd.begin(), sd.end(), f[2]) != sd.end());
                if (flat) continue;
                T.faces.push_back(f);
                for (int k = 0; k < 3; ++k) ++cnt[key(f[std::size_t(k)], f[std::size_t((k + 1) % 3)])];
            }
            if (T.faces.empty()) return fail(7);
            for (const auto& sd : sides)
                for (std::size_t k = 0; k + 1 < sd.size(); ++k)
                {
                    auto it = cnt.find(key(sd[k], sd[k + 1]));
                    if (it == cnt.end() || it->second != 1) return fail(8);
                    it->second = 2;
                }
            for (auto& [e, c] : cnt)
                if (c != 2) return fail(9);
            for (const Tri& f : T.faces) dt.protectFace(f[0], f[1], f[2]);
            TRs.push_back(T);
        }
        // 3. the points leave the surface one by one (the last one first)
        auto others = [&](const std::vector<Tri>& faces, int q) {
            std::vector<std::pair<int, int>> out;
            for (const Tri& f : faces)
                if (f[0] == q) out.push_back({f[1], f[2]});
                else if (f[1] == q) out.push_back({f[0], f[2]});
                else if (f[2] == q) out.push_back({f[0], f[1]});
            return out;
        };
        // the link pairs as a path from 'from' to 'to' (from == to: a closed ring, without the repeated end)
        auto walk = [&](const std::vector<std::pair<int, int>>& pr, int from, int to, std::vector<int>& out) {
            out.assign(1, from);
            std::vector<char> used(pr.size(), 0);
            int cur = from;
            for (std::size_t step = 0; step < pr.size(); ++step)
            {
                int nxt = -1;
                std::size_t at = 0;
                for (std::size_t k = 0; k < pr.size(); ++k)
                {
                    if (used[k] || (pr[k].first != cur && pr[k].second != cur)) continue;
                    const int o = pr[k].first == cur ? pr[k].second : pr[k].first;
                    if (nxt < 0 || o < nxt) nxt = o, at = k;
                }
                if (nxt < 0) return false;
                used[at] = 1, cur = nxt;
                if (cur == to) { if (from != to) out.push_back(cur); break; }
                out.push_back(cur);
            }
            if (cur != to) return false;
            for (char u : used)
                if (!u) return false;
            return true;
        };
        auto unit = [](double* v) {
            const double l = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
            if (!(l > 0)) return false;
            for (int q = 0; q < 3; ++q) v[q] /= l;
            return true;
        };
        auto cross = [&](int o, int x, int y, double* n) {
            const double *O = dt.point(o), *X = dt.point(x), *Y = dt.point(y);
            const double u[3] = {X[0] - O[0], X[1] - O[1], X[2] - O[2]}, w[3] = {Y[0] - O[0], Y[1] - O[1], Y[2] - O[2]};
            n[0] = u[1] * w[2] - u[2] * w[1], n[1] = u[2] * w[0] - u[0] * w[2], n[2] = u[0] * w[1] - u[1] * w[0];
            return true;
        };
        int nRemoved = 0;
        auto removeOne = [&](int q) -> bool {
            const Tag tg = tag[q];
            std::vector<int> ring;
            std::vector<std::size_t> wing; // TRs touched
            double d[3] = {0, 0, 0};
            int d0 = -1, d1 = -1, prev = -1, next = -1;
            if (tg.kind == 1)
            {
                TR& T = TRs[tg.tr];
                const auto pr = others(T.faces, q);
                if (pr.empty() || !walk(pr, pr[0].first, pr[0].first, ring)) return false;
                cross(T.c[0], T.c[1], T.c[2], d);
                if (!unit(d)) return false;
                wing.push_back(tg.tr);
            }
            else
            {
                const std::vector<int>& ch = chain[key(tg.a, tg.b)];
                const auto it = std::find(ch.begin(), ch.end(), q);
                if (it == ch.end() || it == ch.begin() || it + 1 == ch.end()) return false;
                prev = *(it - 1), next = *(it + 1);
                for (std::size_t k = 0; k < TRs.size(); ++k)
                {
                    const int* c = TRs[k].c;
                    if ((c[0] == tg.a || c[1] == tg.a || c[2] == tg.a) && (c[0] == tg.b || c[1] == tg.b || c[2] == tg.b)) wing.push_back(k);
                }
                if (wing.size() != 2) return false;
                std::vector<int> p1, p2;
                if (!walk(others(TRs[wing[0]].faces, q), prev, next, p1) || !walk(others(TRs[wing[1]].faces, q), prev, next, p2)) return false;
                ring = p1;
                d0 = 0, d1 = int(p1.size()) - 1;
                for (std::size_t k = p2.size() - 1; k-- > 1;) ring.push_back(p2[k]);
                int c3[2];
                for (int w = 0; w < 2; ++w)
                {
                    const int* c = TRs[wing[std::size_t(w)]].c;
                    c3[w] = (c[0] != tg.a && c[0] != tg.b) ? c[0] : (c[1] != tg.a && c[1] != tg.b) ? c[1] : c[2];
                }
                double n1[3], n2[3];
                cross(tg.a, tg.b, c3[0], n1), cross(tg.a, c3[1], tg.b, n2);
                if (!unit(n1) || !unit(n2)) return false;
                for (int k = 0; k < 3; ++k) d[k] = n1[k] + n2[k];
                if (!(d[0] * d[0] + d[1] * d[1] + d[2] * d[2] > 1e-12) || !unit(d)) return false;
            }
            {
                std::vector<int> srt(ring);
                std::sort(srt.begin(), srt.end());
                if (std::adjacent_find(srt.begin(), srt.end()) != srt.end()) return false;
            }
            std::vector<Tri> gone;
            for (std::size_t w : wing)
                for (const Tri& f : TRs[w].faces)
                    if (f[0] == q || f[1] == q || f[2] == q) gone.push_back(f);
            for (const Tri& f : gone) dt.unprotectFace(f[0], f[1], f[2]);
            if (tg.kind == 0) dt.unprotectEdge(prev, q), dt.unprotectEdge(q, next);
            double hq = 1e300;
            for (int v : ring)
            {
                const double *X = dt.point(v), *Q = dt.point(q);
                hq = std::min(hq, std::sqrt((X[0] - Q[0]) * (X[0] - Q[0]) + (X[1] - Q[1]) * (X[1] - Q[1]) + (X[2] - Q[2]) * (X[2] - Q[2])));
            }
            std::vector<Tri> tris;
            int q1 = -1, q2 = -1;
            if (!dt.partVertex(q, ring, d, d0, d1, tris, q1, q2))
            {
                for (const Tri& f : gone) dt.protectFace(f[0], f[1], f[2]);
                if (tg.kind == 0) dt.protectEdge(prev, q), dt.protectEdge(q, next);
                return false;
            }
            for (std::size_t w : wing)
            {
                auto& F = TRs[w].faces;
                F.erase(std::remove_if(F.begin(), F.end(), [&](const Tri& f) { return f[0] == q || f[1] == q || f[2] == q; }), F.end());
            }
            auto ringIdx = [&](int v) { return int(std::find(ring.begin(), ring.end(), v) - ring.begin()); };
            for (Tri f : tris)
            {
                std::size_t w = wing[0];
                if (tg.kind == 0)
                {
                    const int i0 = ringIdx(f[0]), i1 = ringIdx(f[1]), i2 = ringIdx(f[2]);
                    if (i0 > d1 || i1 > d1 || i2 > d1) w = wing[1];
                }
                std::sort(f.begin(), f.end());
                TRs[w].faces.push_back(f);
                dt.protectFace(f[0], f[1], f[2]);
            }
            if (tg.kind == 0)
            {
                std::vector<int>& ch = chain[key(tg.a, tg.b)];
                ch.erase(std::find(ch.begin(), ch.end(), q));
                dt.protectEdge(prev, next);
            }
            else
            {
                auto& I = TRs[tg.tr].inner;
                I.erase(std::find(I.begin(), I.end(), q));
            }
            tag.erase(q);
            // away from the surface, as far as it helps the tets around
            // (the points of one edge all leave along the same direction d: tilted to one side and the other in turn,
            // so that four of them are not coplanar)
            std::vector<double> steps;
            for (double s : {0.5, 0.35, 0.25, 0.18, 0.12, 0.08, 0.05}) steps.push_back(s * hq), steps.push_back(-s * hq);
            double dq[3] = {d[0], d[1], d[2]};
            if (tg.kind == 0)
            {
                const double *A = dt.point(tg.a), *B = dt.point(tg.b);
                double e[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]};
                if (unit(e))
                {
                    const double w = (nRemoved % 2 ? 0.3 : -0.3);
                    dq[0] += w * (e[1] * d[2] - e[2] * d[1]), dq[1] += w * (e[2] * d[0] - e[0] * d[2]), dq[2] += w * (e[0] * d[1] - e[1] * d[0]);
                    unit(dq);
                }
            }
            ++nRemoved;
            dt.slideVertex(q1, dq, steps);
            if (q2 >= 0) dt.slideVertex(q2, dq, steps);
            if (q1 != q || q2 >= 0) ++r.steiner;
            return true;
        };
        std::vector<int> left(order.rbegin(), order.rend());
        for (bool progress = true; progress && !left.empty();)
        {
            progress = false;
            for (std::size_t k = 0; k < left.size();)
                if (removeOne(left[k])) left.erase(left.begin() + std::ptrdiff_t(k)), progress = true;
                else ++k;
        }
        if (!left.empty()) return fail(10);
        for (const TR& T : TRs)
            if (!dt.hasFace(T.c[0], T.c[1], T.c[2])) return fail(11);
        for (auto& [e, ch] : chain)
            if (ch.size() != 2 || !dt.hasEdge(e.first, e.second)) return fail(12);
        dt.commit();
        for (const TR& T : TRs) dt.protectFace(T.c[0], T.c[1], T.c[2]);
        for (auto& [e, ch] : chain) dt.protectEdge(e.first, e.second);
        r.edgeRec += chain.size(), r.faceRec += TRs.size();
        r.lastResortEdges += chain.size(), r.lastResortFaces += TRs.size(), r.lastResortPoints += order.size();
        return true;
    };
    // interior Steiner points for what the flips left: a point just inside the domain beside the missing edge (offset
    // from its midpoint along the inward normal of its two input triangles); the surface is not touched
    {
        std::map<int, bool> outward;
        for (const TetVolume& v : in.volumes)
            for (auto& [f, o] : v.faces) outward.emplace(f, o);
        // (summed over the input triangles of the edge in their order; only the missing edges are looked up)
        std::unordered_map<std::uint64_t, std::array<double, 3>> inward;
        std::unordered_set<std::uint64_t> missKey;
        for (auto& [a, b] : missE) missKey.insert(k2(a, b));
        for (std::size_t t = 0; !missKey.empty() && 3 * t + 2 < in.tri.size(); ++t)
        {
            const int a = in.tri[3 * t], b = in.tri[3 * t + 1], c = in.tri[3 * t + 2];
            if (!missKey.count(k2(a, b)) && !missKey.count(k2(b, c)) && !missKey.count(k2(c, a))) continue;
            const double *A = &in.xyz[std::size_t(3 * a)], *B = &in.xyz[std::size_t(3 * b)], *C = &in.xyz[std::size_t(3 * c)];
            const double u[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]}, w[3] = {C[0] - A[0], C[1] - A[1], C[2] - A[2]};
            double n[3] = {u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]};
            const double l = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
            if (l <= 0) continue;
            auto it = outward.find(in.triFace[t]);
            const double sg = (it == outward.end() || it->second) ? -1.0 / l : 1.0 / l; // inward
            for (int k = 0; k < 3; ++k)
            {
                const std::uint64_t e = k2(in.tri[3 * t + std::size_t(k)], in.tri[3 * t + std::size_t((k + 1) % 3)]);
                if (!missKey.count(e)) continue;
                auto& d = inward[e];
                for (int q = 0; q < 3; ++q) d[std::size_t(q)] += sg * n[q];
            }
        }
        // a flat face meshed symmetrically (blunt trailing edge cap, wing tip cap of a symmetric profile under a thin
        // boundary layer): the missing edge is the other diagonal of a cocircular quad, and the tets on the outer side
        // of the face have vertices coplanar with a boundary edge, so no flip makes it without a flat tet; a point
        // inserted the Delaunay way beside it opens the quad to the far side (an edge through the face). A point just
        // outside the domain beside the edge's midpoint, replacing only the tets on that side (or splitting the tet
        // holding it), gives the flips a non-flat ring; it ends up in outside tets and is dropped with them. Kept
        // only if the edge and its triangles come out (tried on a copy). Done before the plain flips: flips of the
        // neighbouring diagonals first leave rings this cannot open (kanat-govde with cap seeds). Only on faces with
        // the domain on one side (not on faces between two volumes or inside one).
        std::map<int, int> faceUse;
        for (const TetVolume& v : in.volumes)
        {
            for (auto& [f, o] : v.faces) ++faceUse[f];
            for (int f : v.embeddedFaces) faceUse[f] += 2;
        }
        auto outsideSplit = [&](int a, int b, const std::array<double, 3>& in3, const std::vector<std::size_t>& tris) -> bool {
            const double *A = &in.xyz[std::size_t(3 * a)], *B = &in.xyz[std::size_t(3 * b)];
            const double L = std::sqrt((B[0] - A[0]) * (B[0] - A[0]) + (B[1] - A[1]) * (B[1] - A[1]) + (B[2] - A[2]) * (B[2] - A[2]));
            const double dl = std::sqrt(in3[0] * in3[0] + in3[1] * in3[1] + in3[2] * in3[2]);
            if (dl <= 0 || L <= 0) return false;
            // the edge crosses one tet edge st (the other diagonal): the ring of st splits at a and b into a chain on
            // each side of the face; the tets of the outer chain are replaced by a star from one new point, which leaves
            // st a ring of four (the 4-4 flip). Else: a point that splits the tet holding it.
            const double outw[3] = {-in3[0], -in3[1], -in3[2]};
            const std::vector<int> outerChain = dt.sideChain(a, b, outw);
            for (double fr : {0.05, 0.1, 0.02, 0.2})
                for (int mode = outerChain.empty() ? 1 : 0; mode < 2; ++mode) // 0: outer tets only, 1: split
                {
                    dt.checkpoint();
                    const ConformityReport rs = r;
                    double x[3];
                    for (int q = 0; q < 3; ++q) x[q] = 0.5 * (A[q] + B[q]) - fr * L * in3[std::size_t(q)] / dl;
                    if ((mode == 0 ? dt.addSteinerInto(x[0], x[1], x[2], outerChain) : dt.splitSteiner(x[0], x[1], x[2])) >= 0)
                    {
                        ++r.steiner;
                        bool ok = dt.hasEdge(a, b) || dt.recoverEdge(a, b) == Delaunay3::Rec::Recovered;
                        if (ok) dt.protectEdge(a, b), ++r.edgeRec;
                        for (std::size_t t : tris)
                        {
                            if (!ok) break;
                            const int p = in.tri[3 * t], q = in.tri[3 * t + 1], s = in.tri[3 * t + 2];
                            if (dt.hasFace(p, q, s)) dt.protectFace(p, q, s);
                            else if (dt.hasEdge(p, q) && dt.hasEdge(q, s) && dt.hasEdge(s, p) && dt.recoverFace(p, q, s) == Delaunay3::Rec::Recovered)
                                dt.protectFace(p, q, s), ++r.faceRec;
                            else if (!(dt.hasEdge(p, q) && dt.hasEdge(q, s) && dt.hasEdge(s, p))) continue; // another edge still missing: its own turn
                            else ok = false;
                        }
                        if (ok) return dt.commit(), ++r.outsideSplit, true;
                    }
                    dt.rollback(), r = rs;
                }
            return false;
        };
        {
            std::unordered_map<std::uint64_t, std::vector<std::size_t>> trisOf;
            std::unordered_set<std::uint64_t> left;
            for (auto& [a, b] : missE)
                if (!dt.hasEdge(a, b)) left.insert(k2(a, b));
            if (!left.empty())
                for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
                    for (int k = 0; k < 3; ++k)
                    {
                        const std::uint64_t e = k2(in.tri[3 * t + std::size_t(k)], in.tri[3 * t + std::size_t((k + 1) % 3)]);
                        if (left.count(e)) trisOf[e].push_back(t);
                    }
            for (auto& [a, b] : missE)
            {
                if (dt.hasEdge(a, b)) continue;
                auto it = inward.find(k2(a, b));
                const auto& tr = trisOf[k2(a, b)];
                bool oneSided = !tr.empty();
                for (std::size_t t : tr) oneSided = oneSided && faceUse[in.triFace[t]] == 1;
                if (it != inward.end() && oneSided) outsideSplit(a, b, it->second, tr);
            }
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
                // an edge in a flat part of the hull that the hull folds over (nothing crosses it: no flip, and no
                // inner point either): turned on the hull at once
                else if (!oldRecovery && early && res == Delaunay3::Rec::Stuck && pass == 0 &&
                         (dt.recoverEdgeOverHull(a, b) == Delaunay3::Rec::Recovered || dt.recoverEdgeOverHullWalk(a, b) == Delaunay3::Rec::Recovered))
                    dt.protectEdge(a, b), ++r.edgeRec, ++r.hullFlips;
            }
        // last resort for an edge: a ring of points around its midpoint, perpendicular to it, starting at the inward
        // normal and going round both sides in 10-degree steps (a sharp edge's inward normal can point at the crossing
        // face that a sideways point clears; a point that lands outside ends up in outside tets and is dropped)
        auto ringEdge = [&](int a, int b, std::array<double, 3> d, int from, int count) -> bool {
            const double *A = &in.xyz[std::size_t(3 * a)], *B = &in.xyz[std::size_t(3 * b)];
            const double L = std::sqrt((B[0] - A[0]) * (B[0] - A[0]) + (B[1] - A[1]) * (B[1] - A[1]) + (B[2] - A[2]) * (B[2] - A[2]));
            const double dl = std::sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
            if (dl <= 0 || L <= 0) return false;
            const double t[3] = {(B[0] - A[0]) / L, (B[1] - A[1]) / L, (B[2] - A[2]) / L};
            double n[3] = {d[0] / dl, d[1] / dl, d[2] / dl};
            const double tn = t[0] * n[0] + t[1] * n[1] + t[2] * n[2];
            for (int q = 0; q < 3; ++q) n[q] -= tn * t[q];
            const double nl = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
            if (nl <= 1e-12) return false;
            for (double& q : n) q /= nl;
            const double w[3] = {t[1] * n[2] - t[2] * n[1], t[2] * n[0] - t[0] * n[2], t[0] * n[1] - t[1] * n[0]};
            for (double fr : {0.02, 0.05, 0.1, 0.2, 0.01, 0.035})
                for (int kk = 0; kk < count; ++kk) // from direction `from` (0 inward, 18 outward) round both sides
                {
                    const int k = from + (kk % 2 ? -1 : 1) * ((kk + 1) / 2);
                    const double an = k * 0.17453292519943295, c = std::cos(an), sn = std::sin(an);
                    const double x = 0.5 * (A[0] + B[0]) + fr * L * (c * n[0] + sn * w[0]), y = 0.5 * (A[1] + B[1]) + fr * L * (c * n[1] + sn * w[1]),
                                 z = 0.5 * (A[2] + B[2]) + fr * L * (c * n[2] + sn * w[2]);
                    if (dt.addSteiner(x, y, z) < 0 && dt.splitSteiner(x, y, z) < 0) continue;
                    ++r.steiner;
                    if (dt.recoverEdge(a, b) == Delaunay3::Rec::Recovered || dt.hasEdge(a, b))
                    {
                        dt.protectEdge(a, b), ++r.edgeRec;
                        return true;
                    }
                }
            return false;
        };
        for (int pass = 0; pass < 4; ++pass)
            for (auto& [a, b] : missE)
            {
                if (dt.hasEdge(a, b)) continue;
                if (pass > 0 && dt.recoverEdge(a, b) == Delaunay3::Rec::Recovered) // the points placed for others may suffice
                {
                    dt.protectEdge(a, b), ++r.edgeRec;
                    continue;
                }
                auto it = inward.find(k2(a, b));
                if (it == inward.end()) continue;
                const double *A = &in.xyz[std::size_t(3 * a)], *B = &in.xyz[std::size_t(3 * b)];
                const double L = std::sqrt((B[0] - A[0]) * (B[0] - A[0]) + (B[1] - A[1]) * (B[1] - A[1]) + (B[2] - A[2]) * (B[2] - A[2]));
                auto d = it->second;
                const double dl = std::sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
                if (dl <= 0 || L <= 0) continue;
                // beside the midpoint first, then beside the thirds and closer in (a point that leaves the ring
                // polygon around a crossing edge without a separating triangulation is followed by another one)
                static const double cand[][2] = {{0.5, 0.25}, {0.5, 0.12}, {0.5, 0.45}, {0.33, 0.2}, {0.67, 0.2}, {0.5, 0.06}, {0.25, 0.1}, {0.75, 0.1},
                                                 {0.5, 0.03}, {0.5, 0.015}, {0.4, 0.04}, {0.6, 0.04}, {0.5, 0.008}, {0.3, 0.02}, {0.7, 0.02}};
                // a point closer than 0.06 L to the surface stays (pinned) and makes a sliver of a dual cell next to the
                // wall (swc_rr, enjektor_akis: invalid cells); the strategies below place better ones
                static const double candMin = [] {
                    const char* e = std::getenv("MIMESH_TET_ADAY_MIN");
                    return e ? std::atof(e) : 0.06;
                }();
                for (auto& [along, frac] : cand)
                {
                    if (frac < candMin) continue;
                    const double x = A[0] + (B[0] - A[0]) * along + d[0] / dl * frac * L, y = A[1] + (B[1] - A[1]) * along + d[1] / dl * frac * L,
                                 z = A[2] + (B[2] - A[2]) * along + d[2] / dl * frac * L;
                    if (dt.addSteiner(x, y, z) < 0 && (pass < 2 || dt.splitSteiner(x, y, z) < 0)) continue;
                    ++r.steiner;
                    if (dt.recoverEdge(a, b) == Delaunay3::Rec::Recovered || dt.hasEdge(a, b))
                    {
                        dt.protectEdge(a, b), ++r.edgeRec;
                        break;
                    }
                }
            }
        // what is still missing is tried strategy by strategy on a copy of the triangulation, kept only if the edge
        // and its input triangles all come out (points on both sides of the surface make edges that cross its
        // triangles, so a failed strategy must not leave its points behind)
        auto tryFace = [&](std::size_t t) -> bool {
            const int a = in.tri[3 * t], b = in.tri[3 * t + 1], c = in.tri[3 * t + 2];
            if (dt.hasFace(a, b, c)) return dt.protectFace(a, b, c), true;
            if (!dt.hasEdge(a, b) || !dt.hasEdge(b, c) || !dt.hasEdge(c, a)) return false;
            if (dt.recoverFace(a, b, c) == Delaunay3::Rec::Recovered) return dt.protectFace(a, b, c), ++r.faceRec, true;
            return false;
        };
        // points off a triangle's centroid on one side (1 inward, -1 outward) until it is a face
        auto pokeFace = [&](std::size_t t, double side) -> bool {
            const int a = in.tri[3 * t], b = in.tri[3 * t + 1], c = in.tri[3 * t + 2];
            if (!dt.hasEdge(a, b) || !dt.hasEdge(b, c) || !dt.hasEdge(c, a)) return false;
            const double *A = &in.xyz[std::size_t(3 * a)], *B = &in.xyz[std::size_t(3 * b)], *C = &in.xyz[std::size_t(3 * c)];
            const double u[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]}, w[3] = {C[0] - A[0], C[1] - A[1], C[2] - A[2]};
            double n[3] = {u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]};
            const double l = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
            if (l <= 0) return false;
            auto it = outward.find(in.triFace[t]);
            const double sg = ((it == outward.end() || it->second) ? -1.0 : 1.0) * side / l;
            for (double& q : n) q *= sg;
            const double h = std::sqrt(l);
            for (double fr : {0.3, 0.15, 0.07, 0.03, 0.5})
                for (int k = 0; k < 4; ++k) // the centroid, then a little towards each vertex
                {
                    const double* V = k == 1 ? A : k == 2 ? B : C;
                    const double g = k == 0 ? 0.0 : 0.25;
                    double x[3];
                    for (int q = 0; q < 3; ++q)
                    {
                        const double m = (A[q] + B[q] + C[q]) / 3;
                        x[q] = m + g * (V[q] - m) + fr * h * n[q];
                    }
                    if (dt.addSteiner(x[0], x[1], x[2]) < 0 && dt.splitSteiner(x[0], x[1], x[2]) < 0) continue;
                    ++r.steiner;
                    if (tryFace(t)) return true;
                }
            return false;
        };
        std::unordered_map<std::uint64_t, std::vector<std::size_t>> edgeTris;
        {
            std::unordered_set<std::uint64_t> left;
            for (auto& [a, b] : missE)
                if (!dt.hasEdge(a, b)) left.insert(k2(a, b));
            if (!left.empty())
                for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
                    for (int k = 0; k < 3; ++k)
                    {
                        const std::uint64_t e = k2(in.tri[3 * t + std::size_t(k)], in.tri[3 * t + std::size_t((k + 1) % 3)]);
                        if (left.count(e)) edgeTris[e].push_back(t);
                    }
        }
        for (auto& [a, b] : missE)
        {
            if (dt.hasEdge(a, b)) continue;
            if (dt.recoverEdge(a, b) == Delaunay3::Rec::Recovered)
            {
                dt.protectEdge(a, b), ++r.edgeRec;
                continue;
            }
            auto it = inward.find(k2(a, b));
            if (it == inward.end()) continue;
            const auto& tris = edgeTris[k2(a, b)];
            static const int strat[][2] = {{0, 17}, {18, 17}, {0, 36}};
            bool done = false;
            for (auto& [from, count] : strat)
            {
                dt.checkpoint();
                const ConformityReport rs = r;
                bool ok = ringEdge(a, b, it->second, from, count);
                for (std::size_t t : tris)
                    ok = ok && (tryFace(t) || pokeFace(t, from == 18 ? -1.0 : 1.0));
                if (ok) { dt.commit(), done = true; break; }
                dt.rollback(), r = rs;
            }
            // a flat triangle on the edge or another surface close to it (a narrow face, a small step): one point beside
            // the edge is not enough. First the conforming way (points on the edge and its triangles, parted off the
            // surface): the edge with its triangles and their other missing edges
            auto tryConforming = [&] {
                std::vector<std::pair<int, int>> LE{{a, b}};
                std::vector<std::size_t> LT;
                for (std::size_t t : tris)
                    for (int k = 0; k < 3; ++k)
                    {
                        const int p = in.tri[3 * t + std::size_t(k)], q = in.tri[3 * t + std::size_t((k + 1) % 3)];
                        if (k2(p, q) != k2(a, b) && !dt.hasEdge(p, q) && edgeTris.count(k2(p, q))) LE.push_back({p, q});
                    }
                for (auto& e : LE)
                {
                    auto et = edgeTris.find(k2(e.first, e.second));
                    if (et == edgeTris.end()) continue;
                    for (std::size_t t : et->second)
                        if (!dt.hasFace(in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]) && std::find(LT.begin(), LT.end(), t) == LT.end()) LT.push_back(t);
                }
                return conforming(LE, LT);
            };
            if (!done && !oldRecovery && early) done = tryConforming();
            // A row of points along the whole edge, closer to it than the nearest other input
            // point, in a fan of directions around the inward one
            if (!done)
            {
                const double *A = &in.xyz[std::size_t(3 * a)], *B = &in.xyz[std::size_t(3 * b)];
                double ab[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]};
                const double L2 = ab[0] * ab[0] + ab[1] * ab[1] + ab[2] * ab[2], L = std::sqrt(L2);
                double gap = L; // nearest other input point to the segment
                for (std::size_t p = 0; p < in.numPoints(); ++p)
                {
                    if (int(p) == a || int(p) == b) continue;
                    const double* P = &in.xyz[3 * p];
                    double tt = ((P[0] - A[0]) * ab[0] + (P[1] - A[1]) * ab[1] + (P[2] - A[2]) * ab[2]) / L2;
                    tt = std::max(0.0, std::min(1.0, tt));
                    double d2 = 0;
                    for (int q = 0; q < 3; ++q) d2 += (A[q] + tt * ab[q] - P[q]) * (A[q] + tt * ab[q] - P[q]);
                    gap = std::min(gap, std::sqrt(d2));
                }
                double t[3] = {ab[0] / L, ab[1] / L, ab[2] / L}, n[3] = {it->second[0], it->second[1], it->second[2]};
                const double tn = t[0] * n[0] + t[1] * n[1] + t[2] * n[2];
                for (int q = 0; q < 3; ++q) n[q] -= tn * t[q];
                const double nl = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
                if (nl > 1e-12 && gap > 0)
                {
                    for (double& q : n) q /= nl;
                    const double w[3] = {t[1] * n[2] - t[2] * n[1], t[2] * n[0] - t[0] * n[2], t[0] * n[1] - t[1] * n[0]};
                    for (double off : {0.4, 0.2, 0.6, 0.1})
                        for (int an : {12, 9, -9, 0, 3, -3, 6, -6, 1, -1, 2, -2, 4, -4, 5, -5}) // 15-degree steps; outward (12) first: points outside are dropped with the outside tets
                            for (double spacing : {1.0, 0.5, 2.0})
                            {
                                if (done) break;
                                const int k = std::max(2, std::min(256, int(std::ceil(L / (spacing * gap)))));
                                const double c = std::cos(an * 0.2617993877991494), sn = std::sin(an * 0.2617993877991494);
                                dt.checkpoint();
                                const ConformityReport rs = r;
                                for (int i = 0; i < k; ++i)
                                {
                                    const double al = (i + 0.5) / k;
                                    double x[3];
                                    for (int q = 0; q < 3; ++q) x[q] = A[q] + al * ab[q] + off * gap * (c * n[q] + sn * w[q]);
                                    if (dt.addSteiner(x[0], x[1], x[2]) >= 0 || dt.splitSteiner(x[0], x[1], x[2]) >= 0) ++r.steiner;
                                }
                                bool ok = dt.hasEdge(a, b) || dt.recoverEdge(a, b) == Delaunay3::Rec::Recovered;
                                if (ok) dt.protectEdge(a, b), ++r.edgeRec;
                                for (std::size_t tr : tris)
                                    ok = ok && (tryFace(tr) || pokeFace(tr, 1.0));
                                if (ok) { dt.commit(), done = true; break; }
                                dt.rollback(), r = rs;
                            }
                }
            }
        }
        // triangles whose three edges exist but which the flips cannot make a face
        for (std::size_t t : missT)
        {
            if (tryFace(t)) continue;
            for (double side : {1.0, -1.0})
            {
                dt.checkpoint();
                const ConformityReport rs = r;
                if (pokeFace(t, side)) { dt.commit(); break; }
                dt.rollback(), r = rs;
            }
        }
    }
    hp("kurtarma");
    // final check over all edges and triangles from one pass over the tets. (hasEdge / hasFace per input edge walk the
    // star of a vertex; a far-field vertex of a boundary-only mesh sees a large part of a fine wall, and one query per
    // edge of such a star is quadratic: 70 s of the 35-layer aircraft)
    auto rescan = [&](bool faces) {
        std::fill(eHas.begin(), eHas.end(), char(0));
        scanEdges();
        if (!faces) return;
        std::fill(tHas.begin(), tHas.end(), char(0));
        scanFaces();
    };
    rescan(false);
    std::vector<std::pair<int, int>> lostE;
    for (auto& [a, b] : edges)
        if (!hasE(a, b) && !dt.hasEdge(a, b))
        {
            const auto res = dt.recoverEdge(a, b);
            if (res == Delaunay3::Rec::Recovered) dt.protectEdge(a, b), ++r.edgeRec;
            // last resort, only where the edge is otherwise lost (meshes that recover without it stay the same)
            else if (res == Delaunay3::Rec::Stuck && dt.recoverEdgeOverHull(a, b) == Delaunay3::Rec::Recovered) dt.protectEdge(a, b), ++r.edgeRec, ++r.hullFlips;
            else if (!oldRecovery) lostE.push_back({a, b});
            else (res == Delaunay3::Rec::Collinear ? r.edgeCol : r.edgeStuck)++;
        }
    // what every strategy above left (the run would end with "sinir kurtarilamadi"): the input edges that exist are
    // protected first (one found present along the way is not, and a flip for another edge can take it away again)
    if (!lostE.empty())
    {
        rescan(false);
        for (auto& [a, b] : edges)
            if (hasE(a, b)) dt.protectEdge(a, b);
        for (auto& [a, b] : lostE)
        {
            if (dt.hasEdge(a, b)) { dt.protectEdge(a, b); continue; }
            auto res = dt.recoverEdge(a, b);
            if (res == Delaunay3::Rec::Stuck && dt.recoverEdgeOverHullWalk(a, b) == Delaunay3::Rec::Recovered) res = Delaunay3::Rec::Recovered, ++r.hullFlips;
            if (res == Delaunay3::Rec::Recovered) dt.protectEdge(a, b), ++r.edgeRec;
        }
    }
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
    if (!oldRecovery)
    {
        std::vector<std::pair<int, int>> LE;
        std::vector<std::size_t> LT;
        for (auto& e : lostE)
            if (!dt.hasEdge(e.first, e.second)) LE.push_back(e);
        for (std::size_t t : missT)
            if (!dt.hasFace(in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2])) LT.push_back(t);
        if (!LE.empty() || !LT.empty())
        {
            lastNeeded = true;
            // (the input edges and triangles that exist must stay while the others are worked on)
            rescan(true);
            for (auto& [a, b] : edges)
                if (hasE(a, b)) dt.protectEdge(a, b);
            for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
                if (hasT(t)) dt.protectFace(in.tri[3 * t], in.tri[3 * t + 1], in.tri[3 * t + 2]);
            conforming(LE, LT);
        }
        for (auto& [a, b] : lostE)
            if (!dt.hasEdge(a, b)) (dt.recoverEdge(a, b) == Delaunay3::Rec::Collinear ? r.edgeCol : r.edgeStuck)++;
    }
    // the recovery points that left poor tets and are not needed any more (the rows of points of a hard edge above
    // all: they hold flat tets) leave again. Only where the last resort was needed (or with ..._ERKEN), so that the
    // other meshes stay as they were; MIMESH_TET_STEINER_SADELESTIR=0: never, =1: always
    const char* simplify = std::getenv("MIMESH_TET_STEINER_SADELESTIR");
    if (!oldRecovery && recover && !(simplify && simplify[0] == '0') && (early || lastNeeded || !lostE.empty() || (simplify && simplify[0] == '1')))
        for (int pass = 0; pass < 4; ++pass)
        {
            std::size_t now = 0;
            const std::vector<int> live = dt.liveFrom(int(in.numPoints()));
            if (hz && pass == 0) std::fprintf(stderr, "    [sinir] sadelestirme: %zu kurtarma noktasi, tetli %zu\n", dt.numAllPoints() - in.numPoints(), live.size());
            for (int v : live) now += dt.collapseInner(v, 0.1);
            r.steinerRemoved += now;
            if (!now) break;
        }
    std::fill(tHas.begin(), tHas.end(), char(0));
    scanFaces();
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
    {
        const int a = in.tri[3 * t], b = in.tri[3 * t + 1], c = in.tri[3 * t + 2];
        if (hasT(t)) continue;
        if (dt.hasEdge(a, b) && dt.hasEdge(b, c) && dt.hasEdge(c, a) && dt.recoverFace(a, b, c) == Delaunay3::Rec::Collinear) ++r.faceCol;
        else ++r.faceStuck;
    }
    r.flips = dt.flipStats().flips23 + dt.flipStats().flips32, r.undone = dt.flipStats().undone;
    hp("son_tarama");
    r.structureAfter = dt.valid(&r.why);
    hp("gecerlilik2");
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
    if (r.lastResortEdges + r.lastResortFaces > 0)
        std::fprintf(stderr, "[MIMESH-TET] %s son care (uyumlu kurtarma): %zu kenar, %zu ucgen, %zu yuzey noktasi ayrildi; duvar duzlemi kenar cevirme %zu\n", model, r.lastResortEdges,
                     r.lastResortFaces, r.lastResortPoints, r.hullFlips);
    if (r.steinerRemoved > 0) std::fprintf(stderr, "[MIMESH-TET] %s kurtarma noktasi sadelestirme: kotu tetli %zu ic nokta komsusuna birlestirildi\n", model, r.steinerRemoved);
    if (!r.worstFaces.empty())
    {
        std::fprintf(stderr, "[MIMESH-TET] en cok eksik ucgenli yuzler:");
        for (int f : r.worstFaces) std::fprintf(stderr, " %d", f);
        std::fprintf(stderr, "\n");
    }
}

}} // namespace pm::mimesh
