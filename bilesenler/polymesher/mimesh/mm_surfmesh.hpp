// mimesh/mm_surfmesh.hpp - MiMesh yuzey agi: egri ayriklastirma + parametrik yuz agi + boyut alani (MiMesh Faz 2)
//
// Lisans: bagimsiz yazildi; Gmsh kodu kullanilmadi. Boyut kaynaklarinin anlami (MeshSizeMin/Max/Factor,
// MeshSizeFromCurvature, MeshSizeExtendFromBoundary, MinimumCircleNodes / MinimumCurveNodes, alan turleri Distance /
// Threshold / Constant / Box / Min, boyut geri cagrisi) Gmsh kullanim kilavuzunda belgelendigi gibi uygulandi.
//
// Yapi:
//   SizeField      boyut kaynaklarinin birlesimi: h(boyut, varlik, x, egrilik)
//   CurveMesher    egri: boyut alani integraliyle (int ds / h) dugum sayisi ve yerleri
//   FaceMesher     yuz: sinir donguleri (egri dugumleri yuzun pcurve'leriyle (u, v)'ye), tri2d ile metrik ag
//   HybridMesher   pm::kern::Mesher: 1B / 2B MiMesh, 3B (tet) ve desteklenmeyen yuzler gecici olarak arka uc (Gmsh)
//
// Faz 2a sinirlari (bu yuzler arka uca birakilir, gunluge yazilir): dejenere kenarli (kutup) yuzler, periyodik eslenmis
// yuzler / egriler, sinir dongusu (u, v)'de kapanmayan yuzler, tri2d'nin basaramadigi yuzler.
#pragma once
#include "../pm_kernel.hpp"
#include "mm_tri2d.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <functional>
#include <map>
#include <memory>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

namespace pm::mimesh
{
using P3 = std::array<double, 3>;

inline double dist(const P3& a, const P3& b) { return std::sqrt((a[0] - b[0]) * (a[0] - b[0]) + (a[1] - b[1]) * (a[1] - b[1]) + (a[2] - b[2]) * (a[2] - b[2])); }

// ------------------------------------------------------------------------------------------------ small kd-tree
// Nearest-point distance over a fixed point set: median splits along the longest side of each node's box, the points
// stored in leaf order, every node with the box of its points. A node is skipped when its box is not nearer than the
// best distance so far (for points sampled on surfaces the boxes are thin: far tighter than the splitting plane alone).
// The result is the minimum of the same squared distances whatever the order of the visits: (dx^2 + dy^2) + dz^2 per
// point, and a box's distance, summed the same way, is never above that of a point inside it.
class KdTree
{
  public:
    void build(std::vector<P3> pts)
    {
        p_ = std::move(pts);
        node_.clear();
        if (p_.empty()) return;
        node_.reserve(p_.size() / 2 + 2);
        rec(0, int(p_.size()));
    }
    bool empty() const { return p_.empty(); }
    // distance to the nearest point; with a bound (> 0) the search only looks below it: the result is the exact
    // nearest distance when that is below the bound and a value not below the bound otherwise (the caller only asks
    // "nearer than the bound, and then how near": Threshold fields)
    double nearest(const P3& q, double bound = 0) const
    {
        double best = 1e300;
        if (bound > 0 && bound < 1e150)
        {
            const double b = bound * (1 + 1e-12);
            best = b * b;
        }
        if (p_.empty()) return std::sqrt(best);
        if (boxDist(node_[0], q) >= best) return std::sqrt(best);
        // the nearest point of this thread's previous query (successive queries are neighbours on a face) gives a
        // tight first limit; it is one of the points, so the minimum is unchanged
        thread_local const KdTree* hintTree = nullptr;
        thread_local int hint = 0;
        if (hintTree != this || hint >= int(p_.size())) hintTree = this, hint = 0;
        int bi = hint;
        {
            const P3& p = p_[std::size_t(hint)];
            const double s = (p[0] - q[0]) * (p[0] - q[0]) + (p[1] - q[1]) * (p[1] - q[1]) + (p[2] - q[2]) * (p[2] - q[2]);
            best = std::min(best, s);
        }
        int stack[64], ns = 0;
        stack[ns++] = 0;
        while (ns)
        {
            int c = stack[--ns];
            if (c & kFar) // the farther child of its parent: only if still nearer than the best found since
            {
                c &= ~kFar;
                if (!(boxDist(node_[std::size_t(c)], q) < best)) continue;
            }
            const Node& N = node_[std::size_t(c)];
            if (N.left < 0)
            {
                for (int i = N.lo; i < N.hi; ++i)
                {
                    const P3& p = p_[std::size_t(i)];
                    const double s = (p[0] - q[0]) * (p[0] - q[0]) + (p[1] - q[1]) * (p[1] - q[1]) + (p[2] - q[2]) * (p[2] - q[2]);
                    if (s < best) best = s, bi = i;
                }
                continue;
            }
            const double dl = boxDist(node_[std::size_t(N.left)], q), dr = boxDist(node_[std::size_t(N.right)], q);
            // the nearer child first (last in, first out)
            if (dl <= dr)
            {
                if (dr < best) stack[ns++] = N.right | kFar;
                if (dl < best) stack[ns++] = N.left;
            }
            else
            {
                if (dl < best) stack[ns++] = N.left | kFar;
                if (dr < best) stack[ns++] = N.right;
            }
        }
        hint = bi;
        return std::sqrt(best);
    }

  private:
    struct Node
    {
        double lo3[3], hi3[3]; // box of the points
        int lo = 0, hi = 0;    // point range
        int left = -1, right = -1;
    };
    static constexpr int kFar = 1 << 30;
    std::vector<P3> p_;
    std::vector<Node> node_;
    static double boxDist(const Node& N, const P3& q)
    {
        const double e0 = std::max({N.lo3[0] - q[0], 0.0, q[0] - N.hi3[0]}), e1 = std::max({N.lo3[1] - q[1], 0.0, q[1] - N.hi3[1]}),
                     e2 = std::max({N.lo3[2] - q[2], 0.0, q[2] - N.hi3[2]});
        return e0 * e0 + e1 * e1 + e2 * e2;
    }
    int rec(int lo, int hi)
    {
        const int id = int(node_.size());
        node_.emplace_back();
        {
            Node& N = node_.back();
            N.lo = lo, N.hi = hi;
            for (int k = 0; k < 3; ++k) N.lo3[k] = 1e300, N.hi3[k] = -1e300;
            for (int i = lo; i < hi; ++i)
                for (int k = 0; k < 3; ++k) N.lo3[k] = std::min(N.lo3[k], p_[std::size_t(i)][k]), N.hi3[k] = std::max(N.hi3[k], p_[std::size_t(i)][k]);
        }
        if (hi - lo <= 8) return id;
        int d = 0;
        {
            const Node& N = node_[std::size_t(id)];
            for (int k = 1; k < 3; ++k)
                if (N.hi3[k] - N.lo3[k] > N.hi3[d] - N.lo3[d]) d = k;
        }
        const int mid = (lo + hi) / 2;
        std::nth_element(p_.begin() + lo, p_.begin() + mid, p_.begin() + hi, [d](const P3& a, const P3& b) { return a[d] < b[d]; });
        const int l = rec(lo, mid), r = rec(mid, hi);
        node_[std::size_t(id)].left = l, node_[std::size_t(id)].right = r;
        return id;
    }
};

// ------------------------------------------------------------------------------------------------ size fields
struct Field
{
    std::string type;
    std::map<std::string, double> num;
    std::map<std::string, std::vector<double>> nums;
    // built lazily
    std::shared_ptr<KdTree> tree;
    // the options an evaluation reads, looked up once (SizeField::prepare; kind 0: not looked up, eval reads the maps).
    // Whoever changes num / nums sets kind = 0 (HybridMesher::fieldSetNumber(s)).
    int kind = 0; // 1 Distance, 2 Threshold, 3 Box, 4 Min, 5 Max
    double lcMin = 0, lcMax = 0, dMin = 0, dMax = 0, vin = 0, vout = 0, th = 0, blo[3] = {0, 0, 0}, bhi[3] = {0, 0, 0};
    bool stop = false, sigmoid = false;
    int inField = -1;
    std::vector<int> sub;
    void lookUp()
    {
        kind = 0;
        if (type == "Distance") kind = 1;
        else if (type == "Threshold")
        {
            lcMin = get("SizeMin", get("LcMin", 0.1)), lcMax = get("SizeMax", get("LcMax", 1));
            dMin = get("DistMin", 1), dMax = get("DistMax", 10);
            stop = get("StopAtDistMax", 0) != 0, sigmoid = get("Sigmoid", 0) != 0;
            inField = int(get("InField", -1));
            kind = 2;
        }
        else if (type == "Box")
        {
            vin = get("VIn", 1e22), vout = get("VOut", 1e22), th = get("Thickness", 0);
            blo[0] = get("XMin", 0), blo[1] = get("YMin", 0), blo[2] = get("ZMin", 0);
            bhi[0] = get("XMax", 0), bhi[1] = get("YMax", 0), bhi[2] = get("ZMax", 0);
            kind = 3;
        }
        else if (type == "Min" || type == "Max")
        {
            sub.clear();
            for (double x : list("FieldsList")) sub.push_back(int(x));
            kind = type == "Min" ? 4 : 5;
        }
    }
    double get(const std::string& k, double def) const
    {
        auto it = num.find(k);
        return it == num.end() ? def : it->second;
    }
    std::vector<double> list(const std::string& k) const
    {
        auto it = nums.find(k);
        return it == nums.end() ? std::vector<double>{} : it->second;
    }
};

class SizeField
{
  public:
    using Callback = std::function<double(int, int, double, double, double, double)>;

    explicit SizeField(kern::Geom& g) : g_(g) {}

    // options (read from the session before each generate)
    double sizeMin = 0, sizeMax = 1e22, factor = 1, fromCurvature = 0;
    bool extendFromBoundary = true;
    int minCircleNodes = 7, minCurveNodes = 3;

    Callback callback;
    std::map<int, Field> fields;
    int background = -1;

    // everything but the geometry (a copy on another, thread-safe geometry: mm_hybrid.hpp)
    void copyFrom(const SizeField& o)
    {
        sizeMin = o.sizeMin, sizeMax = o.sizeMax, factor = o.factor, fromCurvature = o.fromCurvature;
        extendFromBoundary = o.extendFromBoundary, minCircleNodes = o.minCircleNodes, minCurveNodes = o.minCurveNodes;
        callback = o.callback, fields = o.fields, background = o.background;
    }

    int add(const std::string& type, int tag)
    {
        if (tag < 0) tag = fields.empty() ? 1 : fields.rbegin()->first + 1;
        Field f;
        f.type = type;
        fields[tag] = f;
        return tag;
    }

    // the size before the callback (Gmsh's 'lc' argument): MeshSizeMax, curvature, background field, extend value
    double base(int dim, int tag, const P3& x, double curvature, double extend) const
    {
        double h = sizeMax;
        if (fromCurvature > 0 && curvature > 1e-300) h = std::min(h, 6.283185307179586 / (fromCurvature * curvature));
        if (background >= 0) h = std::min(h, eval(background, dim, tag, x));
        if (extend > 0) h = std::min(h, extend);
        return h;
    }
    double operator()(int dim, int tag, const P3& x, double curvature, double extend = 0) const
    {
        double h = base(dim, tag, x, curvature, extend);
        if (callback) h = callback(dim, tag, x[0], x[1], x[2], h);
        h = std::min(std::max(h, sizeMin), sizeMax);
        return h * factor;
    }

    void prepare() // build the distance samples of Distance fields
    {
        for (auto& [t, f] : fields) f.lookUp();
        for (auto& [t, f] : fields)
        {
            if (f.type != "Distance" || f.tree) continue;
            const int n = std::max(2, int(f.get("Sampling", 20)));
            std::vector<P3> pts;
            for (double s : f.list("PointsList"))
            {
                std::vector<double> x;
                g_.getValue(0, int(s), {}, x);
                if (x.size() == 3) pts.push_back({x[0], x[1], x[2]});
            }
            for (double c : f.list("CurvesList"))
            {
                std::vector<double> lo, hi, par, x;
                g_.getParametrizationBounds(1, int(c), lo, hi);
                for (int i = 0; i < n; ++i) par.push_back(lo[0] + (hi[0] - lo[0]) * i / (n - 1));
                g_.getValue(1, int(c), par, x);
                for (size_t i = 0; i + 2 < x.size(); i += 3) pts.push_back({x[i], x[i + 1], x[i + 2]});
            }
            for (double s : f.list("SurfacesList"))
            {
                // the parameter box of the face (trimmed faces: also points of the carrier surface just outside them)
                std::vector<double> lo, hi, par, x;
                g_.getParametrizationBounds(2, int(s), lo, hi);
                for (int i = 0; i < n; ++i)
                    for (int j = 0; j < n; ++j) par.push_back(lo[0] + (hi[0] - lo[0]) * i / (n - 1)), par.push_back(lo[1] + (hi[1] - lo[1]) * j / (n - 1));
                g_.getValue(2, int(s), par, x);
                for (size_t i = 0; i + 2 < x.size(); i += 3) pts.push_back({x[i], x[i + 1], x[i + 2]});
            }
            f.tree = std::make_shared<KdTree>();
            f.tree->build(std::move(pts));
        }
    }

    double eval(int id, int dim, int tag, const P3& x) const
    {
        auto it = fields.find(id);
        if (it == fields.end()) throw std::runtime_error("MiMesh: boyut alani " + std::to_string(id) + " yok");
        const Field& f = it->second;
        switch (f.kind) // the options looked up by prepare(): the same rules as below
        {
        case 1: return f.tree && !f.tree->empty() ? f.tree->nearest(x) : 1e22;
        case 2:
        {
            const double d = evalBounded(f.inField, dim, tag, x, std::max(f.dMin, f.dMax));
            if (f.stop && d >= f.dMax) return 1e22;
            if (d <= f.dMin) return f.lcMin;
            if (d >= f.dMax) return f.lcMax;
            double r = (d - f.dMin) / std::max(f.dMax - f.dMin, 1e-300);
            if (f.sigmoid) r = 1 / (1 + std::exp(-12 * (r - 0.5)));
            return f.lcMin + r * (f.lcMax - f.lcMin);
        }
        case 3:
        {
            double d2 = 0;
            for (int k = 0; k < 3; ++k)
            {
                const double e = std::max({f.blo[k] - x[k], 0.0, x[k] - f.bhi[k]});
                d2 += e * e;
            }
            if (d2 == 0) return f.vin;
            const double d = std::sqrt(d2);
            if (f.th > 0 && d < f.th) return f.vin + d / f.th * (f.vout - f.vin);
            return f.vout;
        }
        case 4:
        {
            double h = 1e22;
            for (int s : f.sub) h = std::min(h, eval(s, dim, tag, x));
            return h;
        }
        case 5:
        {
            double h = -1e22;
            for (int s : f.sub) h = std::max(h, eval(s, dim, tag, x));
            return h;
        }
        default: break;
        }
        if (f.type == "Distance") return f.tree && !f.tree->empty() ? f.tree->nearest(x) : 1e22;
        if (f.type == "Threshold")
        {
            const double lcMin = f.get("SizeMin", f.get("LcMin", 0.1)), lcMax = f.get("SizeMax", f.get("LcMax", 1));
            const double dMin = f.get("DistMin", 1), dMax = f.get("DistMax", 10);
            // a distance at or above both limits gives the same size whatever it is: the nearest-point search of a
            // Distance field stops there (most of a model is far from the refined faces)
            const double d = evalBounded(int(f.get("InField", -1)), dim, tag, x, std::max(dMin, dMax));
            if (f.get("StopAtDistMax", 0) != 0 && d >= dMax) return 1e22;
            if (d <= dMin) return lcMin;
            if (d >= dMax) return lcMax;
            double r = (d - dMin) / std::max(dMax - dMin, 1e-300);
            if (f.get("Sigmoid", 0) != 0) r = 1 / (1 + std::exp(-12 * (r - 0.5)));
            return lcMin + r * (lcMax - lcMin);
        }
        if (f.type == "Constant")
        {
            const bool in = entityIn(f, dim, tag);
            return in ? f.get("VIn", 1e22) : f.get("VOut", 1e22);
        }
        if (f.type == "Box")
        {
            const double vin = f.get("VIn", 1e22), vout = f.get("VOut", 1e22), th = f.get("Thickness", 0);
            const double lo[3] = {f.get("XMin", 0), f.get("YMin", 0), f.get("ZMin", 0)}, hi[3] = {f.get("XMax", 0), f.get("YMax", 0), f.get("ZMax", 0)};
            double d2 = 0;
            for (int k = 0; k < 3; ++k)
            {
                const double e = std::max({lo[k] - x[k], 0.0, x[k] - hi[k]});
                d2 += e * e;
            }
            if (d2 == 0) return vin;
            const double d = std::sqrt(d2);
            if (th > 0 && d < th) return vin + d / th * (vout - vin);
            return vout;
        }
        if (f.type == "Min")
        {
            double h = 1e22;
            for (double s : f.list("FieldsList")) h = std::min(h, eval(int(s), dim, tag, x));
            return h;
        }
        if (f.type == "Max")
        {
            double h = -1e22;
            for (double s : f.list("FieldsList")) h = std::max(h, eval(int(s), dim, tag, x));
            return h;
        }
        throw std::runtime_error("MiMesh: boyut alani turu desteklenmiyor: " + f.type);
    }

  private:
    kern::Geom& g_;
    // eval for a caller that treats every value above 'bound' alike (Threshold)
    double evalBounded(int id, int dim, int tag, const P3& x, double bound) const
    {
        auto it = fields.find(id);
        if (it != fields.end() && it->second.type == "Distance")
        {
            const Field& f = it->second;
            return f.tree && !f.tree->empty() ? f.tree->nearest(x, bound) : 1e22;
        }
        return eval(id, dim, tag, x);
    }
    // Constant field: is the entity (dim, tag) one of the listed ones or (IncludeBoundary) on their boundary
    bool entityIn(const Field& f, int dim, int tag) const
    {
        const bool incl = f.get("IncludeBoundary", 1) != 0;
        const char* keys[4] = {"PointsList", "CurvesList", "SurfacesList", "VolumesList"};
        for (int d = 0; d < 4; ++d)
        {
            for (double s : f.list(keys[d]))
            {
                if (d == dim && int(s) == tag) return true;
                if (incl && d > dim)
                {
                    kern::vectorpair b;
                    g_.getBoundary({{d, int(s)}}, b, false, false, true);
                    if (dim > 0) // recursive gives points only: walk the levels
                    {
                        kern::vectorpair cur{{d, int(s)}};
                        for (int dd = d; dd > dim; --dd)
                        {
                            kern::vectorpair nx;
                            g_.getBoundary(cur, nx, false, false, false);
                            for (auto& e : nx) e.second = std::abs(e.second);
                            cur = nx;
                        }
                        b = cur;
                    }
                    for (auto& e : b)
                        if (e.first == dim && std::abs(e.second) == tag) return true;
                }
            }
        }
        return false;
    }
};

// ------------------------------------------------------------------------------------------------ curve meshing
struct CurveMesh
{
    int tag = 0;
    int v0 = 0, v1 = 0;          // end points (CAD point tags; 0 = none)
    std::vector<double> t;       // all node parameters, ends included
    std::vector<P3> x;           // their positions
    bool degenerate = false;
};

class CurveMesher
{
  public:
    CurveMesher(kern::Geom& g, const SizeField& h) : g_(g), h_(h) {}

    CurveMesh mesh(int tag) const
    {
        CurveMesh C;
        C.tag = tag;
        kern::vectorpair b;
        g_.getBoundary({{1, tag}}, b, false, false, false);
        if (!b.empty()) C.v0 = std::abs(b.front().second), C.v1 = std::abs(b.back().second);
        std::string type;
        g_.getType(1, tag, type);
        std::vector<double> lo, hi;
        g_.getParametrizationBounds(1, tag, lo, hi);
        const double t0 = lo.at(0), t1 = hi.at(0);
        if (type == "Unknown" || type == "Degenerated" || !(t1 > t0))
        {
            C.degenerate = true;
            return C;
        }
        // adaptive sampling of the integrand 1/h along the arc length
        std::vector<double> ts;
        const int n0 = 64;
        for (int i = 0; i <= n0; ++i) ts.push_back(t0 + (t1 - t0) * i / n0);
        std::vector<double> xs, ks;
        std::vector<P3> X;
        std::vector<double> H;
        auto evalAll = [&](const std::vector<double>& tt, std::vector<P3>& XX, std::vector<double>& HH) {
            std::vector<double> xx, kk;
            g_.getValue(1, tag, tt, xx);
            if (h_.fromCurvature > 0) g_.getCurvature(1, tag, tt, kk);
            XX.resize(tt.size()), HH.resize(tt.size());
            for (size_t i = 0; i < tt.size(); ++i)
            {
                XX[i] = {xx[3 * i], xx[3 * i + 1], xx[3 * i + 2]};
                HH[i] = h_(1, tag, XX[i], kk.empty() ? 0.0 : kk[i]);
            }
        };
        evalAll(ts, X, H);
        for (int round = 0; round < 8; ++round)
        {
            std::vector<double> add;
            for (size_t i = 0; i + 1 < ts.size(); ++i)
            {
                const double l = dist(X[i], X[i + 1]);
                const double hmin = std::min(H[i], H[i + 1]);
                if (l > 0.2 * hmin) add.push_back(0.5 * (ts[i] + ts[i + 1]));
            }
            if (add.empty() || ts.size() > 200000) break;
            std::vector<P3> XA;
            std::vector<double> HA;
            evalAll(add, XA, HA);
            std::vector<double> t2;
            std::vector<P3> X2;
            std::vector<double> H2;
            size_t k = 0;
            for (size_t i = 0; i < ts.size(); ++i)
            {
                t2.push_back(ts[i]), X2.push_back(X[i]), H2.push_back(H[i]);
                if (k < add.size() && i + 1 < ts.size() && add[k] > ts[i] && add[k] < ts[i + 1]) t2.push_back(add[k]), X2.push_back(XA[k]), H2.push_back(HA[k]), ++k;
            }
            ts.swap(t2), X.swap(X2), H.swap(H2);
        }
        std::vector<double> F(ts.size(), 0.0);
        for (size_t i = 1; i < ts.size(); ++i) F[i] = F[i - 1] + dist(X[i - 1], X[i]) * 0.5 * (1 / H[i - 1] + 1 / H[i]);
        const double total = F.back();
        int N = std::max(1, int(std::lround(total)));
        const bool closed = C.v0 != 0 && C.v0 == C.v1;
        int minNodes = 2;
        if (type == "Circle" || type == "Ellipse") minNodes = h_.minCircleNodes;
        else if (type != "Line") minNodes = h_.minCurveNodes;
        if (closed) minNodes = std::max(minNodes, 4);
        N = std::max(N, minNodes - 1);
        C.t.resize(N + 1);
        C.t[0] = t0, C.t[N] = t1;
        size_t j = 0;
        for (int k = 1; k < N; ++k)
        {
            const double target = total > 0 ? total * k / N : 0;
            if (total <= 0) { C.t[k] = t0 + (t1 - t0) * k / N; continue; }
            while (j + 1 < F.size() && F[j + 1] < target) ++j;
            const double w = (target - F[j]) / std::max(F[j + 1] - F[j], 1e-300);
            C.t[k] = ts[j] + w * (ts[j + 1] - ts[j]);
        }
        std::vector<double> xx;
        g_.getValue(1, tag, C.t, xx);
        C.x.resize(C.t.size());
        for (size_t i = 0; i < C.t.size(); ++i) C.x[i] = {xx[3 * i], xx[3 * i + 1], xx[3 * i + 2]};
        // the end nodes sit exactly on the CAD points
        if (C.v0)
        {
            std::vector<double> p;
            g_.getValue(0, C.v0, {}, p);
            if (p.size() == 3) C.x.front() = {p[0], p[1], p[2]};
        }
        if (C.v1)
        {
            std::vector<double> p;
            g_.getValue(0, C.v1, {}, p);
            if (p.size() == 3) C.x.back() = {p[0], p[1], p[2]};
        }
        return C;
    }

  private:
    kern::Geom& g_;
    const SizeField& h_;
};

// ------------------------------------------------------------------------------------------------ narrow bands
// A face bounded by exactly two closed curves that lie much closer to each
// other than the node spacing (a short cylinder / cone strip, a thin ring) can
// only be triangulated without 150-180 degree triangles when the nodes of both
// curves face each other. The curve with more nodes is kept; the other one gets
// the nearest points of those nodes, its CAD point staying at its own start.
// Returns the number of curves re-distributed.
inline int alignNarrowBands(kern::Geom& g, std::map<int, CurveMesh>& curves, double ratio = 0.3)
{
    kern::vectorpair fs;
    g.getEntities(fs, 2);
    std::set<int> fixed;
    int n = 0;
    // nearest parameter on curve c to each point, by dense sampling + local refinement
    auto nearestParams = [&](int c, const std::vector<P3>& pts, double t0, double t1, std::vector<double>& out, double& maxD) {
        const int S = 2048;
        std::vector<double> ts(S + 1), xx;
        for (int i = 0; i <= S; ++i) ts[i] = t0 + (t1 - t0) * i / S;
        g.getValue(1, c, ts, xx);
        out.assign(pts.size(), t0);
        maxD = 0;
        std::vector<double> loc;
        std::vector<int> best(pts.size());
        for (size_t k = 0; k < pts.size(); ++k)
        {
            double bd = 1e300;
            for (int i = 0; i <= S; ++i)
            {
                const double d = dist(pts[k], {xx[3 * i], xx[3 * i + 1], xx[3 * i + 2]});
                if (d < bd) bd = d, best[k] = i;
            }
            const int R = 32;
            for (int j = -R; j <= R; ++j)
                loc.push_back(t0 + (t1 - t0) * (best[k] + double(j) / R) / S);
        }
        for (double& t : loc) t = std::min(t1, std::max(t0, t));
        std::vector<double> yy;
        g.getValue(1, c, loc, yy);
        for (size_t k = 0; k < pts.size(); ++k)
        {
            double bd = 1e300;
            for (int j = 0; j <= 64; ++j)
            {
                const size_t q = k * 65 + j;
                const double d = dist(pts[k], {yy[3 * q], yy[3 * q + 1], yy[3 * q + 2]});
                if (d < bd) bd = d, out[k] = loc[q];
            }
            maxD = std::max(maxD, bd);
        }
    };
    for (auto& [d, f] : fs)
    {
        kern::vectorpair b;
        g.getBoundary({{2, f}}, b, false, false, false);
        // the two rims appear once each; a seam (cylinder, cone) appears twice
        std::map<int, int> use;
        for (auto& [bd, c] : b) ++use[std::abs(c)];
        std::set<int> cs;
        int seams = 0;
        for (auto& [c, k] : use) k == 1 ? (void)cs.insert(c) : (void)(seams += k == 2 ? 1 : 99);
        if (cs.size() != 2 || seams > 1) continue;
        auto ia = curves.find(*cs.begin()), ib = curves.find(*cs.rbegin());
        if (ia == curves.end() || ib == curves.end()) continue;
        CurveMesh* A = &ia->second;
        CurveMesh* B = &ib->second;
        if (A->degenerate || B->degenerate || A->t.size() < 3 || B->t.size() < 3) continue;
        if (!(A->v0 && A->v0 == A->v1 && B->v0 && B->v0 == B->v1)) continue;
        if (B->t.size() > A->t.size() || (B->t.size() == A->t.size() && B->tag < A->tag)) std::swap(A, B);
        if (fixed.count(B->tag)) continue;
        auto spacing = [](const CurveMesh& C) {
            double L = 0;
            for (size_t i = 0; i + 1 < C.x.size(); ++i) L += dist(C.x[i], C.x[i + 1]);
            return L / double(C.x.size() - 1);
        };
        const double s = std::min(spacing(*A), spacing(*B));
        std::vector<double> lo, hi;
        g.getParametrizationBounds(1, B->tag, lo, hi);
        const double t0 = lo.at(0), t1 = hi.at(0);
        std::vector<P3> pts(A->x.begin(), A->x.end() - 1); // closed: last node = first
        std::vector<double> tp;
        double w = 0;
        nearestParams(B->tag, pts, t0, t1, tp, w);
        if (!(w < ratio * s)) continue;
        // closed curve: the parameter nearest the start (cyclically) becomes the CAD point
        size_t k0 = 0;
        double bd = 1e300;
        for (size_t k = 0; k < tp.size(); ++k)
        {
            const double dd = std::min(tp[k] - t0, t1 - tp[k]);
            if (dd < bd) bd = dd, k0 = k;
        }
        tp.erase(tp.begin() + k0);
        std::sort(tp.begin(), tp.end());
        std::vector<double> t{t0};
        const double eps = 1e-9 * (t1 - t0);
        for (double x : tp)
            if (x > t.back() + eps && x < t1 - eps) t.push_back(x);
        t.push_back(t1);
        if (t.size() < 4) continue;
        std::vector<double> xx;
        g.getValue(1, B->tag, t, xx);
        const P3 first = B->x.front(), last = B->x.back();
        B->t = t;
        B->x.resize(t.size());
        for (size_t i = 0; i < t.size(); ++i) B->x[i] = {xx[3 * i], xx[3 * i + 1], xx[3 * i + 2]};
        B->x.front() = first, B->x.back() = last;
        fixed.insert(B->tag), fixed.insert(A->tag);
        if (std::getenv("MIMESH_BANT_DEBUG")) std::fprintf(stderr, "[MIMESH-BANT] yuz %d: egri %d (%zu dugum) -> egri %d (%zu dugum), genislik %g, aralik %g\n", f, A->tag, A->t.size(), B->tag, t.size(), w, s);
        ++n;
    }
    return n;
}

// ------------------------------------------------------------------------------------------------ face meshing
struct FaceMesh
{
    int tag = 0;
    std::vector<std::size_t> bnd;       // node ids of the boundary points (global node tags), loop order
    std::vector<tri2d::V2> uv;          // all points (boundary first, then inner)
    std::vector<P3> x;                  // inner point positions (index i -> uv[nB + i])
    std::vector<std::array<int, 3>> tri; // local indices into uv
    std::size_t nB = 0;
    std::string error;                  // non-empty: not meshed by MiMesh
};

// curve node ids (global tags): ends are the CAD point nodes
struct CurveNodes
{
    std::vector<std::size_t> ids; // all, ends included
};

class FaceMesher
{
  public:
    FaceMesher(kern::Geom& g, const SizeField& h) : g_(g), h_(h) {}

    FaceMesh mesh(int tag, const std::map<int, CurveMesh>& curves, const std::map<int, CurveNodes>& cnodes, const tri2d::Options& opt) const
    {
        FaceMesh R;
        R.tag = tag;
        try
        {
            run(tag, curves, cnodes, opt, R);
        }
        catch (const std::exception& e)
        {
            R.error = e.what();
            R.tri.clear();
        }
        return R;
    }

  private:
    kern::Geom& g_;
    const SizeField& h_;

    // first fundamental form x scale; a pole (|S_u| or |S_v| -> 0) is kept positive definite
    static tri2d::Metric firstForm(const std::vector<double>& d, double scale)
    {
        double E = d[0] * d[0] + d[1] * d[1] + d[2] * d[2], F = d[0] * d[3] + d[1] * d[4] + d[2] * d[5], G = d[3] * d[3] + d[4] * d[4] + d[5] * d[5];
        const double floor = 1e-8 * (E + G);
        E = std::max(E, floor), G = std::max(G, floor);
        const double fm = 0.999999 * std::sqrt(E * G);
        F = std::clamp(F, -fm, fm);
        return tri2d::Metric{E * scale, F * scale, G * scale};
    }
    // a gap between two (u, v) ends of a loop that is only the model's tolerance in 3D (repaired STEP: vertices with a
    // tolerance, the curves' ends a little apart): below a fifth of the local size
    // surface derivatives; on a pole (one of |S_u|, |S_v| vanishes) taken a little towards the middle of the
    // parameter box, so the metric of the pole's points is that of the first row next to it
    struct Pole
    {
        tri2d::V2 a, b, t, n; // (u, v) segment, its direction, the inward normal
        double len = 0, depth = 0; // length, depth of the first row
    };
    // d: the result; uv: scratch of the caller (both keep their storage between calls: one metric evaluation per
    // point tried, no allocation)
    void derivNoPole(int tag, double u, double v, const std::vector<double>& lo, const std::vector<double>& hi, const std::vector<Pole>& poles,
                     std::vector<double>& d, std::vector<double>& uv) const
    {
        for (const Pole& P : poles)
        {
            const double du = u - P.a.u, dv = v - P.a.v;
            const double s = du * P.t.u + dv * P.t.v, h = du * P.n.u + dv * P.n.v;
            if (s < -P.depth || s > P.len + P.depth || h >= P.depth) continue;
            const double sc = std::clamp(s, 0.0, P.len);
            u = P.a.u + sc * P.t.u + P.depth * P.n.u, v = P.a.v + sc * P.t.v + P.depth * P.n.v;
            break;
        }
        uv.resize(2);
        uv[0] = u, uv[1] = v;
        g_.getDerivative(2, tag, uv, d);
        for (double w : {1e-4, 1e-3, 1e-2, 5e-2})
        {
            const double E = d[0] * d[0] + d[1] * d[1] + d[2] * d[2], G = d[3] * d[3] + d[4] * d[4] + d[5] * d[5];
            if (E > 1e-8 * G && G > 1e-8 * E) break;
            const double uc = 0.5 * (lo[0] + hi[0]), vc = 0.5 * (lo[1] + hi[1]);
            uv[0] = u + w * (uc - u), uv[1] = v + w * (vc - v);
            g_.getDerivative(2, tag, uv, d);
        }
    }
    bool smallGap(int tag, const tri2d::V2& a, const tri2d::V2& b) const
    {
        std::vector<double> x;
        g_.getValue(2, tag, {a.u, a.v, b.u, b.v}, x);
        if (x.size() < 6) return false;
        const P3 pa{x[0], x[1], x[2]}, pb{x[3], x[4], x[5]};
        return dist(pa, pb) < 0.2 * h_(2, tag, pa, 0.0);
    }

    struct Seg
    {
        int c;        // signed curve tag
        std::size_t a, b; // start / end node ids in walking order
    };

    // A Boolean's result may store the edges of a wire in any order.  On a face with a seam the end nodes alone then do not
    // tell how the loop goes on (several curves leave the seam's end point), so a chain that jumps in (u, v) is replaced by
    // the one that follows the pcurves.  A chain that is continuous in (u, v) is left as it is.
    void rechainInUV(int tag, const std::map<int, CurveMesh>& curves, const std::map<int, int>& count, const std::vector<Seg>& pool,
                     std::vector<std::vector<Seg>>& loops) const
    {
        auto seam = [&](const Seg& g) { return count.at(std::abs(g.c)) > 1; };
        auto deg = [&](const Seg& g) { return curves.at(std::abs(g.c)).degenerate; };
        if (std::none_of(pool.begin(), pool.end(), seam)) return;
        if (std::all_of(pool.begin(), pool.end(), [&](const Seg& g) { return seam(g) || deg(g); })) return;
        std::vector<double> lo, hi;
        g_.getParametrizationBounds(2, tag, lo, hi);
        const double tol = 1e-6 * std::max({hi[0] - lo[0], hi[1] - lo[1], 1e-300});
        struct Ends { tri2d::V2 a, b; };
        std::map<int, std::array<Ends, 2>> ends; // signed curve -> start / end in walking order, for both sides of a seam
        for (const Seg& g : pool)
        {
            if (deg(g) || ends.count(g.c)) continue;
            const CurveMesh& C = curves.at(std::abs(g.c));
            auto& e = ends[g.c];
            for (int side = 0; side < (seam(g) ? 2 : 1); ++side)
            {
                std::vector<double> uv;
                g_.reparametrizeOnSurface(1, std::abs(g.c), {C.t.front(), C.t.back()}, tag, uv, side);
                if (uv.size() < 4) return;
                e[std::size_t(side)] = {{uv[0], uv[1]}, {uv[2], uv[3]}};
                if (g.c < 0) std::swap(e[std::size_t(side)].a, e[std::size_t(side)].b);
            }
            if (!seam(g)) e[1] = e[0];
        }
        auto uvDist = [](const tri2d::V2& p, const tri2d::V2& q) { return std::hypot(p.u - q.u, p.v - q.v); };
        // smallGap measures in 3D and so also accepts the jump over the period: it counts only for a small step in (u, v)
        auto joined = [&](const tri2d::V2& p, const tri2d::V2& q) {
            return uvDist(p, q) <= tol ||
                   (std::abs(p.u - q.u) < 0.1 * (hi[0] - lo[0]) && std::abs(p.v - q.v) < 0.1 * (hi[1] - lo[1]) && smallGap(tag, p, q));
        };
        // side of g that starts nearer to p; the second pass over a seam takes the side that the first one left (otherwise the
        // chain could turn back on itself at the end of the seam)
        using Taken = std::map<int, unsigned>;
        auto side = [&](const Seg& g, const tri2d::V2& p, const Taken& taken) {
            if (const auto it = taken.find(std::abs(g.c)); it != taken.end()) return 1u - it->second;
            const auto& e = ends.at(g.c);
            return uvDist(e[1].a, p) < uvDist(e[0].a, p) ? 1u : 0u;
        };
        auto continuous = [&](std::vector<Seg> L) {
            const auto k0 = std::find_if(L.begin(), L.end(), [&](const Seg& g) { return !seam(g) && !deg(g); });
            if (k0 == L.end()) return false;
            std::rotate(L.begin(), k0, L.end());
            const tri2d::V2 first = ends.at(L[0].c)[0].a;
            tri2d::V2 at = first;
            bool pole = false;
            Taken taken;
            for (const Seg& g : L)
            {
                if (deg(g)) { pole = true; continue; }
                const unsigned sd = side(g, at, taken);
                const Ends& e = ends.at(g.c)[sd];
                if (!pole && !joined(at, e.a)) return false;
                if (seam(g)) taken.emplace(std::abs(g.c), sd);
                at = e.b, pole = false;
            }
            return pole || joined(at, first);
        };
        // a pole on its own is put into its loop by the caller
        auto good = [&](const std::vector<Seg>& L) { return std::all_of(L.begin(), L.end(), deg) || continuous(L); };
        if (std::all_of(loops.begin(), loops.end(), good)) return;

        std::vector<std::vector<Seg>> out;
        std::vector<char> used(pool.size(), 0);
        Taken taken;
        for (;;)
        {
            std::size_t s = 0;
            while (s < pool.size() && (used[s] || seam(pool[s]) || deg(pool[s]))) ++s;
            if (s == pool.size()) break;
            std::vector<Seg> L{pool[s]};
            used[s] = 1;
            const tri2d::V2 first = ends.at(pool[s].c)[0].a;
            tri2d::V2 at = ends.at(pool[s].c)[0].b;
            bool pole = false;
            while (pole || L.back().b != L.front().a || !joined(at, first))
            {
                // the nearest start in (u, v) at the same node; a pole only where no curve goes on
                std::size_t next = pool.size(), atPole = pool.size();
                double best = 1e300;
                for (std::size_t k = 0; k < pool.size(); ++k)
                {
                    if (used[k] || pool[k].a != L.back().b) continue;
                    if (deg(pool[k])) { if (atPole == pool.size()) atPole = k; continue; }
                    const tri2d::V2 a = ends.at(pool[k].c)[side(pool[k], at, taken)].a;
                    if (const double d = uvDist(a, at); d < best && (pole || joined(at, a))) best = d, next = k;
                }
                if (next == pool.size()) next = atPole;
                if (next == pool.size()) return; // no better chain: the caller reports the face
                used[next] = 1;
                L.push_back(pool[next]);
                pole = deg(pool[next]);
                if (pole) continue;
                const unsigned sd = side(pool[next], at, taken);
                if (seam(pool[next])) taken.emplace(std::abs(pool[next].c), sd);
                at = ends.at(pool[next].c)[sd].b;
            }
            out.push_back(std::move(L));
        }
        if (std::find(used.begin(), used.end(), 0) != used.end()) return;
        loops = std::move(out);
    }

    void run(int tag, const std::map<int, CurveMesh>& curves, const std::map<int, CurveNodes>& cnodes, const tri2d::Options& opt, FaceMesh& R) const
    {
        kern::vectorpair bd;
        g_.getBoundary({{2, tag}}, bd, false, true, false);
        if (bd.empty()) throw std::runtime_error("sinirsiz yuz");
        std::map<int, int> count;
        for (auto& [d, c] : bd) count[std::abs(c)]++;
        std::vector<Seg> pool;
        for (auto& [d, c] : bd)
        {
            const int ac = std::abs(c);
            auto it = curves.find(ac);
            if (it == curves.end()) throw std::runtime_error("egri agi yok: " + std::to_string(ac));
            const auto& ids = cnodes.at(ac).ids;
            if (ids.empty()) throw std::runtime_error("egri dugumleri yok: " + std::to_string(ac));
            pool.push_back({c, c > 0 ? ids.front() : ids.back(), c > 0 ? ids.back() : ids.front()});
        }
        // chain the oriented curves into closed loops
        std::vector<std::vector<Seg>> loops;
        std::vector<char> used(pool.size(), 0);
        // follow the given order while it connects (a closed curve, e.g. a circle between two seam uses, ends where it
        // starts but the loop goes on); close the loop when the order breaks and it is closed; otherwise search
        // a wire whose edges are not stored in order (a Boolean's result): never turn back along the seam just walked while
        // another curve leaves the point, and a rim (closed curve) met at a seam's end belongs to the seam's loop
        auto isSeam = [&](const Seg& g) { return count[std::abs(g.c)] > 1; };
        auto isRim = [&](const Seg& g) { return g.a == g.b && !isSeam(g) && !curves.at(std::abs(g.c)).degenerate; };
        for (size_t s = 0; s < pool.size(); ++s)
        {
            if (used[s]) continue;
            std::vector<Seg> L{pool[s]};
            used[s] = 1;
            size_t at = s;
            for (;;)
            {
                if (at + 1 < pool.size() && !used[at + 1] && pool[at + 1].a == L.back().b)
                {
                    used[++at] = 1, L.push_back(pool[at]);
                    continue;
                }
                size_t next = pool.size();
                if (L.back().b == L.front().a)
                {
                    const bool rim = L.size() == 1 && isRim(L[0]), seam = std::any_of(L.begin(), L.end(), isSeam);
                    for (size_t k = 0; k < pool.size() && next == pool.size(); ++k)
                        if (!used[k] && pool[k].a == L.back().b && ((rim && isSeam(pool[k])) || (seam && isRim(pool[k])))) next = k;
                    if (next == pool.size()) break;
                }
                for (size_t k = 0; k < pool.size() && next == pool.size(); ++k)
                    if (!used[k] && pool[k].a == L.back().b && pool[k].c != -L.back().c) next = k;
                for (size_t k = 0; k < pool.size() && next == pool.size(); ++k)
                    if (!used[k] && pool[k].a == L.back().b) next = k;
                if (next == pool.size()) throw std::runtime_error("sinir dongusu kapanmiyor");
                used[next] = 1, L.push_back(pool[next]), at = next;
            }
            loops.push_back(L);
        }
        auto isDeg = [&](const Seg& g) { return curves.at(std::abs(g.c)).degenerate; };
        rechainInUV(tag, curves, count, pool, loops);
        for (size_t l = 0; l < loops.size(); ++l)
        {
            bool allDeg = true;
            for (auto& g : loops[l]) allDeg = allDeg && isDeg(g);
            if (!allDeg) continue;
            // a pole left alone (the loop through it closed before it): into the loop that passes its point
            bool put = false;
            for (size_t m = 0; m < loops.size() && !put; ++m)
            {
                if (m == l) continue;
                for (size_t k = 0; k < loops[m].size() && !put; ++k)
                    if (loops[m][k].b == loops[l].front().a)
                        loops[m].insert(loops[m].begin() + long(k + 1), loops[l].begin(), loops[l].end()), put = true;
            }
            if (!put) throw std::runtime_error("yalniz kutuptan olusan sinir dongusu");
            loops.erase(loops.begin() + long(l)), --l;
        }
        for (auto& L : loops)
        {
            size_t k0 = 0;
            while (k0 < L.size() && isDeg(L[k0])) ++k0;
            if (k0 == L.size()) throw std::runtime_error("yalniz kutuptan olusan sinir dongusu");
            std::rotate(L.begin(), L.begin() + long(k0), L.end());
        }
        // (u, v) of every loop point from the pcurves; a seam curve (twice in the boundary) takes the side that
        // continues the loop
        std::vector<double> lo, hi;
        g_.getParametrizationBounds(2, tag, lo, hi);
        const double span = std::max(hi[0] - lo[0], hi[1] - lo[1]);
        std::vector<std::vector<tri2d::V2>> uvLoops;
        std::vector<Pole> poles;
        // The side of a seam curve at the start of a loop is read from the next curve below.  Where that is a seam curve
        // as well (a seam made of two or more edges) its side is not known either: such a loop starts with a curve that
        // is used once.
        for (auto& L : loops)
        {
            auto seam = [&](const Seg& s) { return count[std::abs(s.c)] > 1; };
            if (L.size() < 2 || !seam(L[0]) || !seam(L[1])) continue;
            for (std::size_t k = 0; k < L.size(); ++k)
                if (!seam(L[k]) && !isDeg(L[k])) { std::rotate(L.begin(), L.begin() + long(k), L.end()); break; }
        }
        for (auto& L : loops)
        {
            std::vector<tri2d::V2> U;
            tri2d::V2 prev{0, 0};
            bool havePrev = false;
            tri2d::V2 first{0, 0};
            for (size_t k = 0; k < L.size(); ++k)
            {
                const Seg& s = L[k];
                const int ac = std::abs(s.c);
                const CurveMesh& C = curves.at(ac);
                if (C.degenerate)
                {
                    // pole: a straight (u, v) segment from the previous curve's end to the next curve's start, all its
                    // points on the pole's one node; the triangles that collapse on it are dropped below
                    const Seg& nx = L[(k + 1) % L.size()];
                    const CurveMesh& N = curves.at(std::abs(nx.c));
                    if (N.degenerate) throw std::runtime_error("ardisik iki kutup egrisi");
                    std::vector<double> t1{nx.c > 0 ? N.t.front() : N.t.back()}, u1;
                    g_.reparametrizeOnSurface(1, std::abs(nx.c), t1, tag, u1, 0);
                    if (count[std::abs(nx.c)] > 1)
                    {
                        std::vector<double> u2;
                        g_.reparametrizeOnSurface(1, std::abs(nx.c), t1, tag, u2, 1);
                        if (std::hypot(u2[0] - prev.u, u2[1] - prev.v) < std::hypot(u1[0] - prev.u, u1[1] - prev.v)) u1 = u2;
                    }
                    // subdivisions: the 3D length of the parallel to the pole one boundary step inside the face (the
                    // first row of triangles) over the size at the pole
                    int n = 1;
                    if (!U.empty())
                    {
                        const double ou = U.back().u - prev.u, ov = U.back().v - prev.v;
                        std::vector<double> par, xx;
                        const int m = 32;
                        for (int i = 0; i <= m; ++i)
                            par.push_back(prev.u + (u1[0] - prev.u) * i / m + ou), par.push_back(prev.v + (u1[1] - prev.v) * i / m + ov);
                        g_.getValue(2, tag, par, xx);
                        double L = 0;
                        for (int i = 0; i < m; ++i)
                            L += dist({xx[3 * std::size_t(i)], xx[3 * std::size_t(i) + 1], xx[3 * std::size_t(i) + 2]},
                                      {xx[3 * std::size_t(i) + 3], xx[3 * std::size_t(i) + 4], xx[3 * std::size_t(i) + 5]});
                        std::vector<double> xp;
                        g_.getValue(2, tag, {prev.u, prev.v}, xp);
                        const double hp = h_(2, tag, {xp[0], xp[1], xp[2]}, 0.0);
                        n = std::clamp(int(std::lround(L / std::max(hp, 1e-300))), 1, 400);
                        // the metric within one row of the pole is the first row's (pole: no metric of its own)
                        Pole P;
                        P.a = prev, P.b = {u1[0], u1[1]};
                        const double lu = P.b.u - P.a.u, lv = P.b.v - P.a.v, ll = std::hypot(lu, lv);
                        if (ll > 0)
                        {
                            P.t = {lu / ll, lv / ll};
                            P.n = {-P.t.v, P.t.u};
                            if (P.n.u * ou + P.n.v * ov < 0) P.n = {-P.n.u, -P.n.v};
                            P.len = ll, P.depth = std::abs(P.n.u * ou + P.n.v * ov);
                            if (P.depth > 0) poles.push_back(P);
                        }
                    }
                    const std::size_t pole = cnodes.at(ac).ids.front();
                    for (int i = 0; i < n; ++i)
                    {
                        U.push_back({prev.u + (u1[0] - prev.u) * i / n, prev.v + (u1[1] - prev.v) * i / n});
                        R.bnd.push_back(pole);
                    }
                    prev = {u1[0], u1[1]};
                    continue;
                }
                std::vector<double> uv0, uv1;
                g_.reparametrizeOnSurface(1, ac, C.t, tag, uv0, 0);
                if (count[ac] > 1) g_.reparametrizeOnSurface(1, ac, C.t, tag, uv1, 1);
                auto pick = [&](const std::vector<double>& uv) {
                    std::vector<tri2d::V2> o(C.t.size());
                    for (size_t i = 0; i < o.size(); ++i) o[i] = {uv[2 * i], uv[2 * i + 1]};
                    if (s.c < 0) std::reverse(o.begin(), o.end());
                    return o;
                };
                std::vector<tri2d::V2> A = pick(uv0);
                if (!uv1.empty())
                {
                    std::vector<tri2d::V2> B = pick(uv1);
                    tri2d::V2 ref = prev;
                    if (!havePrev) // first curve of the loop is a seam: decide by the next curve's start
                    {
                        const Seg& nx = L[(k + 1) % L.size()];
                        std::vector<double> t1{curves.at(std::abs(nx.c)).t.front()}, u1;
                        if (nx.c < 0) t1 = {curves.at(std::abs(nx.c)).t.back()};
                        g_.reparametrizeOnSurface(1, std::abs(nx.c), t1, tag, u1, 0);
                        ref = {u1[0], u1[1]};
                        auto dB = [&](const std::vector<tri2d::V2>& V) { return std::hypot(V.back().u - ref.u, V.back().v - ref.v); };
                        if (dB(B) < dB(A)) A.swap(B);
                    }
                    else
                    {
                        auto dF = [&](const std::vector<tri2d::V2>& V) { return std::hypot(V.front().u - ref.u, V.front().v - ref.v); };
                        if (dF(B) < dF(A)) A.swap(B);
                    }
                }
                if (havePrev && std::hypot(A.front().u - prev.u, A.front().v - prev.v) > 1e-6 * std::max(span, 1e-300) && !smallGap(tag, prev, A.front()))
                    throw std::runtime_error("sinir dongusu (u, v)'de kopuk (egri " + std::to_string(ac) + ")");
                if (!havePrev) first = A.front();
                for (size_t i = 0; i + 1 < A.size(); ++i) U.push_back(A[i]);
                for (size_t i = 0; i + 1 < A.size(); ++i)
                {
                    const auto& ids = cnodes.at(ac).ids;
                    R.bnd.push_back(s.c > 0 ? ids[i] : ids[ids.size() - 1 - i]);
                }
                prev = A.back();
                havePrev = true;
            }
            if (std::hypot(prev.u - first.u, prev.v - first.v) > 1e-6 * std::max(span, 1e-300) && !smallGap(tag, prev, first))
                throw std::runtime_error("sinir dongusu (u, v)'de kapanmiyor (periyodik yuz, dikissiz?)");
            uvLoops.push_back(std::move(U));
        }
        // boundary sizes for MeshSizeExtendFromBoundary: mean length of the two boundary segments at each point
        std::vector<P3> bx;
        {
            std::vector<double> flat;
            for (auto& U : uvLoops)
                for (auto& p : U) flat.push_back(p.u), flat.push_back(p.v);
            std::vector<double> xx;
            g_.getValue(2, tag, flat, xx);
            for (size_t i = 0; i + 2 < xx.size(); i += 3) bx.push_back({xx[i], xx[i + 1], xx[i + 2]});
        }
        std::vector<double> bh(bx.size(), 0);
        {
            size_t base = 0;
            for (auto& U : uvLoops)
            {
                const size_t n = U.size();
                // a segment far shorter than the loop's longest is a pole's (its points coincide in 3D up to rounding)
                double lmax = 0;
                for (size_t i = 0; i < n; ++i) lmax = std::max(lmax, dist(bx[base + i], bx[base + (i + 1) % n]));
                for (size_t i = 0; i < n; ++i)
                {
                    double a = dist(bx[base + i], bx[base + (i + 1) % n]), b = dist(bx[base + i], bx[base + (i + n - 1) % n]);
                    if (a < 1e-9 * lmax) a = 0;
                    if (b < 1e-9 * lmax) b = 0;
                    bh[base + i] = a > 0 && b > 0 ? 0.5 * (a + b) : std::max(a, b);
                }
                // pole points (zero-length segments on both sides): the size of the nearest point with one
                for (int sweep = 0; sweep < int(n); ++sweep)
                {
                    bool left = false;
                    for (size_t i = 0; i < n; ++i)
                        if (!(bh[base + i] > 0))
                        {
                            const double l = bh[base + (i + n - 1) % n], r = bh[base + (i + 1) % n];
                            if (l > 0 || r > 0) bh[base + i] = std::max(l, r);
                            else left = true;
                        }
                    if (!left) break;
                }
                base += n;
            }
        }
        BoundaryInterp ext;
        if (h_.extendFromBoundary)
        {
            tri2d::Mesher bm;
            tri2d::Options bo;
            bo.acceptRadius = 1e300;
            bo.smoothIters = 0;
            bo.rescueQuality = -1; // boundary points only
            std::vector<double> bd, buv;
            auto r = bm.run(uvLoops, [&](double u, double v) { // first fundamental form: Delaunay as on the surface
                derivNoPole(tag, u, v, lo, hi, poles, bd, buv);
                return firstForm(bd, 1.0);
            }, bo);
            if (!r.error.empty()) throw std::runtime_error("sinir ucgenlemesi: " + r.error);
            ext.build(r, bh);
        }
        // the metric: first fundamental form / h^2
        std::vector<double> x, k, d, uvS, uvP(2);
        auto metric = [&](double u, double v) {
            k.clear();
            derivNoPole(tag, u, v, lo, hi, poles, d, uvS);
            uvP[0] = u, uvP[1] = v;
            g_.getValue(2, tag, uvP, x);
            if (h_.fromCurvature > 0) g_.getCurvature(2, tag, uvP, k);
            const double ext0 = h_.extendFromBoundary ? ext.at(u, v) : 0;
            const double h = h_(2, tag, {x[0], x[1], x[2]}, k.empty() ? 0.0 : k[0], ext0);
            return firstForm(d, 1 / (h * h));
        };
        tri2d::Mesher m;
        tri2d::Options o2 = opt;
        if (std::getenv("MIMESH_METRIK_ORT")) o2.sizeMean = false; // the old rule (mean of the metrics), for comparison
        tri2d::Result r = m.run(uvLoops, metric, o2);
        if (!r.error.empty()) throw std::runtime_error(r.error);
        if (const char* dd = std::getenv("MIMESH_YUZ_DUMP"))
            if (std::atoi(dd) == tag)
            {
                for (size_t i = 0; i < bh.size(); ++i) std::fprintf(stderr, "[YUZDUMP] sinir %zu x=%.3f %.3f %.3f bh=%.4f\n", i, bx[i][0], bx[i][1], bx[i][2], bh[i]);
                for (size_t i = r.nBoundary; i < r.pts.size(); ++i)
                {
                    std::vector<double> x;
                    g_.getValue(2, tag, {r.pts[i].u, r.pts[i].v}, x);
                    const double e0 = h_.extendFromBoundary ? ext.at(r.pts[i].u, r.pts[i].v) : 0;
                    std::fprintf(stderr, "[YUZDUMP] ic x=%.3f %.3f %.3f ext=%.4f h=%.4f\n", x[0], x[1], x[2], e0, h_(2, tag, {x[0], x[1], x[2]}, 0.0, e0));
                }
            }
        R.nB = r.nBoundary;
        R.uv = r.pts;
        R.tri.clear();
        for (const auto& t : r.tris)
        {
            auto id = [&](int i) { return std::size_t(i) < R.nB ? R.bnd[std::size_t(i)] : std::size_t(0) - 1 - std::size_t(i); };
            if (id(t[0]) == id(t[1]) || id(t[1]) == id(t[2]) || id(t[2]) == id(t[0])) continue; // collapsed on a pole
            R.tri.push_back(t);
        }
        if (R.tri.empty()) throw std::runtime_error("yuzde ucgen kalmadi");
        // orientation: the triangles follow the face normal (getNormal: outward side of the face as used in the model);
        // tri2d gives them ccw in (u, v), i.e. along du x dv
        {
            const auto& c = R.uv[R.tri.front()[0]];
            std::vector<double> d, n;
            g_.getDerivative(2, tag, {c.u, c.v}, d);
            g_.getNormal(tag, {c.u, c.v}, n);
            const double cx = d[1] * d[5] - d[2] * d[4], cy = d[2] * d[3] - d[0] * d[5], cz = d[0] * d[4] - d[1] * d[3];
            if (cx * n[0] + cy * n[1] + cz * n[2] < 0)
                for (auto& t : R.tri) std::swap(t[1], t[2]);
        }
        std::vector<double> flat;
        for (size_t i = R.nB; i < R.uv.size(); ++i) flat.push_back(R.uv[i].u), flat.push_back(R.uv[i].v);
        std::vector<double> xx;
        if (!flat.empty()) g_.getValue(2, tag, flat, xx);
        R.x.resize(R.uv.size() - R.nB);
        for (size_t i = 0; i < R.x.size(); ++i) R.x[i] = {xx[3 * i], xx[3 * i + 1], xx[3 * i + 2]};
    }

    // linear interpolation of the boundary sizes over the boundary triangulation (grid-bucketed locator)
    struct BoundaryInterp
    {
        std::vector<tri2d::V2> p;
        std::vector<std::array<int, 3>> t;
        std::vector<double> h;
        double u0 = 0, v0 = 0, du = 1, dv = 1;
        int nx = 1, ny = 1;
        std::vector<std::vector<int>> grid;
        void build(const tri2d::Result& r, const std::vector<double>& bh)
        {
            p = r.pts, t = r.tris;
            h.assign(p.size(), 0);
            for (size_t i = 0; i < bh.size() && i < p.size(); ++i) h[i] = bh[i];
            double u1 = -1e300, v1 = -1e300;
            u0 = v0 = 1e300;
            for (auto& q : p) u0 = std::min(u0, q.u), v0 = std::min(v0, q.v), u1 = std::max(u1, q.u), v1 = std::max(v1, q.v);
            nx = ny = std::max(1, int(std::sqrt(double(t.size()) / 2)));
            du = std::max((u1 - u0) / nx, 1e-300), dv = std::max((v1 - v0) / ny, 1e-300);
            grid.assign(size_t(nx) * ny, {});
            for (size_t k = 0; k < t.size(); ++k)
            {
                double a0 = 1e300, a1 = -1e300, b0 = 1e300, b1 = -1e300;
                for (int j = 0; j < 3; ++j) a0 = std::min(a0, p[t[k][j]].u), a1 = std::max(a1, p[t[k][j]].u), b0 = std::min(b0, p[t[k][j]].v), b1 = std::max(b1, p[t[k][j]].v);
                for (int i = cl(int((a0 - u0) / du), nx); i <= cl(int((a1 - u0) / du), nx); ++i)
                    for (int j = cl(int((b0 - v0) / dv), ny); j <= cl(int((b1 - v0) / dv), ny); ++j) grid[size_t(j) * nx + i].push_back(int(k));
            }
        }
        static int cl(int i, int n) { return std::min(std::max(i, 0), n - 1); }
        double at(double u, double v) const
        {
            if (t.empty()) return 0;
            const auto& cell = grid[size_t(cl(int((v - v0) / dv), ny)) * nx + cl(int((u - u0) / du), nx)];
            double best = -1e300, val = 0;
            for (int k : cell)
            {
                const auto &a = p[t[k][0]], &b = p[t[k][1]], &c = p[t[k][2]];
                const double A = tri2d::detail::orient(a, b, c);
                if (A == 0) continue;
                const double l0 = tri2d::detail::orient({u, v}, b, c) / A, l1 = tri2d::detail::orient(a, {u, v}, c) / A, l2 = 1 - l0 - l1;
                const double m = std::min({l0, l1, l2});
                if (m > best) best = m, val = l0 * h[t[k][0]] + l1 * h[t[k][1]] + l2 * h[t[k][2]];
                if (m >= 0) break;
            }
            return val;
        }
    };
};
} // namespace pm::mimesh
