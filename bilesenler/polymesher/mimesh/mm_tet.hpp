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
#include <cstdlib>
#include <limits>
#include <random>
#include <set>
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
    bool isProtectedFace(int a, int b, int c) const { return cFace_.count(tkey(a, b, c)) > 0; }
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
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), x) < 0)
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
    // the same, its walk starting at tet 'hint' (a tet near the point)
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
    void sortTetsSpatially(int threads)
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
                if (pred::orient3d(P(v[F[i][0]]), P(v[F[i][1]]), P(v[F[i][2]]), p) < 0)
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
                    if (pred::orient3d(P(a), P(b), P(cc), p) > 0) bnd.push_back({a, b, cc, u});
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
};

inline ConformityReport harvestConformity(const TetInput& in, Delaunay3& dt, bool checkDelaunay, bool recover)
{
    const bool hz = std::getenv("MIMESH_TET_ZAMAN") != nullptr;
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
            // the edge is not enough. A row of points along the whole edge, closer to it than the nearest other input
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
    // final check over all edges and triangles from one pass over the tets
    std::fill(eHas.begin(), eHas.end(), char(0)), std::fill(tHas.begin(), tHas.end(), char(0));
    scanEdges();
    for (auto& [a, b] : edges)
        if (!hasE(a, b) && !dt.hasEdge(a, b))
        {
            const auto res = dt.recoverEdge(a, b);
            if (res == Delaunay3::Rec::Recovered) dt.protectEdge(a, b), ++r.edgeRec;
            // last resort, only where the edge is otherwise lost (meshes that recover without it stay the same)
            else if (res == Delaunay3::Rec::Stuck && dt.recoverEdgeOverHull(a, b) == Delaunay3::Rec::Recovered) dt.protectEdge(a, b), ++r.edgeRec, ++r.hullFlips;
            else (res == Delaunay3::Rec::Collinear ? r.edgeCol : r.edgeStuck)++;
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
    if (!r.worstFaces.empty())
    {
        std::fprintf(stderr, "[MIMESH-TET] en cok eksik ucgenli yuzler:");
        for (int f : r.worstFaces) std::fprintf(stderr, " %d", f);
        std::fprintf(stderr, "\n");
    }
}

}} // namespace pm::mimesh
