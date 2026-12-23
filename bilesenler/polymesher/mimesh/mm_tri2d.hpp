// mimesh/mm_tri2d.hpp - MiMesh 2B ucgen ag ureticisi (parametre duzleminde, metrik tabanli) - MiMesh Faz 2
//
// Lisans: bagimsiz yazildi (Gmsh / Triangle / CGAL kodu kullanilmadi). Yontemler yayimlanmis genel tekniklerdir:
//   - Bowyer-Watson Delaunay ekleme (Bowyer 1981, Watson 1981), anizotrop metrikte bosluk (cavity) testi
//     (George & Borouchaki, "Delaunay Triangulation and Meshing", 1998),
//   - sinir kenarlarinin kenar cevirmeyle geri kazanilmasi (Sloan 1993),
//   - cepheden ilerleyen Delaunay nokta yerlestirme (Rebay 1993, J. Comput. Phys. 106),
//   - kenar cevirme + Laplace duzgunlestirme,
//   - yon ve cevrel cember testleri tam isaretli predikatlarla (mm_predicates.hpp, Shewchuk 1997 yontemi).
//
// Girdi: parametre duzleminde (u, v) kapali sinir donguleri (her dongu nokta dizisi; dis dongu ve delikler, yon onemsiz)
// ve her noktada bir metrik M(u, v) (2x2 simetrik pozitif tanimli; birim uzunluk = istenen ag boyu). Cikti: ucgenler
// (u, v duzleminde saat yonunun tersine), sinir noktalari girdideki sirayla once, ic noktalar sonra.
// Sinir noktalarina dokunulmaz, sinira yeni nokta eklenmez (komsu yuzlerin egri aglari ortaktir).
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <limits>
#include <queue>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

#include "mm_predicates.hpp"

namespace pm::mimesh::tri2d
{
struct V2
{
    double u = 0, v = 0;
};
struct Metric // [a b; b c]
{
    double a = 1, b = 0, c = 1;
};

struct Options
{
    bool sizeMean = true;        // triangle size = mean of the vertex sizes (avgSize), not the mean of their metrics
    double acceptRadius = 0.70;  // ucgen kabul: metrikte cevrel yaricap <= bu (eskenar, kenar 1: 0.577); 0.70 ile
                                 // ortalama kenar boyu istenen boya ~%1 yakin (Gmsh ile ayni ucgen sayisi, accept modelleri)
    double minPointDist = 0.55;  // yeni nokta mevcut bir noktaya metrikte bundan yakinsa eklenmez
    int smoothIters = 4;         // duzgunlestirme + cevirme turlari
    double rescueQuality = 0.4;  // cepheden sonra bu kaliteden kotu ucgene agirlik merkezinden nokta denenir
    std::size_t maxPoints = 4000000;
};

struct Result
{
    std::vector<V2> pts;                   // [0, nBoundary) girdideki sinir noktalari, sonra ic noktalar
    std::vector<std::array<int, 3>> tris;  // saat yonunun tersine (u, v)
    std::size_t nBoundary = 0;
    std::string error;                     // bos degilse basarisiz
};

namespace detail
{
// exact sign (mm_predicates.hpp): > 0 counter-clockwise
inline double orient(const V2& a, const V2& b, const V2& c)
{
    // Exactly collinear points are the common case that the predicate's filter cannot decide (boundary points on a
    // u = const / v = const line of the parameter plane) and its exact path is slow. Proven here without it: the
    // differences are exact (Two-Sum error 0) and the two products are equal (both zero by a zero factor, or the same
    // Two-Product pair) -> the determinant is exactly 0, the value the exact path returns. Anything else: the predicate.
    const double adx = a.u - c.u, ady = a.v - c.v, bdx = b.u - c.u, bdy = b.v - c.v;
    const double l = adx * bdy, r = ady * bdx;
    if (l == r)
    {
        double x, e0, e1, e2, e3;
        pred::detail::twoSum(a.u, -c.u, x, e0), pred::detail::twoSum(a.v, -c.v, x, e1);
        pred::detail::twoSum(b.u, -c.u, x, e2), pred::detail::twoSum(b.v, -c.v, x, e3);
        if (e0 == 0 && e1 == 0 && e2 == 0 && e3 == 0)
        {
            if ((adx == 0 || bdy == 0) && (ady == 0 || bdx == 0)) return 0.0;
            if (std::abs(l) > 1e-250 && std::abs(l) < 1e250) // Two-Product exact (no underflow / overflow)
            {
                double lx, ly, rx, ry;
                pred::detail::twoProd(adx, bdy, lx, ly), pred::detail::twoProd(ady, bdx, rx, ry);
                if (lx == rx && ly == ry) return 0.0;
            }
        }
    }
    const double A[2] = {a.u, a.v}, B[2] = {b.u, b.v}, C[2] = {c.u, c.v};
    return pred::orient2d(A, B, C);
}

// Cholesky-like map of the metric: x -> L x with |L x|^2 = x^T M x
struct Map
{
    double l11, l12, l22; // L = [l11 l12; 0 l22]
    explicit Map(const Metric& m)
    {
        const double a = std::max(m.a, 1e-300);
        l11 = std::sqrt(a);
        l12 = m.b / l11;
        l22 = std::sqrt(std::max(m.c - l12 * l12, 1e-300 * a));
    }
    V2 to(double du, double dv) const { return {l11 * du + l12 * dv, l22 * dv}; }
    V2 from(double x, double y) const
    {
        const double dv = y / l22;
        return {(x - l12 * dv) / l11, dv};
    }
};

inline double len2(const Metric& m, double du, double dv) { return m.a * du * du + 2 * m.b * du * dv + m.c * dv * dv; }
inline Metric avg(const Metric& x, const Metric& y, const Metric& z) { return {(x.a + y.a + z.a) / 3, (x.b + y.b + z.b) / 3, (x.c + y.c + z.c) / 3}; }
// mean of the sizes, not of the metrics: the mean of M = F / h^2 is dominated by the smallest h (one vertex at h / 7
// makes the triangle's size ~h / 4); here the shapes (unit determinant) and the lengths det^-1/4 are averaged apart,
// so the size varies linearly between the vertices as with Gmsh's interpolated mesh sizes
inline Metric avgSize(const Metric& x, const Metric& y, const Metric& z)
{
    const Metric* m[3] = {&x, &y, &z};
    double a = 0, b = 0, c = 0, s = 0;
    for (const Metric* q : m)
    {
        const double d = std::sqrt(std::max(q->a * q->c - q->b * q->b, 1e-300));
        a += q->a / d, b += q->b / d, c += q->c / d, s += 1 / std::sqrt(d);
    }
    const double dn = std::sqrt(std::max(a * c - b * b, 1e-300)), sm = s / 3, k = 1 / (dn * sm * sm);
    return {a * k, b * k, c * k};
}

// circumcentre of (a, b, c) after the map; returns radius^2 and the centre in uv
inline bool circum(const Map& L, const V2& a, const V2& b, const V2& c, V2& centre, double& r2)
{
    const V2 B = L.to(b.u - a.u, b.v - a.v), C = L.to(c.u - a.u, c.v - a.v);
    const double d = 2 * (B.u * C.v - B.v * C.u);
    if (std::abs(d) < 1e-300) return false;
    const double b2 = B.u * B.u + B.v * B.v, c2 = C.u * C.u + C.v * C.v;
    const double x = (C.v * b2 - B.v * c2) / d, y = (B.u * c2 - C.u * b2) / d;
    r2 = x * x + y * y;
    const V2 off = L.from(x, y);
    centre = {a.u + off.u, a.v + off.v};
    return true;
}

// shape quality 4 sqrt(3) A / sum l^2 in the metric (1 = equilateral, 0 = flat; negative = inverted)
inline double quality(const Metric& m, const V2& a, const V2& b, const V2& c)
{
    const Map L(m);
    const V2 B = L.to(b.u - a.u, b.v - a.v), C = L.to(c.u - a.u, c.v - a.v);
    const double A2 = B.u * C.v - B.v * C.u; // 2 * area
    const double s = B.u * B.u + B.v * B.v + C.u * C.u + C.v * C.v + (C.u - B.u) * (C.u - B.u) + (C.v - B.v) * (C.v - B.v);
    return s > 0 ? 2 * std::sqrt(3.0) * A2 / s : 0;
}
} // namespace detail

class Mesher
{
  public:
    using MetricFn = std::function<Metric(double u, double v)>;

    Result run(const std::vector<std::vector<V2>>& loops, const MetricFn& metric, const Options& opt = {})
    {
        R_ = Result{};
        metric_ = metric;
        opt_ = opt;
        chg_.clear(), tChk_.clear(), pTry_.clear(), clock_ = 1;
        {
            static const bool off = [] { const char* e = std::getenv("MIMESH_TRI2D_ATLAMA"); return e && e[0] == '0'; }();
            skipOn_ = !off;
        }
        try
        {
            build(loops);
            refine();
            rescue();
            for (int it = 0; it < opt_.smoothIters; ++it)
            {
                flipAll();
                smooth();
            }
            flipAll();
            collect();
        }
        catch (const std::exception& e)
        {
            R_.tris.clear();
            R_.error = e.what();
        }
        return R_;
    }

  private:
    struct Tri
    {
        std::array<int, 3> v{};   // ccw
        std::array<int, 3> n{{-1, -1, -1}}; // neighbour opposite v[i]
        std::array<char, 3> c{};  // edge opposite v[i] is a constraint (boundary)
        bool dead = false;
        bool accepted = false;
        double r = 0;             // circumradius in the metric
        int stamp = 0;
    };

    Result R_;
    MetricFn metric_;
    Options opt_;
    std::vector<V2> P_;
    std::vector<Metric> M_;
    std::vector<int> pTri_; // a triangle using the point
    std::vector<Tri> T_;
    std::vector<int> free_;
    int nSuper_ = 0;        // super triangle points: indices nB .. nB+2
    // Tekrar atlama (flipAll / smooth): sonucu onceden bilinen denemeler yeniden hesaplanmaz, ag bit bit ayni kalir.
    // chg_[p]: p noktasinin konumu / metrigi ya da bir ucgeni en son degistiginde saat; tChk_[t]: t ucgeninin butun
    // kenarlari en son "cevirme yok" bulundugunda saat; pTry_[p]: p'nin duzgunlestirmesi en son reddedildiginde saat.
    // Bir denemenin sonucu yalniz ilgili noktalarin P_ / M_ degerlerine ve yildizin ucgenlerine baglidir (metrik
    // konumun saf islevi); hicbiri o zamandan beri degismediyse sonuc aynidir (yine ret).  0 = hic denenmedi.
    std::vector<std::uint64_t> chg_, tChk_, pTry_;
    std::uint64_t clock_ = 1;
    bool skipOn_ = true;    // MIMESH_TRI2D_ATLAMA=0: atlama kapali (karsilastirma icin)
    void touch(int p)
    {
        if (std::size_t(p) < chg_.size()) chg_[std::size_t(p)] = ++clock_;
    }
    void syncStamps()
    {
        if (chg_.size() < P_.size()) chg_.resize(P_.size(), ++clock_);
        if (pTry_.size() < P_.size()) pTry_.resize(P_.size(), 0);
        if (tChk_.size() < T_.size()) tChk_.resize(T_.size(), 0);
    }
    std::size_t nB_ = 0;
    double scaleU_ = 1, scaleV_ = 1;

    // ---------------------------------------------------------------- basic topology
    int newTri(int a, int b, int c)
    {
        int t;
        if (!free_.empty()) t = free_.back(), free_.pop_back(), T_[t] = Tri{};
        else t = int(T_.size()), T_.emplace_back();
        T_[t].v = {a, b, c};
        pTri_[a] = pTri_[b] = pTri_[c] = t;
        if (std::size_t(t) < tChk_.size()) tChk_[std::size_t(t)] = 0;
        touch(a), touch(b), touch(c);
        return t;
    }
    void kill(int t)
    {
        T_[t].dead = true;
        free_.push_back(t);
    }
    int edgeIndex(int t, int a, int b) const // index i of the edge (a, b) in t (edge opposite v[i])
    {
        for (int i = 0; i < 3; ++i)
        {
            const int x = T_[t].v[(i + 1) % 3], y = T_[t].v[(i + 2) % 3];
            if ((x == a && y == b) || (x == b && y == a)) return i;
        }
        return -1;
    }
    void link(int t, int i, int s)
    {
        T_[t].n[i] = s;
        if (s >= 0)
        {
            const int a = T_[t].v[(i + 1) % 3], b = T_[t].v[(i + 2) % 3];
            const int j = edgeIndex(s, a, b);
            if (j < 0) throw std::runtime_error("tri2d: komsuluk tutarsiz");
            T_[s].n[j] = t;
            T_[s].c[j] = T_[t].c[i];
        }
    }

    Metric metricAt(const V2& p) const { return metric_(p.u, p.v); }
    Metric triMetric(int t) const
    {
        const auto& v = T_[t].v;
        return opt_.sizeMean ? detail::avgSize(M_[v[0]], M_[v[1]], M_[v[2]]) : detail::avg(M_[v[0]], M_[v[1]], M_[v[2]]);
    }
    int addPoint(const V2& p) { return addPoint(p, metricAt(p)); }
    int addPoint(const V2& p, const Metric& m) // m: the metric at p, already evaluated
    {
        P_.push_back(p);
        M_.push_back(m);
        pTri_.push_back(-1);
        return int(P_.size()) - 1;
    }

    bool isSuper(int p) const { return p >= int(nB_) && p < int(nB_) + 3; }

    // ---------------------------------------------------------------- point location (walk)
    int locate(const V2& p, int start, bool crossConstraints) const
    {
        int t = start;
        unsigned rnd = 12345;
        for (std::size_t step = 0; step < 4 * T_.size() + 100; ++step)
        {
            const Tri& T = T_[t];
            int next = -1;
            const int off = int((rnd = rnd * 1103515245u + 12345u) >> 16) % 3;
            for (int k = 0; k < 3; ++k)
            {
                const int i = (k + off) % 3;
                const V2 &a = P_[T.v[(i + 1) % 3]], &b = P_[T.v[(i + 2) % 3]];
                if (detail::orient(a, b, p) < 0)
                {
                    if (T.n[i] < 0 || (!crossConstraints && T.c[i])) return -1;
                    next = T.n[i];
                    break;
                }
            }
            if (next < 0) return t;
            t = next;
        }
        return -1;
    }

    // ---------------------------------------------------------------- Bowyer-Watson insertion
    // Inserts point p (already in P_) found in triangle t0; cavity by the incircle test in the metric 'm'
    // (useMetricOfPoint) or the global scaling. Returns false (nothing changed) when the cavity is not valid.
    std::vector<int> cav_, cavMark_;
    int cavStamp_ = 0;
    std::vector<int> created_;
    struct BE
    {
        int a, b, out;
        char c;
    };
    std::vector<BE> be_;                 // scratch of insert(): cavity boundary edges
    std::vector<int> keep_, vMark_, vFan_;
    int vStamp_ = 0;

    bool inCircle(int t, int p, const detail::Map& L) const
    {
        // incircle in the metric: points mapped by L around p (p at the origin), exact sign on the mapped points;
        // co-circular is outside (the cavity stays the smallest valid one)
        const auto& v = T_[t].v;
        double X[3][2];
        for (int k = 0; k < 3; ++k)
        {
            const V2 m = L.to(P_[v[k]].u - P_[p].u, P_[v[k]].v - P_[p].v);
            X[k][0] = m.u, X[k][1] = m.v;
        }
        const double O[2] = {0, 0};
        if (pred::orient2d(X[0], X[1], X[2]) <= 0) return true; // flat after mapping: let the cavity take it
        return pred::incircle(X[0], X[1], X[2], O) > 0;
    }

    bool insert(int p, int t0, const detail::Map& L)
    {
        if (cavMark_.size() < T_.size()) cavMark_.resize(T_.size() + 1024, 0);
        ++cavStamp_;
        cav_.clear();
        cav_.push_back(t0);
        cavMark_[t0] = cavStamp_;
        for (std::size_t k = 0; k < cav_.size(); ++k)
        {
            const Tri& T = T_[cav_[k]];
            for (int i = 0; i < 3; ++i)
            {
                const int s = T.n[i];
                if (s < 0 || T.c[i] || cavMark_[s] == cavStamp_) continue;
                if (inCircle(s, p, L)) cavMark_[s] = cavStamp_, cav_.push_back(s);
            }
        }
        // star-shapedness: every boundary edge of the cavity must see p on its left; drop offending triangles
        for (int guard = 0;; ++guard)
        {
            bool changed = false;
            for (std::size_t k = 0; k < cav_.size() && !changed; ++k)
            {
                const int t = cav_[k];
                const Tri& T = T_[t];
                for (int i = 0; i < 3; ++i)
                {
                    const int s = T.n[i];
                    if (s >= 0 && cavMark_[s] == cavStamp_) continue;
                    const V2 &a = P_[T.v[(i + 1) % 3]], &b = P_[T.v[(i + 2) % 3]];
                    const double o = detail::orient(a, b, P_[p]);
                    const double scale = std::abs((b.u - a.u) * scaleU_) + std::abs((b.v - a.v) * scaleV_);
                    if (o * scaleU_ * scaleV_ <= 1e-12 * scale * scale)
                    {
                        if (t == t0) return false;
                        cavMark_[t] = 0;
                        cav_.erase(cav_.begin() + long(k));
                        changed = true;
                        break;
                    }
                }
            }
            if (!changed) break;
            if (guard > 10000) return false;
        }
        // connectivity after removals: keep the part reachable from t0
        {
            ++cavStamp_;
            std::vector<int>& keep = keep_;
            keep.clear(), keep.push_back(t0);
            const int old = cavStamp_ - 1;
            cavMark_[t0] = cavStamp_;
            for (std::size_t k = 0; k < keep.size(); ++k)
            {
                const Tri& T = T_[keep[k]];
                for (int i = 0; i < 3; ++i)
                {
                    const int s = T.n[i];
                    if (s >= 0 && !T.c[i] && cavMark_[s] == old) cavMark_[s] = cavStamp_, keep.push_back(s);
                }
            }
            if (keep.size() != cav_.size()) // a removal disconnected the cavity: re-check star shape on the kept part
            {
                for (int t : keep)
                {
                    const Tri& T = T_[t];
                    for (int i = 0; i < 3; ++i)
                    {
                        const int s = T.n[i];
                        if (s >= 0 && cavMark_[s] == cavStamp_) continue;
                        if (detail::orient(P_[T.v[(i + 1) % 3]], P_[T.v[(i + 2) % 3]], P_[p]) <= 0) return false;
                    }
                }
            }
            cav_.swap(keep);
        }
        // boundary edges of the cavity -> fan
        std::vector<BE>& be = be_;
        be.clear();
        for (int t : cav_)
        {
            const Tri& T = T_[t];
            for (int i = 0; i < 3; ++i)
            {
                const int s = T.n[i];
                if (s >= 0 && cavMark_[s] == cavStamp_) continue;
                be.push_back({T.v[(i + 1) % 3], T.v[(i + 2) % 3], s, T.c[i]});
            }
        }
        // no vertex may be swallowed by the cavity (possible with the anisotropic test): each must lie on its boundary
        // (per point: a stamp for "on the cavity boundary", then the fan triangle that starts at the point)
        if (vMark_.size() < P_.size()) vMark_.resize(P_.size() + 1024, 0), vFan_.resize(P_.size() + 1024, -1);
        {
            ++vStamp_;
            for (auto& e : be) vMark_[e.a] = vStamp_, vMark_[e.b] = vStamp_;
            for (int t : cav_)
                for (int k = 0; k < 3; ++k)
                    if (vMark_[T_[t].v[k]] != vStamp_) return false;
        }
        for (int t : cav_) kill(t);
        created_.clear();
        ++vStamp_; // from here: vMark_[a] == vStamp_ <=> vFan_[a] is the fan triangle (a, b, p) of this insertion
        for (auto& e : be)
        {
            const int t = newTri(e.a, e.b, p); // edge (a, b) is opposite p = v[2]
            T_[t].c[2] = e.c;
            T_[t].n[2] = -1;
            if (e.out >= 0)
            {
                const int j = edgeIndex(e.out, e.a, e.b);
                T_[e.out].n[j] = t;
                T_[t].n[2] = e.out;
            }
            vFan_[e.a] = t, vMark_[e.a] = vStamp_;
            created_.push_back(t);
        }
        for (int t : created_)
        {
            // edge (b, p) opposite a = v[0]: neighbour is the fan triangle starting at b
            const int b = T_[t].v[1];
            if (vMark_[b] != vStamp_) throw std::runtime_error("tri2d: bosluk siniri kapali degil");
            const int nb = vFan_[b];
            T_[t].n[0] = nb;
            T_[nb].n[1] = t; // edge (p, a') opposite b' = v[1] of the next
        }
        if (cavMark_.size() < T_.size()) cavMark_.resize(T_.size() + 1024, 0);
        return true;
    }

    // ---------------------------------------------------------------- initial triangulation of the boundary
    void build(const std::vector<std::vector<V2>>& loops)
    {
        P_.clear(), M_.clear(), pTri_.clear(), T_.clear(), free_.clear();
        double u0 = 1e300, u1 = -1e300, v0 = 1e300, v1 = -1e300;
        std::vector<std::pair<int, int>> segs;
        for (auto& L : loops)
        {
            if (L.size() < 2) throw std::runtime_error("tri2d: dongu 2 noktadan kisa");
            const int base = int(P_.size());
            for (auto& p : L)
            {
                P_.push_back(p), pTri_.push_back(-1);
                u0 = std::min(u0, p.u), u1 = std::max(u1, p.u), v0 = std::min(v0, p.v), v1 = std::max(v1, p.v);
            }
            for (int i = 0; i < int(L.size()); ++i) segs.push_back({base + i, base + (i + 1) % int(L.size())});
        }
        nB_ = P_.size();
        M_.resize(nB_);
        for (std::size_t i = 0; i < nB_; ++i) M_[i] = metricAt(P_[i]);
        // global scaling: mean metric of the boundary points (isotropic part per direction)
        double sa = 0, sc = 0;
        for (std::size_t i = 0; i < nB_; ++i) sa += std::sqrt(M_[i].a), sc += std::sqrt(M_[i].c);
        scaleU_ = std::max(sa / double(nB_), 1e-300), scaleV_ = std::max(sc / double(nB_), 1e-300);
        const Metric G{scaleU_ * scaleU_, 0, scaleV_ * scaleV_};
        const detail::Map LG(G);
        // super triangle
        const double cu = 0.5 * (u0 + u1), cv = 0.5 * (v0 + v1);
        const double du = std::max(u1 - u0, 1e-12 * std::max(1.0, std::abs(cu))), dv = std::max(v1 - v0, 1e-12 * std::max(1.0, std::abs(cv)));
        const double s = 20;
        P_.push_back({cu - s * du, cv - s * dv}), P_.push_back({cu + s * du, cv - s * dv}), P_.push_back({cu, cv + s * dv});
        for (int k = 0; k < 3; ++k) M_.push_back(G), pTri_.push_back(-1);
        newTri(int(nB_), int(nB_) + 1, int(nB_) + 2);
        // boundary points in a spatially coherent random order (BRIO-like: shuffled within grid order)
        std::vector<int> order(nB_);
        for (std::size_t i = 0; i < nB_; ++i) order[i] = int(i);
        std::uint64_t seed = 88172645463325252ull;
        for (std::size_t i = nB_; i > 1; --i)
        {
            seed ^= seed << 13, seed ^= seed >> 7, seed ^= seed << 17;
            std::swap(order[i - 1], order[seed % i]);
        }
        int last = 0;
        for (int p : order)
        {
            int t = locate(P_[p], last, true);
            if (t < 0) t = locateBrute(P_[p]);
            if (t < 0) throw std::runtime_error("tri2d: sinir noktasi yerlestirilemedi");
            // duplicate point?
            for (int k = 0; k < 3; ++k)
            {
                const V2& q = P_[T_[t].v[k]];
                if (q.u == P_[p].u && q.v == P_[p].v) throw std::runtime_error("tri2d: cakisan sinir noktalari");
            }
            if (!insert(p, t, LG)) throw std::runtime_error("tri2d: sinir noktasi eklenemedi");
            last = created_.front();
        }
        // constraints
        for (auto& [a, b] : segs) recover(a, b);
        // classify: parity of constraint crossings from the super triangle
        std::vector<int> par(T_.size(), -1);
        int start = -1;
        for (int t = 0; t < int(T_.size()) && start < 0; ++t)
            if (!T_[t].dead && (isSuper(T_[t].v[0]) || isSuper(T_[t].v[1]) || isSuper(T_[t].v[2]))) start = t;
        std::vector<int> q{start};
        par[start] = 0;
        for (std::size_t k = 0; k < q.size(); ++k)
        {
            const Tri& T = T_[q[k]];
            for (int i = 0; i < 3; ++i)
            {
                const int s = T.n[i];
                if (s < 0 || par[s] >= 0) continue;
                par[s] = par[q[k]] ^ (T.c[i] ? 1 : 0);
                q.push_back(s);
            }
        }
        for (int t = 0; t < int(T_.size()); ++t)
        {
            if (T_[t].dead) continue;
            if (par[t] < 0) throw std::runtime_error("tri2d: ulasilamayan ucgen");
            if (par[t] == 0) kill(t);
        }
        for (int t = 0; t < int(T_.size()); ++t)
        {
            if (T_[t].dead) continue;
            for (int i = 0; i < 3; ++i)
                if (T_[t].n[i] >= 0 && T_[T_[t].n[i]].dead)
                {
                    if (!T_[t].c[i]) throw std::runtime_error("tri2d: sinir disina tasan ucgen (dongu kesisiyor olabilir)");
                    T_[t].n[i] = -1;
                }
            for (int k = 0; k < 3; ++k)
                if (isSuper(T_[t].v[k])) throw std::runtime_error("tri2d: dongu kapali degil");
            for (int k = 0; k < 3; ++k) pTri_[T_[t].v[k]] = t;
        }
        // every boundary segment must be used exactly once by an inside triangle
        for (auto& [a, b] : segs)
        {
            int t = pTri_[a];
            if (t < 0 || T_[t].dead) throw std::runtime_error("tri2d: sinir noktasi agda yok");
        }
    }

    int locateBrute(const V2& p) const
    {
        for (int t = 0; t < int(T_.size()); ++t)
        {
            if (T_[t].dead) continue;
            const auto& v = T_[t].v;
            if (detail::orient(P_[v[0]], P_[v[1]], p) >= 0 && detail::orient(P_[v[1]], P_[v[2]], p) >= 0 && detail::orient(P_[v[2]], P_[v[0]], p) >= 0) return t;
        }
        return -1;
    }

    // triangles around point a (needs pTri_ valid)
    void star(int a, std::vector<int>& out) const
    {
        out.clear();
        const int t0 = pTri_[a];
        if (t0 < 0) return;
        // rotate one way, then the other if a boundary is hit
        int t = t0;
        for (int guard = 0; guard < 100000; ++guard)
        {
            out.push_back(t);
            const auto& T = T_[t];
            int i = T.v[0] == a ? 0 : T.v[1] == a ? 1 : 2;
            const int nx = T.n[(i + 1) % 3]; // edge (v[i+2], a): opposite v[i+1]
            if (nx < 0) break;
            if (nx == t0) return;
            t = nx;
        }
        t = t0;
        for (int guard = 0; guard < 100000; ++guard)
        {
            const auto& T = T_[t];
            int i = T.v[0] == a ? 0 : T.v[1] == a ? 1 : 2;
            const int nx = T.n[(i + 2) % 3];
            if (nx < 0 || nx == t0) return;
            t = nx;
            out.push_back(t);
        }
    }

    mutable std::vector<int> starTmp_;
    bool hasEdge(int a, int b, int& tOut, int& iOut) const
    {
        std::vector<int>& st = starTmp_;
        star(a, st);
        for (int t : st)
        {
            const int i = edgeIndex(t, a, b);
            if (i >= 0) return tOut = t, iOut = i, true;
        }
        return false;
    }

    void setConstraint(int t, int i)
    {
        T_[t].c[i] = 1;
        const int s = T_[t].n[i];
        if (s >= 0) T_[s].c[edgeIndex(s, T_[t].v[(i + 1) % 3], T_[t].v[(i + 2) % 3])] = 1;
    }

    // flip the edge i of t (with its neighbour); returns false if the quad is not strictly convex
    bool flip(int t, int i, bool force = false)
    {
        const int s = T_[t].n[i];
        if (s < 0) return false;
        const int a = T_[t].v[i], b = T_[t].v[(i + 1) % 3], c = T_[t].v[(i + 2) % 3];
        const int j = edgeIndex(s, b, c);
        const int d = T_[s].v[j];
        if (!force && (detail::orient(P_[a], P_[b], P_[d]) <= 0 || detail::orient(P_[a], P_[d], P_[c]) <= 0)) return false;
        // neighbours
        const int nAB = T_[t].n[(i + 2) % 3], nCA = T_[t].n[(i + 1) % 3];
        const char cAB = T_[t].c[(i + 2) % 3], cCA = T_[t].c[(i + 1) % 3];
        const int kBD = edgeIndex(s, b, d), kDC = edgeIndex(s, d, c);
        const int nBD = T_[s].n[kBD], nDC = T_[s].n[kDC];
        const char cBD = T_[s].c[kBD], cDC = T_[s].c[kDC];
        // t = (a, b, d), s = (a, d, c)
        T_[t].v = {a, b, d};
        T_[s].v = {a, d, c};
        T_[t].n = {nBD, -1, nAB};
        T_[t].c = {cBD, 0, cAB};
        T_[s].n = {nDC, nCA, -1};
        T_[s].c = {cDC, cCA, 0};
        T_[t].n[1] = s, T_[s].n[2] = t;
        auto fix = [&](int nb, int tri, int x, int y) {
            if (nb >= 0) T_[nb].n[edgeIndex(nb, x, y)] = tri;
        };
        fix(nBD, t, b, d), fix(nAB, t, a, b), fix(nDC, s, d, c), fix(nCA, s, c, a);
        pTri_[a] = t, pTri_[b] = t, pTri_[d] = t, pTri_[c] = s;
        touch(a), touch(b), touch(c), touch(d);
        return true;
    }

    static bool segCross(const V2& a, const V2& b, const V2& c, const V2& d) // proper crossing of ab and cd
    {
        const double o1 = detail::orient(a, b, c), o2 = detail::orient(a, b, d), o3 = detail::orient(c, d, a), o4 = detail::orient(c, d, b);
        return ((o1 > 0 && o2 < 0) || (o1 < 0 && o2 > 0)) && ((o3 > 0 && o4 < 0) || (o3 < 0 && o4 > 0));
    }

    void recover(int a, int b)
    {
        int t, i;
        if (hasEdge(a, b, t, i)) return setConstraint(t, i);
        for (int round = 0; round < 1000; ++round)
        {
            // edges crossing ab (as point pairs: flips renumber the triangles)
            std::vector<std::pair<int, int>> cross;
            for (int x = 0; x < int(T_.size()); ++x)
            {
                if (T_[x].dead) continue;
                for (int k = 0; k < 3; ++k)
                {
                    const int p = T_[x].v[(k + 1) % 3], q = T_[x].v[(k + 2) % 3];
                    if (p > q || T_[x].n[k] < 0) continue; // each interior edge once
                    if (p == a || p == b || q == a || q == b) continue;
                    if (segCross(P_[a], P_[b], P_[p], P_[q])) cross.push_back({p, q});
                }
            }
            if (cross.empty()) break;
            bool any = false;
            for (auto& [p, q] : cross)
            {
                int x, kk;
                if (!hasEdge(p, q, x, kk) || !segCross(P_[a], P_[b], P_[p], P_[q])) continue;
                if (T_[x].c[kk])
                {
                    char msg[256];
                    std::snprintf(msg, sizeof msg, "tri2d: sinir kenarlari kesisiyor ((%.6g, %.6g)-(%.6g, %.6g) ile (%.6g, %.6g)-(%.6g, %.6g))", P_[a].u, P_[a].v, P_[b].u, P_[b].v,
                                  P_[p].u, P_[p].v, P_[q].u, P_[q].v);
                    throw std::runtime_error(msg);
                }
                any |= flip(x, kk);
            }
            if (!any) throw std::runtime_error("tri2d: sinir kenari geri kazanilamadi");
            if (hasEdge(a, b, t, i)) return setConstraint(t, i);
        }
        if (hasEdge(a, b, t, i)) return setConstraint(t, i);
        throw std::runtime_error("tri2d: sinir kenari geri kazanilamadi");
    }

    // ---------------------------------------------------------------- refinement (frontal Delaunay)
    double radius(int t) const
    {
        const auto& v = T_[t].v;
        const detail::Map L(triMetric(t));
        V2 c;
        double r2;
        if (!detail::circum(L, P_[v[0]], P_[v[1]], P_[v[2]], c, r2)) return 1e300;
        return std::sqrt(r2);
    }

    bool onFront(int t, int& edge) const
    {
        const Tri& T = T_[t];
        double best = -1;
        edge = -1;
        for (int i = 0; i < 3; ++i)
        {
            const int s = T.n[i];
            if (s >= 0 && !T_[s].accepted && !T.c[i]) continue;
            const V2 &a = P_[T.v[(i + 1) % 3]], &b = P_[T.v[(i + 2) % 3]];
            const Metric m = opt_.sizeMean ? detail::avgSize(M_[T.v[(i + 1) % 3]], M_[T.v[(i + 2) % 3]], M_[T.v[(i + 1) % 3]])
                                           : detail::avg(M_[T.v[(i + 1) % 3]], M_[T.v[(i + 2) % 3]], M_[T.v[(i + 1) % 3]]);
            const double l = detail::len2(m, b.u - a.u, b.v - a.v);
            if (l > best) best = l, edge = i;
        }
        return edge >= 0;
    }

    void refine()
    {
        using QE = std::pair<double, std::pair<int, int>>; // radius, (tri, stamp)
        std::priority_queue<QE> pq;
        int stamp = 0;
        auto evalTri = [&](int t) {
            T_[t].r = radius(t);
            T_[t].accepted = T_[t].r <= opt_.acceptRadius;
            T_[t].stamp = ++stamp;
        };
        auto push = [&](int t) {
            int e;
            if (!T_[t].dead && !T_[t].accepted && onFront(t, e)) pq.push({T_[t].r, {t, T_[t].stamp}});
        };
        for (int t = 0; t < int(T_.size()); ++t)
            if (!T_[t].dead) evalTri(t);
        for (int t = 0; t < int(T_.size()); ++t) push(t);
        std::size_t guard = 0;
        while (!pq.empty())
        {
            if (P_.size() > opt_.maxPoints)
            {
                if (std::getenv("MIMESH_TRI2D_DUMP"))
                    for (std::size_t i = P_.size() - 20; i < P_.size(); ++i) std::fprintf(stderr, "[TRI2D] son nokta %.6g %.6g\n", P_[i].u, P_[i].v);
                throw std::runtime_error("tri2d: nokta siniri asildi");
            }
            if (++guard > 50 * opt_.maxPoints) throw std::runtime_error("tri2d: iyilestirme yakinsamadi");
            auto [r, ts] = pq.top();
            pq.pop();
            const int t = ts.first;
            if (T_[t].dead || T_[t].stamp != ts.second || T_[t].accepted) continue;
            int e;
            if (!onFront(t, e)) continue;
            // new point on the perpendicular bisector of the front edge, inside t
            const Tri& T = T_[t];
            const int ia = T.v[(e + 1) % 3], ib = T.v[(e + 2) % 3], ic = T.v[e];
            const V2 a = P_[ia], b = P_[ib];
            const V2 mid{0.5 * (a.u + b.u), 0.5 * (a.v + b.v)};
            const Metric mm = metricAt(mid);
            const detail::Map L(mm);
            const V2 AB = L.to(b.u - a.u, b.v - a.v);
            const double p = std::hypot(AB.u, AB.v);
            V2 n{-AB.v / p, AB.u / p}; // left of a->b: t is ccw, so c is on the left
            const V2 AC = L.to(P_[ic].u - mid.u, P_[ic].v - mid.v);
            if (n.u * AC.u + n.v * AC.v < 0) n = {-n.u, -n.v};
            V2 cc;
            double r2;
            double q = 1e300;
            if (detail::circum(L, a, b, P_[ic], cc, r2))
            {
                const V2 d = L.to(cc.u - mid.u, cc.v - mid.v);
                q = std::abs(d.u * n.u + d.v * n.v);
            }
            const double rho = std::max(1.0 / std::sqrt(3.0), 0.5 * p);
            const double d = std::min(rho + std::sqrt(std::max(0.0, rho * rho - 0.25 * p * p)), q);
            const V2 off = L.from(n.u * d, n.v * d);
            const V2 x{mid.u + off.u, mid.v + off.v};
            bool ok = false;
            const int at = locate(x, t, false);
            if (at >= 0)
            {
                // too close to an existing point of the containing triangle or its neighbours?
                const Metric mx = metricAt(x);
                bool close = false;
                auto chk = [&](int tri) {
                    for (int k = 0; k < 3 && !close; ++k)
                    {
                        const V2& y = P_[T_[tri].v[k]];
                        close = detail::len2(mx, y.u - x.u, y.v - x.v) < opt_.minPointDist * opt_.minPointDist;
                    }
                };
                chk(at);
                for (int k = 0; k < 3; ++k)
                    if (T_[at].n[k] >= 0) chk(T_[at].n[k]);
                static const bool dump = std::getenv("MIMESH_TRI2D_DUMP") != nullptr; // (not per point: getenv scans the environment)
                if (!close && dump && x.v < 1e-6 && P_.size() % 2000 == 0)
                    std::fprintf(stderr, "[TRI2D] x=(%.4g %.4g) a=(%.4g %.4g) b=(%.4g %.4g) c=(%.4g %.4g) r=%.3g p=%.3g d=%.3g q=%.3g M=(%.3g %.3g %.3g)\n", x.u, x.v, a.u, a.v, b.u, b.v, P_[ic].u, P_[ic].v, r, p, d, q, mm.a, mm.b, mm.c);
                if (!close)
                {
                    const int pi = addPoint(x, mx);
                    if (insert(pi, at, detail::Map(M_[pi])))
                    {
                        ok = true;
                        for (int c : created_) evalTri(c);
                        for (int c : created_)
                        {
                            push(c);
                            for (int k = 0; k < 3; ++k)
                                if (T_[c].n[k] >= 0) push(T_[c].n[k]);
                        }
                    }
                    else
                    {
                        P_.pop_back(), M_.pop_back(), pTri_.pop_back();
                    }
                }
            }
            if (!ok && !T_[t].dead)
            {
                T_[t].accepted = true; // cannot improve here: freeze, the front moves on
                T_[t].stamp = ++stamp;
                for (int k = 0; k < 3; ++k)
                    if (T_[t].n[k] >= 0) push(T_[t].n[k]);
            }
        }
    }

    // poor triangles the front left behind (typically three boundary points at a narrow corner): a point at their
    // centroid, allowed closer to the others than in the front, then the flips and smoothing below work on it
    void rescue()
    {
        for (int round = 0; round < 3; ++round)
        {
            int added = 0;
            const int nT = int(T_.size());
            for (int t = 0; t < nT; ++t)
            {
                if (T_[t].dead) continue;
                const auto v = T_[t].v;
                if (triQ(v[0], v[1], v[2]) >= opt_.rescueQuality) continue;
                // two boundary edges: the triangle sits in a boundary corner whose angle bounds every triangle there;
                // a point inside only splits the sliver into worse ones (10 degree wedge tip: q 0.30 -> 0.13)
                if (T_[t].c[0] + T_[t].c[1] + T_[t].c[2] >= 2) continue;
                const V2 c{(P_[v[0]].u + P_[v[1]].u + P_[v[2]].u) / 3, (P_[v[0]].v + P_[v[1]].v + P_[v[2]].v) / 3};
                const Metric mc = metricAt(c);
                bool close = false;
                for (int k = 0; k < 3; ++k) close = close || detail::len2(mc, P_[v[k]].u - c.u, P_[v[k]].v - c.v) < 0.09;
                if (close) continue;
                // the centroid must also keep away from the edges: in a strip narrower than the size (sliver face,
                // cad_dikis) it would only halve the long edges and leave the slivers as thin as before
                {
                    const detail::Map L(mc);
                    const V2 A = L.to(P_[v[1]].u - P_[v[0]].u, P_[v[1]].v - P_[v[0]].v), B = L.to(P_[v[2]].u - P_[v[0]].u, P_[v[2]].v - P_[v[0]].v);
                    const double a2 = std::abs(A.u * B.v - A.v * B.u);
                    const double lmax = std::sqrt(std::max({A.u * A.u + A.v * A.v, B.u * B.u + B.v * B.v, (B.u - A.u) * (B.u - A.u) + (B.v - A.v) * (B.v - A.v)}));
                    if (a2 / (3 * lmax) < 0.3) continue; // centroid height above the longest edge
                }
                const int pi = addPoint(c);
                if (insert(pi, t, detail::Map(M_[pi]))) ++added;
                else P_.pop_back(), M_.pop_back(), pTri_.pop_back();
            }
            if (!added) break;
            flipAll();
        }
    }

    // ---------------------------------------------------------------- optimisation
    double triQ(int a, int b, int c) const { return detail::quality(detail::avg(M_[a], M_[b], M_[c]), P_[a], P_[b], P_[c]); }

    void flipAll()
    {
        syncStamps();
        for (int pass = 0; pass < 20; ++pass)
        {
            int n = 0;
            for (int t = 0; t < int(T_.size()); ++t)
            {
                if (T_[t].dead) continue;
                if (skipOn_ && tChk_[std::size_t(t)])
                {
                    // hicbir kenari cevrilmemisti; kendi noktalari ve denenen kenarlarin karsi noktalari o zamandan
                    // beri degismediyse sonuc ayni (komsu ucgeni degistiren her cevirme ortak iki noktayi da damgalar)
                    const std::uint64_t c0 = tChk_[std::size_t(t)];
                    bool same = chg_[std::size_t(T_[t].v[0])] < c0 && chg_[std::size_t(T_[t].v[1])] < c0 && chg_[std::size_t(T_[t].v[2])] < c0;
                    for (int i = 0; i < 3 && same; ++i)
                    {
                        const int s = T_[t].n[i];
                        if (s < 0 || T_[t].c[i] || s < t) continue;
                        same = chg_[std::size_t(T_[s].v[edgeIndex(s, T_[t].v[(i + 1) % 3], T_[t].v[(i + 2) % 3])])] < c0;
                    }
                    if (same) continue;
                }
                bool flipped = false;
                for (int i = 0; i < 3; ++i)
                {
                    const int s = T_[t].n[i];
                    if (s < 0 || T_[t].c[i] || s < t) continue;
                    const int a = T_[t].v[i], b = T_[t].v[(i + 1) % 3], c = T_[t].v[(i + 2) % 3];
                    const int d = T_[s].v[edgeIndex(s, b, c)];
                    const double now = std::min(triQ(a, b, c), triQ(d, c, b));
                    if (detail::orient(P_[a], P_[b], P_[d]) <= 0 || detail::orient(P_[a], P_[d], P_[c]) <= 0) continue;
                    const double then = std::min(triQ(a, b, d), triQ(a, d, c));
                    if (then > now + 1e-6 && flip(t, i)) { ++n, flipped = true; break; }
                }
                tChk_[std::size_t(t)] = flipped ? 0 : ++clock_;
            }
            if (!n) break;
        }
    }

    void smooth()
    {
        const int np = int(P_.size());
        std::vector<char> bnd(np, 0);
        for (std::size_t i = 0; i < nB_; ++i) bnd[i] = 1;
        std::vector<int> st;
        syncStamps();
        for (int p = int(nB_) + 3; p < np; ++p)
        {
            if (bnd[p] || pTri_[p] < 0 || T_[pTri_[p]].dead) continue;
            star(p, st);
            if (st.size() < 3) continue;
            if (skipOn_ && pTry_[std::size_t(p)])
            {
                // son deneme reddedilmisti; yildizin hicbir noktasi (p dahil) o zamandan beri degismediyse yine reddedilir
                const std::uint64_t c0 = pTry_[std::size_t(p)];
                bool same = true;
                for (std::size_t k = 0; k < st.size() && same; ++k)
                {
                    const auto& v = T_[st[k]].v;
                    same = chg_[std::size_t(v[0])] < c0 && chg_[std::size_t(v[1])] < c0 && chg_[std::size_t(v[2])] < c0;
                }
                if (same) continue;
            }
            // metric-weighted centroid of the neighbours
            double su = 0, sv = 0;
            int cnt = 0;
            double q0 = 1e300;
            for (int t : st)
            {
                const auto& v = T_[t].v;
                q0 = std::min(q0, triQ(v[0], v[1], v[2]));
                for (int k = 0; k < 3; ++k)
                    if (v[k] != p) su += P_[v[k]].u, sv += P_[v[k]].v, ++cnt;
            }
            const V2 old = P_[p];
            const Metric oldM = M_[p];
            const V2 target{su / cnt, sv / cnt};
            for (double w : {1.0, 0.5, 0.25})
            {
                P_[p] = {old.u + w * (target.u - old.u), old.v + w * (target.v - old.v)};
                M_[p] = metricAt(P_[p]);
                double q1 = 1e300;
                for (int t : st)
                {
                    const auto& v = T_[t].v;
                    q1 = std::min(q1, detail::orient(P_[v[0]], P_[v[1]], P_[v[2]]) <= 0 ? -1.0 : triQ(v[0], v[1], v[2]));
                }
                if (q1 > q0 + 1e-9)
                {
                    touch(p);
                    goto accepted;
                }
            }
            P_[p] = old, M_[p] = oldM;
            pTry_[std::size_t(p)] = ++clock_;
        accepted:;
        }
    }

    void collect()
    {
        // compact: boundary points keep their index, then the used inner points
        std::vector<int> id(P_.size(), -1);
        R_.pts.assign(P_.begin(), P_.begin() + long(nB_));
        R_.nBoundary = nB_;
        for (std::size_t i = 0; i < nB_; ++i) id[i] = int(i);
        for (auto& T : T_)
        {
            if (T.dead) continue;
            std::array<int, 3> t;
            for (int k = 0; k < 3; ++k)
            {
                int& x = id[T.v[k]];
                if (x < 0) x = int(R_.pts.size()), R_.pts.push_back(P_[T.v[k]]);
                t[k] = x;
            }
            R_.tris.push_back(t);
        }
    }
};
} // namespace pm::mimesh::tri2d
