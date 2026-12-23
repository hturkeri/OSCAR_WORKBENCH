// bl_gen_tests.cpp - tests of the boundary-layer generator (pm_bl.hpp) on synthetic triangulated surfaces: no Gmsh,
// no CAD file; the CAD projection is a plane-projection callback.  Geometry tests of the prism stage that runs
// BEFORE any tet exists: surface checks, flat plate (uniform / aspect-ratio / transition profiles), junction columns,
// narrow gap (fit, floor, keep-first-height), unit change.
//   g++ -O2 -std=c++17 -I. tests/cpp/bl_gen_tests.cpp -o bl_gen_tests && ./bl_gen_tests
#include "pm_bl.hpp"

#include <cstdio>
#include <map>
#include <string>

using blm::V3;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-50s | %-52s | exp %-20.12g | act %-20.12g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-50s | %-52s | exp %-20s | act %-20s | tol %-8s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)", "exact",
                ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

// box [0,Lx] x [0,Ly] x [0,Lz], n cells per direction, every face split into triangles; face tags: 1 z=0 (bottom),
// 2 z=Lz (top), 3 y=0, 4 y=Ly, 5 x=0, 6 x=Lx.  blFaces: tags that carry layers.  Triangle orientation is arbitrary
// on purpose (alternating): checkSurface must orient them.
struct Box3
{
    bl::Surface s;
    double L[3];
    int n[3];
};
static Box3 makeBox(double Lx, double Ly, double Lz, int nx, int ny, int nz, const std::vector<int>& blFaces, V3 shift = {0, 0, 0})
{
    Box3 b;
    b.L[0] = Lx, b.L[1] = Ly, b.L[2] = Lz, b.n[0] = nx, b.n[1] = ny, b.n[2] = nz;
    std::map<std::array<int, 3>, int> id;
    auto node = [&](int i, int j, int k) {
        auto it = id.find({i, j, k});
        if (it != id.end()) return it->second;
        const int v = int(b.s.x.size());
        id[{i, j, k}] = v;
        b.s.x.push_back(V3{Lx * i / nx, Ly * j / ny, Lz * k / nz} + shift);
        const int onB = (i == 0 || i == nx) + (j == 0 || j == ny) + (k == 0 || k == nz);
        b.s.nodeDim.push_back(onB == 3 ? 0 : onB == 2 ? 1 : 2);
        b.s.nodeTag.push_back(onB == 1 ? (k == 0 ? 1 : k == nz ? 2 : j == 0 ? 3 : j == ny ? 4 : i == 0 ? 5 : 6) : 1);
        return v;
    };
    auto quad = [&](int a, int c, int d, int e, int tag, int flip) {
        const bool isBL = std::find(blFaces.begin(), blFaces.end(), tag) != blFaces.end();
        std::array<int, 3> t1 = {a, c, d}, t2 = {a, d, e};
        if (flip) std::swap(t1[1], t1[2]);
        for (auto& t : {t1, t2}) b.s.tri.push_back(t), b.s.triPatch.push_back(tag - 1), b.s.triFace.push_back(tag), b.s.triBL.push_back(isBL);
    };
    for (int i = 0; i < nx; ++i)
        for (int j = 0; j < ny; ++j)
        {
            quad(node(i, j, 0), node(i + 1, j, 0), node(i + 1, j + 1, 0), node(i, j + 1, 0), 1, (i + j) & 1);
            quad(node(i, j, nz), node(i + 1, j, nz), node(i + 1, j + 1, nz), node(i, j + 1, nz), 2, (i + j) & 1);
        }
    for (int i = 0; i < nx; ++i)
        for (int k = 0; k < nz; ++k)
        {
            quad(node(i, 0, k), node(i + 1, 0, k), node(i + 1, 0, k + 1), node(i, 0, k + 1), 3, (i + k) & 1);
            quad(node(i, ny, k), node(i + 1, ny, k), node(i + 1, ny, k + 1), node(i, ny, k + 1), 4, (i + k) & 1);
        }
    for (int j = 0; j < ny; ++j)
        for (int k = 0; k < nz; ++k)
        {
            quad(node(0, j, k), node(0, j + 1, k), node(0, j + 1, k + 1), node(0, j, k + 1), 5, (j + k) & 1);
            quad(node(nx, j, k), node(nx, j + 1, k), node(nx, j + 1, k + 1), node(nx, j, k + 1), 6, (j + k) & 1);
        }
    return b;
}
static bl::CadProjector planeProjector(const Box3& b, V3 shift = {0, 0, 0})
{
    const double Lx = b.L[0], Ly = b.L[1], Lz = b.L[2];
    return [=](int dim, int tag, V3& p) {
        if (dim != 2) return true;
        if (tag == 1) p.z = shift.z;
        else if (tag == 2) p.z = Lz + shift.z;
        else if (tag == 3) p.y = shift.y;
        else if (tag == 4) p.y = Ly + shift.y;
        else if (tag == 5) p.x = shift.x;
        else p.x = Lx + shift.x;
        return true;
    };
}

// closed prism: convex polygon (y, z) extruded along x over [0, Lx]; polygon edge k -> face tag k + 1 (layers), caps
// tags 100 / 101 (layers too: a closed layer wall, no junctions).  Every polygon edge is split into pieces of about h, the x direction into nx pieces.
static bl::Surface makeExtrusion(const std::vector<std::array<double, 2>>& poly, double Lx, int nx, double h)
{
    bl::Surface s;
    std::vector<std::array<double, 2>> ring; // subdivided polygon
    std::vector<int> ringTag;
    for (size_t k = 0; k < poly.size(); ++k)
    {
        const auto a = poly[k], b = poly[(k + 1) % poly.size()];
        const int m = std::max(1, int(std::lround(std::hypot(b[0] - a[0], b[1] - a[1]) / h)));
        for (int i = 0; i < m; ++i) ring.push_back({a[0] + (b[0] - a[0]) * i / m, a[1] + (b[1] - a[1]) * i / m}), ringTag.push_back(int(k) + 1);
    }
    const int nr = int(ring.size());
    for (int i = 0; i <= nx; ++i)
        for (int j = 0; j < nr; ++j) s.x.push_back(V3{Lx * i / nx, ring[j][0], ring[j][1]}), s.nodeDim.push_back(2), s.nodeTag.push_back(ringTag[j]);
    auto id = [&](int i, int j) { return i * nr + (j % nr); };
    for (int i = 0; i < nx; ++i)
        for (int j = 0; j < nr; ++j)
        {
            const int t = ringTag[j];
            for (auto tr : {std::array<int, 3>{id(i, j), id(i + 1, j), id(i + 1, j + 1)}, std::array<int, 3>{id(i, j), id(i + 1, j + 1), id(i, j + 1)}})
                s.tri.push_back(tr), s.triPatch.push_back(0), s.triFace.push_back(t), s.triBL.push_back(1);
        }
    double cy = 0, cz = 0;
    for (auto& p : ring) cy += p[0] / nr, cz += p[1] / nr;
    for (int e = 0; e < 2; ++e)
    {
        const int c = int(s.x.size());
        s.x.push_back(V3{e ? Lx : 0.0, cy, cz}), s.nodeDim.push_back(2), s.nodeTag.push_back(100 + e);
        for (int j = 0; j < nr; ++j)
            s.tri.push_back({c, id(e ? nx : 0, j), id(e ? nx : 0, j + 1)}), s.triPatch.push_back(1), s.triFace.push_back(100 + e), s.triBL.push_back(1);
    }
    return s;
}
// largest |dT|/d of the requested totals over the edges of the BL triangles
static double maxSlope(const bl::Surface& s, const bl::Result& R)
{
    double m = 0;
    for (size_t t = 0; t < s.tri.size(); ++t)
        if (s.triBL[t])
            for (int e = 0; e < 3; ++e)
            {
                const int a = s.tri[t][e], b = s.tri[t][(e + 1) % 3];
                const double d = blm::norm(s.x[a] - s.x[b]);
                m = std::max(m, std::abs(R.col[R.colOf[a]].totalReq() - R.col[R.colOf[b]].totalReq()) / d);
            }
    return m;
}

int main()
{
    std::printf("=== 1. surface preparation checks [2]\n");
    {
        Box3 b = makeBox(4, 3, 2, 4, 3, 2, {1});
        bl::SurfaceCheck c = bl::checkSurface(b.s, 1e-9);
        checkTrue("closed box: valid closed oriented surface", "4 x 3 x 2 box, triangles given with mixed orientation", "ok, 1 shell", c.ok() && c.nShells == 1 && c.closed && c.orientable);
        check("enclosed volume", "box 4 x 3 x 2", 24.0, c.volume, 1e-12);
        checkTrue("mixed input orientation was made consistent", "alternately flipped triangles", "flips > 0", c.nFlipped > 0);
        bool inwardOk = true;
        for (size_t t = 0; t < b.s.tri.size(); ++t)
        {
            const V3 cen = (1.0 / 3.0) * (b.s.x[b.s.tri[t][0]] + b.s.x[b.s.tri[t][1]] + b.s.x[b.s.tri[t][2]]);
            inwardOk = inwardOk && blm::dot(b.s.inward(int(t)), V3{2, 1.5, 1} - cen) > 0;
        }
        checkTrue("normals point into the fluid", "every triangle normal vs the box centre", "all inward", inwardOk);
        Box3 open = makeBox(4, 3, 2, 4, 3, 2, {1});
        open.s.tri.pop_back(), open.s.triPatch.pop_back(), open.s.triFace.pop_back(), open.s.triBL.pop_back();
        c = bl::checkSurface(open.s, 1e-9);
        checkTrue("missing triangle: free edges reported, not ok", "one triangle removed", "3 free edges", !c.ok() && c.nFreeEdges == 3 && !c.closed);
        Box3 dup = makeBox(4, 3, 2, 4, 3, 2, {1});
        dup.s.tri.push_back(dup.s.tri[0]), dup.s.triPatch.push_back(0), dup.s.triFace.push_back(1), dup.s.triBL.push_back(1);
        c = bl::checkSurface(dup.s, 1e-9);
        checkTrue("duplicate triangle reported", "triangle 0 twice", "1 duplicate, non-manifold edges", !c.ok() && c.nDuplicateTris == 1 && c.nNonManifoldEdges == 3);
        Box3 deg = makeBox(4, 3, 2, 4, 3, 2, {1});
        deg.s.x[deg.s.tri[0][1]] = deg.s.x[deg.s.tri[0][0]];
        c = bl::checkSurface(deg.s, 1e-9);
        checkTrue("degenerate triangles and coincident nodes reported", "one node moved onto another", "degenerate > 0, coincident = 1", !c.ok() && c.nDegenerateTris > 0 && c.nCoincidentNodes == 1);
        // a hole in the fluid: small box inside a large one -> the inner shell is oriented the other way
        Box3 outer = makeBox(10, 10, 10, 2, 2, 2, {}), inner = makeBox(2, 2, 2, 1, 1, 1, {}, {4, 4, 4});
        const int off = int(outer.s.x.size());
        for (auto& p : inner.s.x) outer.s.x.push_back(p);
        for (auto t : inner.s.tri) outer.s.tri.push_back({t[0] + off, t[1] + off, t[2] + off}), outer.s.triPatch.push_back(0), outer.s.triFace.push_back(7), outer.s.triBL.push_back(0);
        c = bl::checkSurface(outer.s, 1e-9);
        check("region information: fluid volume = outer - hole", "10^3 box with a 2^3 hole", 992.0, c.volume, 1e-10);
        checkTrue("the hole shell is recognised", "2 shells", "1 inner shell", c.nShells == 2 && c.nInnerShells == 1 && c.ok());
        const size_t tHole = outer.s.tri.size() - 1;
        const V3 cen = (1.0 / 3.0) * (outer.s.x[outer.s.tri[tHole][0]] + outer.s.x[outer.s.tri[tHole][1]] + outer.s.x[outer.s.tri[tHole][2]]);
        checkTrue("hole surface normals point into the fluid (away from the hole)", "triangle of the inner shell", "outward of the hole", blm::dot(outer.s.inward(int(tHole)), cen - V3{5, 5, 5}) > 0);
    }

    std::printf("=== 2. flat plate: BL on the bottom of a box, side faces are other boundaries [3, 11, 14, 15]\n");
    for (int mode = 0; mode < 3; ++mode)
    {
        Box3 b = makeBox(8, 6, 5, 8, 6, 5, {1});
        bl::checkSurface(b.s, 1e-9);
        bl::Params P;
        P.N = 3, P.growth = 1.2;
        P.mode = mode == 0 ? bl::Mode::FirstHeight : mode == 1 ? bl::Mode::AspectRatio : bl::Mode::Transition;
        P.value = mode == 0 ? 0.1 : mode == 1 ? 5.294117647058823 : 0.272;
        bl::Generator g(b.s, P, planeProjector(b));
        const bl::Result R = g.run();
        const std::string mn = bl::modeName(P.mode);
        checkTrue("flat plate (" + mn + "): stage succeeds", "8 x 6 x 5 box, unit cells", "ok", R.ok);
        if (!R.ok) { std::printf("   error: %s\n", R.error.c_str()); continue; }
        double errH = 0, errDir = 0, errSide = 0, errGrow = 0, errSep = 0;
        int nFull = 0;
        for (auto& c : R.col)
        {
            const double h1 = mode == 0 ? 0.1 : mode == 1 ? c.base.Lb / 5.294117647058823 : 0.272 * c.base.Lb / 1.44;
            const bl::ColumnMeasure m = bl::measure(c.pos, c.cand.d);
            nFull += c.n == 3;
            for (int k = 0; k < 3; ++k) errH = std::max(errH, std::abs(m.normal[k] - h1 * std::pow(1.2, k)));
            for (int k = 0; k < 2; ++k) errGrow = std::max(errGrow, std::abs(m.path[k + 1] / m.path[k] - 1.2));
            errDir = std::max(errDir, std::abs(c.cand.d.z - 1));
            errSep = std::max(errSep, std::abs(m.pathTotal - m.normalTotal) + std::abs(m.pathTotal - m.endToEnd));
            const V3 top = c.pos[3], w = b.s.x[c.node];
            // junction columns stay on the side planes; interior columns go straight up
            errSide = std::max(errSide, std::abs(top.x - w.x) + std::abs(top.y - w.y));
        }
        checkTrue("flat plate (" + mn + "): all columns have 3 layers", std::to_string(R.col.size()) + " columns", "all", nFull == int(R.col.size()));
        check("flat plate (" + mn + "): wall-normal heights = ideal profile", "max |t_i - h1 r^(i-1)| over columns and layers", 0, errH, 1e-12);
        check("flat plate (" + mn + "): growth ratio of every column", "max |d_(i+1)/d_i - 1.2|", 0, errGrow, 1e-12);
        check("flat plate (" + mn + "): wall normal", "max |n_wall.z - 1|", 0, errDir, 1e-12);
        check("flat plate (" + mn + "): path = normal = end-to-end on a flat wall", "max difference of the three totals", 0, errSep, 1e-12);
        check("flat plate (" + mn + "): columns are perpendicular, sides stay on their planes", "max tangential offset of a column top", 0, errSide, 1e-12);
        // the neighbouring boundaries follow: no inverted side triangle, core boundary closed
        bl::Surface core = b.s;
        core.x = R.core;
        const bl::SurfaceCheck cc = bl::checkSurface(core, 1e-12);
        double T = 0;
        for (auto& c : R.col) T = std::max(T, c.total());
        checkTrue("flat plate (" + mn + "): core boundary is a closed valid surface", "top front + adapted sides", "ok", cc.ok());
        if (mode == 0) check("flat plate (firstHeight): core volume = box - layer slab", "8 x 6 x (5 - 0.364)", 8 * 6 * (5 - 0.364), cc.volume, 1e-9);
        if (mode == 0) check("flat plate (firstHeight): prism volume = slab", "8 x 6 x 0.364", 8 * 6 * 0.364, R.prismVolume, 1e-9);
    }
    {
        // layerJunctionThinning: a per-node factor on the requested total (same layers, proportional heights), the
        // thickness ramp spreads it to the neighbours without a step; an empty factor list changes nothing
        Box3 b = makeBox(8, 6, 5, 8, 6, 5, {1});
        bl::checkSurface(b.s, 1e-9);
        bl::Params P;
        P.N = 3, P.growth = 1.2, P.mode = bl::Mode::FirstHeight, P.value = 0.1;
        int mid = -1;
        for (size_t v = 0; v < b.s.x.size(); ++v)
            if (b.s.x[v].x == 4 && b.s.x[v].y == 3 && b.s.x[v].z == 0) mid = int(v);
        bl::Generator g0(b.s, P, planeProjector(b));
        const bl::Result R0 = g0.run();
        bl::Params P1 = P;
        P1.thinFactor.assign(b.s.x.size(), 1.0);
        P1.thinFactor[size_t(mid)] = 0.5;
        bl::Generator g1(b.s, P1, planeProjector(b));
        const bl::Result R1 = g1.run();
        checkTrue("junction thinning: stage succeeds", "8 x 6 plate, factor 0.5 at (4, 3, 0)", "ok", R0.ok && R1.ok && mid >= 0);
        if (R0.ok && R1.ok && mid >= 0)
        {
            const bl::Column& c = R1.col[size_t(R1.colOf[size_t(mid)])];
            check("junction thinning: total of the thinned column", "0.5 x 0.364", 0.5 * 0.364, c.total(), 1e-12);
            check("junction thinning: layers kept", "column at the seed", 3, c.n, 0);
            check("junction thinning: proportional heights (growth kept)", "h_3 / h_1", 1.44, c.h[2] / c.h[0], 1e-12);
            checkTrue("junction thinning: column flagged", "reason junction-thinning, 1 column counted", "flag",
                      (c.reasons & bl::R_Junction) != 0 && R1.nJunctionThinned == 1);
            double slope = 0, farDiff = 0;
            for (size_t t = 0; t < b.s.tri.size(); ++t)
                if (b.s.triBL[t])
                    for (int e = 0; e < 3; ++e)
                    {
                        const int a = b.s.tri[t][e], d = b.s.tri[t][(e + 1) % 3];
                        slope = std::max(slope, std::abs(R1.col[size_t(R1.colOf[size_t(a)])].total() - R1.col[size_t(R1.colOf[size_t(d)])].total()) /
                                                    blm::norm(b.s.x[size_t(a)] - b.s.x[size_t(d)]));
                    }
            for (size_t i = 0; i < R1.col.size(); ++i)
                if (blm::norm(b.s.x[size_t(R1.col[i].node)] - b.s.x[size_t(mid)]) > 1.0)
                    farDiff = std::max(farDiff, std::abs(R1.col[i].total() - R0.col[i].total()));
            checkTrue("junction thinning: no step (|dT|/d <= ramp 0.3)", "over the wall edges", "<= 0.3", slope <= 0.3 + 1e-12);
            // squeezeEnd: nothing squeezed by the validity rounds on a flat plate -> the same columns as without it
            bl::Params P2 = P;
            P2.squeezeEnd = 0.35;
            bl::Generator g2(b.s, P2, planeProjector(b));
            const bl::Result R2 = g2.run();
            bool same = R2.ok && R2.col.size() == R0.col.size() && R2.nSqueezeEnded == 0 && R2.prismVolume == R0.prismVolume;
            for (size_t i = 0; same && i < R2.col.size(); ++i)
                for (size_t k = 0; same && k < R2.col[i].pos.size(); ++k)
                    same = blm::norm(R2.col[i].pos[k] - R0.col[i].pos[k]) == 0;
            checkTrue("junction thinning: squeezeEnd without squeezed columns", "flat plate, squeezeEnd 0.35", "identical", same);
            // v33 squeezeCount: read only - the columns squeezeEnd would end are counted, the columns are those without it
            bl::Params P3 = P;
            P3.squeezeCount = 0.35;
            bl::Generator g3(b.s, P3, planeProjector(b));
            const bl::Result R3 = g3.run();
            bool same3 = R3.ok && R3.col.size() == R0.col.size() && R3.prismVolume == R0.prismVolume && R3.nSqueezeEnded == 0;
            for (size_t i = 0; same3 && i < R3.col.size(); ++i)
                for (size_t k = 0; same3 && k < R3.col[i].pos.size(); ++k)
                    same3 = blm::norm(R3.col[i].pos[k] - R0.col[i].pos[k]) == 0 && R3.col[i].reasons == R0.col[i].reasons;
            checkTrue("junction thinning: squeezeCount changes no column", "flat plate, squeezeCount 0.35", "identical", same3);
            check("junction thinning: squeezeCount = what squeezeEnd ended", "flat plate", double(R2.nSqueezeEnded), double(R3.nSqueezeWouldEnd), 0);
            check("junction thinning: not counted without squeezeCount", "flat plate", -1, double(R0.nSqueezeWouldEnd), 0);
            check("junction thinning: columns beyond the ramp unchanged", "farther than 0.182/0.3 from the seed", 0, farDiff, 0);
        }
    }
    {
        // aspect-ratio mode uses the LOCAL base size: a graded plate gives graded heights
        Box3 b = makeBox(8, 6, 5, 8, 6, 5, {1});
        for (auto& p : b.s.x) p.x = 8 * std::pow(p.x / 8, 1.6); // stretch in x: cell sizes vary
        bl::checkSurface(b.s, 1e-9);
        bl::Params P;
        P.N = 3, P.growth = 1.2, P.mode = bl::Mode::AspectRatio, P.value = 5.294117647058823;
        bl::Generator g(b.s, P, planeProjector(b));
        const bl::Result R = g.run();
        double err = 0, lmin = 1e300, lmax = 0;
        for (auto& c : R.col)
        {
            if (c.reasons) continue;
            err = std::max(err, std::abs(c.hReq[0] * 5.294117647058823 / c.base.Lb - 1));
            lmin = std::min(lmin, c.base.Lb), lmax = std::max(lmax, c.base.Lb);
        }
        check("graded plate: h1 A1 / L_b = 1 at every column", "x-stretched plate, L_b varies", 0, R.ok ? err : 1, 1e-13);
        checkTrue("graded plate: L_b really varies (not a global size)", "L_b max / min", "> 1.5", R.ok && lmax / lmin > 1.5);
    }

    std::printf("=== 3. narrow gap between two walls with layers [18, 19]\n");
    {
        // plates z = 0 and z = D, both with layers; firstHeight 0.2, N = 3, r = 1.2 -> T = 0.728 per side
        auto run = [&](double D, bl::Params P, bl::Result& R) {
            Box3 b = makeBox(8, 6, D, 8, 6, 1, {1, 2});
            bl::checkSurface(b.s, 1e-9);
            P.N = 3, P.growth = 1.2, P.mode = bl::Mode::FirstHeight, P.value = 0.2;
            bl::Generator g(b.s, P, planeProjector(b));
            R = g.run();
            return b;
        };
        bl::Params P;
        P.gapClearance = 0.2; // c as a length
        bl::Result R;
        run(4.0, P, R);
        int nReq = 0;
        for (auto& c : R.col) nReq += c.n == 3 && !c.reasons && std::abs(c.total() - 0.728) < 1e-12;
        checkTrue("wide gap (D = 4): no compression", "T_sum = 1.456 <= D - c = 3.8", "all columns as requested", R.ok && nReq == int(R.col.size()));
        run(1.2, P, R); // D_available = 1.0, s = 1.0 / 1.456
        double err = 0, sum = 0;
        int nGap = 0;
        for (auto& c : R.col)
        {
            if (c.junction) continue; // interior columns: straight, a column right above / below
            err = std::max(err, std::abs(c.total() - 0.728 * 1.0 / 1.456)), nGap += (c.reasons & bl::R_Gap) != 0, sum = c.total();
        }
        check("narrow gap (D = 1.2, c = 0.2): each side gets s T, s = 1/1.456", "interior columns: achieved total", 0.5, R.ok ? sum : -1, 1e-12);
        check("narrow gap: all interior columns compressed alike", "max |total - s T|", 0, R.ok ? err : 1, 1e-12);
        checkTrue("narrow gap: both sides fit, clearance kept", "2 x 0.5 + 0.2 = 1.2", "fits", R.ok && 2 * sum + 0.2 <= 1.2 + 1e-12 && nGap > 0);
        checkTrue("narrow gap: compression is recorded with its reason", "reason flags", "gap", R.ok && nGap > 0);
        bl::Params Pf = P;
        Pf.heightFloorRel = 0.9; // the floor forbids compressing to 69 %
        run(1.2, Pf, R);
        int nTerm = 0, nFloor = 0, nInterior = 0;
        for (auto& c : R.col)
            if (!c.junction) ++nInterior, nTerm += c.n == 0, nFloor += (c.reasons & bl::R_Floor) != 0;
        checkTrue("floor prevents the compression -> local termination, recorded", "floor = 0.9 x requested", "interior columns terminated with reason floor",
                  R.ok && nTerm == nInterior && nFloor == nInterior);
        Pf.stairTermination = true;
        run(1.2, Pf, R); // stair: drop upper layers until the uncompressed rest fits: 0.2 + 0.24 = 0.44 <= 0.5
        int nTwo = 0;
        for (auto& c : R.col)
            if (!c.junction) nTwo += c.n == 2 && std::abs(c.h[0] - 0.2) < 1e-12 && c.h[2] == 0;
        checkTrue("stair termination: upper layer dropped, first heights kept", "floor 0.9, layerTermination stair", "n = 2, h1 = 0.2", R.ok && nTwo == nInterior);
        bl::Params Pk = P;
        Pk.keepFirstHeight = true;
        run(1.2, Pk, R);
        double h1min = 1e300, tmax = 0;
        int nKept = 0;
        for (auto& c : R.col)
            if (!c.junction) h1min = std::min(h1min, c.n ? c.h[0] : 0.0), tmax = std::max(tmax, c.total()), nKept += (c.reasons & bl::R_FirstKept) != 0;
        check("keep first height: first layer not shrunk", "D = 1.2, keepFirst: min h1 over interior columns", 0.2, R.ok ? h1min : -1, 1e-12);
        checkTrue("keep first height: protection recorded, total still fits", "reason first-height-kept, total <= 0.5", "recorded", R.ok && nKept == nInterior && tmax <= 0.5 + 1e-12);
        run(0.5, Pk, R); // D_available = 0.3: two protected first heights (0.4) cannot fit
        int nConf = 0, nBadSilent = 0;
        for (auto& c : R.col)
            if (!c.junction)
            {
                nConf += (c.reasons & (bl::R_FirstConflict | bl::R_GapNoRoom | bl::R_Intersection | bl::R_InvalidPrism)) != 0;
                nBadSilent += c.n > 0 && c.h[0] < 0.2 - 1e-12 && !(c.reasons & ~unsigned(bl::R_FirstKept));
            }
        checkTrue("keep first height conflict: recorded, never silently shrunk", "D = 0.5: 2 x 0.2 > D - c", "conflict reasons, no silent shrink", R.ok && nConf == nInterior && nBadSilent == 0);
        run(0.15, P, R); // D < c: no room at all
        int nNoRoom = 0;
        nInterior = 0;
        for (auto& c : R.col)
            if (!c.junction) ++nInterior, nNoRoom += c.n == 0 && (c.reasons & bl::R_GapNoRoom);
        checkTrue("D_available <= 0: separate decision (termination), no negative factor", "D = 0.15 < c = 0.2", "terminated, reason gap-no-room", R.ok && nNoRoom == nInterior);
    }

    std::printf("=== 3b. layerConstant: constant first height and constant layer count (only the growth changes)\n");
    {
        auto run = [&](double D, bl::Params P, bl::Result& R) {
            Box3 b = makeBox(8, 6, D, 8, 6, 1, {1, 2});
            bl::checkSurface(b.s, 1e-9);
            P.N = 3, P.growth = 1.2, P.constant = true;
            bl::Generator g(b.s, P, planeProjector(b));
            R = g.run();
        };
        bl::Params P;
        P.mode = bl::Mode::FirstHeight, P.value = 0.2, P.gapClearance = 0.2;
        bl::Result R;
        run(1.6, P, R); // T = 0.728 per side does not fit (D - c = 1.4): h1 kept, growth lowered to fit 0.7 (>= 3 x 0.2)
        int nN = 0, nH1 = 0, nIn = 0;
        double tMax = 0, rMax = 0;
        for (auto& c : R.col)
        {
            nN += c.n == 3, nH1 += std::abs(c.h[0] - 0.2) < 1e-12;
            if (!c.junction) ++nIn, tMax = std::max(tMax, c.total()), rMax = std::max(rMax, c.h[1] / c.h[0]);
        }
        checkTrue("layerConstant narrow gap: every column keeps N = 3 and h1 = 0.2", "D = 1.6, c = 0.2", "all columns",
                  R.ok && nN == int(R.col.size()) && nH1 == int(R.col.size()));
        check("layerConstant narrow gap: total = share of the gap", "interior columns, max total", 0.7, R.ok ? tMax : -1, 1e-9);
        checkTrue("layerConstant narrow gap: growth lowered (1 <= r < 1.2)", "interior columns", "1 <= r < 1.2", R.ok && rMax >= 1 && rMax < 1.2);
        run(0.5, P, R); // 2 x 3 x 0.2 > D: N layers compressed uniformly, recorded
        int nUni = 0, nConf = 0;
        nIn = 0;
        for (auto& c : R.col)
            if (!c.junction)
                ++nIn, nUni += c.n == 3 && std::abs(c.h[0] - c.h[2]) < 1e-12 && c.h[0] < 0.2, nConf += (c.reasons & bl::R_FirstConflict) != 0;
        checkTrue("layerConstant: N x h1 does not fit -> N uniform layers, conflict recorded", "D = 0.5", "n = 3, h equal, first-height-conflict",
                  R.ok && nUni == nIn && nConf == nIn && R.nConstCompressed >= nIn);
        run(0.15, P, R); // D < c: the clearance gives way, still N layers (never a termination)
        int nZero = 0;
        for (auto& c : R.col) nZero += c.n == 0;
        checkTrue("layerConstant: no room after the clearance -> still N layers", "D = 0.15 < c = 0.2", "no column without layers",
                  R.ok && nZero == 0 && R.nConstUnavoidable == 0);
        // firstHeightRel: one h1 for the whole surface from the median L_b; last-ratio growth per column, bounded
        bl::Params Pr;
        Pr.mode = bl::Mode::FirstHeight, Pr.firstHRel = 0.01, Pr.constLastRatio = 0.5, Pr.constMaxGrowth = 3;
        run(4.0, Pr, R);
        double h1a = 1e300, h1b = 0, rErr = 0;
        for (auto& c : R.col)
        {
            h1a = std::min(h1a, c.h[0]), h1b = std::max(h1b, c.h[0]);
            const double rq = std::min(3.0, std::max(1.0, std::pow(0.5 * c.LbUsed / R.h1Used, 0.5)));
            if (!c.reasons) rErr = std::max(rErr, std::abs(c.h[1] / c.h[0] - rq));
        }
        checkTrue("firstHeightRel: one first height on every column", "0.01 x median L_b", "min = max = h1Used",
                  R.ok && h1a == h1b && std::abs(h1a - R.h1Used) < 1e-15 && std::abs(R.h1Used - 0.01 * R.h1RefLb) < 1e-15);
        check("layerConstant lastRatio: growth per column r = (0.5 L_b / h1)^(1/(N-1))", "unrestricted columns", 0, rErr, 1e-12);
        bl::Params Pt;
        Pt.mode = bl::Mode::Transition, Pt.value = 0.272;
        run(4.0, Pt, R);
        checkTrue("layerConstant needs a constant first height", "transition mode", "clear error", !R.ok && R.error.find("layerConstant") != std::string::npos);
    }

    std::printf("=== 3c. layerConstant stair (v35): layers dropped around a sharp concave edge only\n");
    {
        // 10 degree wedge (apex edge along x at y = z = 0), every face carries layers
        auto run = [&](bool drop, bl::Surface& s, bl::Result& R) {
            s = makeExtrusion({{0, 0}, {10, -0.875}, {10, 0.875}}, 3.0, 6, 0.5);
            bl::checkSurface(s, 1e-9);
            bl::Params P;
            P.N = 3, P.growth = 1.2, P.mode = bl::Mode::FirstHeight, P.value = 0.2, P.constant = true, P.constDrop = drop;
            bl::Generator g(s, P, [](int, int, V3&) { return false; });
            R = g.run();
        };
        bl::Surface s;
        bl::Result R;
        run(true, s, R);
        if (!R.ok) std::printf("  error: %s\n", R.error.c_str());
        int nLow = 0, nH1 = 0, nLay = 0, nSharpWith = 0, maxStep = 0;
        if (R.ok)
        {
            for (auto& c : R.col)
            {
                nLow += c.n < 3, nSharpWith += (c.reasons & bl::R_SharpEdge) && c.n > 0;
                for (int i = 0; i < c.n; ++i) ++nLay, nH1 += c.n == 3 || std::abs(c.h[size_t(i)] - 0.2) < 1e-12;
            }
            for (size_t t = 0; t < s.tri.size(); ++t)
                for (int k = 0; k < 3; ++k)
                {
                    const bl::Column &a = R.col[size_t(R.colOf[size_t(s.tri[t][size_t(k)])])], &b = R.col[size_t(R.colOf[size_t(s.tri[t][size_t((k + 1) % 3)])])];
                    const bool aDrop = a.n < 3 && !(a.reasons & (bl::R_NoDirection | bl::R_SharpEdge)), bDrop = b.n < 3 && !(b.reasons & (bl::R_NoDirection | bl::R_SharpEdge));
                    if (aDrop || bDrop) maxStep = std::max(maxStep, std::abs(a.n - b.n));
                }
        }
        checkTrue("stair: columns with fewer than N layers exist and are counted", "10 deg wedge, h1 0.2, N 3", "nConstDropped > 0, none compressed",
                  R.ok && nLow > 0 && R.nConstDropped > 0 && R.nConstCompressed == 0);
        checkTrue("stair: a dropped column keeps h1 in every layer it has", "layers of columns with n < 3", "h = 0.2", R.ok && nH1 == nLay);
        checkTrue("stair: sharp-edge columns end", "columns with reason sharp-edge", "no layers", R.ok && nSharpWith == 0);
        checkTrue("stair: neighbouring columns differ by at most one layer", "edges of the wall triangles at a dropped column", "|dn| <= 1", R.ok && maxStep <= 1);
        bl::Surface s0;
        bl::Result R0;
        run(false, s0, R0);
        int nLow0 = 0;
        if (R0.ok)
            for (auto& c : R0.col) nLow0 += c.n < 3 && !(c.reasons & bl::R_NoDirection);
        checkTrue("stair off (v34): every column with a direction keeps N layers", "constDrop = false", "no column with n < 3", R0.ok && nLow0 == 0 && R0.nConstDropped == 0);
        // a narrow gap without a sharp edge is not a stair region: N layers compressed as before
        Box3 b = makeBox(8, 6, 0.5, 8, 6, 1, {1, 2});
        bl::checkSurface(b.s, 1e-9);
        bl::Params P;
        P.N = 3, P.growth = 1.2, P.mode = bl::Mode::FirstHeight, P.value = 0.2, P.gapClearance = 0.2, P.constant = true, P.constDrop = true;
        bl::Generator g(b.s, P, planeProjector(b));
        const bl::Result Rg = g.run();
        int nAll = 0;
        if (Rg.ok)
            for (auto& c : Rg.col) nAll += c.n == 3;
        checkTrue("stair: a narrow gap without a sharp edge keeps N layers", "box D = 0.5", "all columns n = 3", Rg.ok && nAll == int(Rg.col.size()) && Rg.nConstDropped == 0);
    }

    std::printf("=== 4. unit change: the same plate in mm and in m [19]\n");
    {
        bl::Result Rmm, Rm;
        for (int u = 0; u < 2; ++u)
        {
            const double f = u ? 1e-3 : 1.0;
            Box3 b = makeBox(8 * f, 6 * f, 1.2 * f, 8, 6, 1, {1, 2});
            bl::checkSurface(b.s, 1e-9 * f);
            bl::Params P;
            P.N = 3, P.growth = 1.2, P.mode = bl::Mode::AspectRatio, P.value = 5.294117647058823;
            bl::Generator g(b.s, P, planeProjector(b));
            (u ? Rm : Rmm) = g.run();
        }
        double err = 0;
        bool same = Rmm.ok && Rm.ok && Rmm.col.size() == Rm.col.size();
        for (size_t i = 0; same && i < Rmm.col.size(); ++i)
        {
            same = same && Rmm.col[i].n == Rm.col[i].n && Rmm.col[i].reasons == Rm.col[i].reasons;
            for (int k = 0; k <= 3; ++k) err = std::max(err, blm::norm(Rmm.col[i].pos[k] - 1000.0 * Rm.col[i].pos[k]));
        }
        checkTrue("unit change: same layer counts and reasons", "plate pair in mm and in m (aspect ratio, default clearance)", "identical", same);
        check("unit change: positions scale with the unit", "max |x_mm - 1000 x_m| over all levels", 0, same ? err : 1, 1e-10);
    }

    std::printf("=== 5. parallel loops: the result does not depend on the thread count\n");
    {
        // BVH: the parallel build (tasks into preallocated slots) gives the serial tree
        std::vector<bl::Box> boxes(70001);
        unsigned seed = 12345;
        auto rnd = [&]() { return (seed = seed * 1103515245u + 12345u) / 4294967296.0; };
        for (auto& bx : boxes)
        {
            const V3 p{rnd(), rnd(), 0.01 * std::floor(100 * rnd())}; // many equal z: ties in the median split
            bx.add(p), bx.add(p + V3{0.01 * rnd(), 0.01 * rnd(), 0.01 * rnd()});
        }
        bl::Bvh t1, t4;
        t1.build(boxes, 1), t4.build(boxes, 4);
        bool same = t1.idx == t4.idx && t1.nodes.size() == t4.nodes.size();
        for (size_t i = 0; same && i < t1.nodes.size(); ++i)
        {
            const auto &a = t1.nodes[i], &b = t4.nodes[i];
            same = a.left == b.left && a.right == b.right && a.start == b.start && a.count == b.count && a.b.lo.x == b.b.lo.x && a.b.hi.z == b.b.hi.z;
        }
        checkTrue("BVH: 4-thread build = serial build", "70001 random boxes", "identical nodes and order", same);
        // surface checks: sorted sweeps / parallel sorts; a large flat-faced box (planar faces normal to x) + 2 coincident nodes
        Box3 big = makeBox(4, 3, 2, 160, 120, 80, {1});
        big.s.x[big.s.tri[7][1]] = big.s.x[big.s.tri[7][0]] + V3{1e-12, 0, 0};
        Box3 big4 = big;
        const bl::SurfaceCheck c1 = bl::checkSurface(big.s, 1e-9, 1), c4 = bl::checkSurface(big4.s, 1e-9, 4);
        checkTrue("surface checks: 4 threads = 1 thread", "160 x 120 x 80 box, one node moved onto another", "same counts, 1 coincident pair",
                  c1.nCoincidentNodes == 1 && c4.nCoincidentNodes == 1 && c1.nEdges == c4.nEdges && c1.nFreeEdges == c4.nFreeEdges &&
                      c1.nNonManifoldEdges == c4.nNonManifoldEdges && c1.nDuplicateTris == c4.nDuplicateTris && c1.nFlipped == c4.nFlipped &&
                      big.s.tri == big4.s.tri);
        // the generator: every column bit-identical
        bl::Result R1, R4;
        for (int th : {1, 4})
        {
            Box3 b = makeBox(8, 6, 1.2, 48, 36, 6, {1, 2, 3, 4, 5, 6});
            bl::checkSurface(b.s, 1e-9);
            bl::Params P;
            P.N = 3, P.growth = 1.2, P.mode = bl::Mode::Transition, P.value = 0.6, P.threads = th;
            bl::Generator g(b.s, P, planeProjector(b));
            (th == 1 ? R1 : R4) = g.run();
        }
        same = R1.ok && R4.ok && R1.col.size() == R4.col.size() && R1.col.size() > 4000 && R1.rounds == R4.rounds &&
               R1.nSmoothRejected == R4.nSmoothRejected && R1.nPrisms == R4.nPrisms && R1.prismVolume == R4.prismVolume;
        for (size_t i = 0; same && i < R1.col.size(); ++i)
        {
            const auto &a = R1.col[i], &b = R4.col[i];
            same = a.n == b.n && a.reasons == b.reasons && a.oppTri == b.oppTri && a.D == b.D && a.dir.x == b.dir.x && a.dir.y == b.dir.y && a.dir.z == b.dir.z;
            for (size_t k = 0; same && k < a.pos.size(); ++k) same = a.pos[k].x == b.pos[k].x && a.pos[k].y == b.pos[k].y && a.pos[k].z == b.pos[k].z;
        }
        checkTrue("generator: 4 threads = 1 thread", "closed 8 x 6 x 1.2 box, layers on all walls", "bit-identical columns", same);
    }

    std::printf("=== v29. layerThicknessSmooth / layerNarrowEdges\n");
    {
        // square 4 x 4 channel (fluid inside) with a 0.2 chamfer at one corner: two concave sharp edges 0.28 apart;
        // the wall spacing grows away from the chamfer, so the transition-mode thickness varies strongly
        const std::vector<std::array<double, 2>> poly = {{0, 0}, {3.8, 0}, {4, 0.2}, {4, 4}, {0, 4}};
        auto run = [&](double slope, double up, double ne, int th, bl::Surface& s) {
            s = makeExtrusion(poly, 3.0, 12, 0.25);
            // grade the wall spacing: nodes on y = 0 and z = 4 pulled towards the chamfer corner
            for (auto& p : s.x)
            {
                if (std::abs(p.z) < 1e-12 && p.y < 3.8 - 1e-12) p.y = 3.8 * std::sqrt(p.y / 3.8);
                if (std::abs(p.y - 4) < 1e-12 && p.z > 0.2 + 1e-12) p.z = 0.2 + 3.8 * std::pow((p.z - 0.2) / 3.8, 0.5);
            }
            bl::checkSurface(s, 1e-9);
            bl::Params P;
            P.N = 3, P.growth = 1.2, P.mode = bl::Mode::Transition, P.value = 0.272, P.threads = th;
            P.thickSmoothSlope = slope, P.thickSmoothUp = up, P.narrowEdgeFactor = ne;
            bl::Generator g(s, P, [](int, int, V3&) { return false; });
            return g.run();
        };
        bl::Surface s0, s1, s2, s3, s4;
        const bl::Result R0 = run(0, 1, 0, 1, s0), R1 = run(0.1, 1, 0, 1, s1), R2 = run(0.1, 3, 0, 1, s2);
        if (!R0.ok || !R1.ok || !R2.ok) std::printf("  error: %s | %s | %s\n", R0.error.c_str(), R1.error.c_str(), R2.error.c_str());
        checkTrue("graded channel: BL stage ok (off / smooth / smooth up 3)", "chamfered 4 x 4 channel", "ok", R0.ok && R1.ok && R2.ok);
        checkTrue("off: requested slope exceeds 0.1 somewhere", "transition 0.272, graded spacing", "> 0.1", maxSlope(s0, R0) > 0.1);
        check("smooth 0.1: largest |dT|/d of the request", "lower envelope over the wall graph", 0.1, std::max(0.1, maxSlope(s1, R1)), 1e-9);
        bool lower = R1.nThickLowered > 0 && R1.nThickRaised == 0;
        for (size_t i = 0; i < R1.col.size(); ++i) lower = lower && R1.col[i].totalReq() <= R0.col[i].totalReq() * (1 + 1e-12);
        checkTrue("smooth 0.1: only thins", "every column vs the unsmoothed request", "T <= T0, lowered > 0", lower);
        bool raise = R2.nThickRaised > 0;
        for (size_t i = 0; i < R2.col.size(); ++i) raise = raise && R2.col[i].totalReq() <= 3 * R0.col[i].totalReq() * (1 + 1e-12);
        checkTrue("smooth 0.1 up 3: raised, at most 3 x the request", "upper envelope capped", "raised > 0, T <= 3 T0", raise);
        check("smooth 0.1 up 3: largest |dT|/d of the request", "upper then lower envelope", 0.1, std::max(0.1, maxSlope(s2, R2)), 1e-9);
        // narrow edges: the columns of the two chamfer edges become parallel (chamfer normal)
        const bl::Result R3 = run(0, 1, 1.5, 1, s3);
        bool okn;
        const V3 cn = blm::normalized(V3{0, -1, 1}, okn);
        double dot0 = 1, dot3 = 1;
        int nEdge = 0;
        for (size_t i = 0; i < R3.col.size(); ++i)
        {
            const V3 p = s3.x[R3.col[i].node];
            const bool onA = std::abs(p.z) < 1e-9 && std::abs(p.y - 3.8) < 1e-9, onB = std::abs(p.y - 4) < 1e-9 && std::abs(p.z - 0.2) < 1e-9;
            if (!(onA || onB) || p.x < 0.9 || p.x > 2.1) continue; // farther than rho from the caps
            ++nEdge;
            dot0 = std::min(dot0, blm::dot(R0.col[i].dir, cn)), dot3 = std::min(dot3, blm::dot(R3.col[i].dir, cn));
            if (std::getenv("BLT_DEBUG")) std::printf("  col %zu p %g %g %g joint %d groups %d Lb %g T %g dot %g\n", i, p.x, p.y, p.z, int(R3.col[i].joint), R3.col[i].cand.nGroups, R3.col[i].LbUsed, R3.col[i].totalReq(), blm::dot(R3.col[i].dir, cn));
        }
        checkTrue("narrow edges: chamfer edge columns found", "both chamfer edges, away from the caps", "> 8", nEdge > 8 && R3.ok && R3.nJoint >= nEdge);
        checkTrue("off: chamfer edge columns converge (22.5 deg off the chamfer normal)", "min dot(dir, chamfer normal)", "< 0.95", dot0 < 0.95);
        check("layerNarrowEdges 1.5: chamfer edge columns along the chamfer normal", "min dot(dir, chamfer normal)", 1.0, dot3, 1e-9);
        // opposing walls (thin slab): the common direction would be tangential -> rejected, directions unchanged
        bl::Surface s5;
        const bl::Result R5 = [&] {
            s5 = makeExtrusion({{0, 0}, {4, 0}, {4, 0.2}, {0, 0.2}}, 3.0, 12, 0.25);
            bl::checkSurface(s5, 1e-9);
            bl::Params P;
            P.N = 3, P.growth = 1.2, P.mode = bl::Mode::FirstHeight, P.value = 0.01, P.narrowEdgeFactor = 3;
            bl::Generator g(s5, P, [](int, int, V3&) { return false; });
            return g.run();
        }();
        if (!R5.ok) std::printf("  error: %s\n", R5.error.c_str());
        checkTrue("narrow edges: opposing walls rejected", "4 x 0.2 slab, lambda 3", "joint 0, rejected > 0", R5.ok && R5.nJoint == 0 && R5.nJointRejected > 0);
        // threads: identical
        const bl::Result R6 = run(0.1, 3, 1.5, 1, s3), R7 = run(0.1, 3, 1.5, 4, s4);
        bool same = R6.ok && R7.ok && R6.col.size() == R7.col.size() && R6.nJoint == R7.nJoint && R6.prismVolume == R7.prismVolume;
        for (size_t i = 0; same && i < R6.col.size(); ++i)
            for (size_t k = 0; same && k < R6.col[i].pos.size(); ++k)
                same = R6.col[i].pos[k].x == R7.col[i].pos[k].x && R6.col[i].pos[k].y == R7.col[i].pos[k].y && R6.col[i].pos[k].z == R7.col[i].pos[k].z;
        checkTrue("smooth + narrow edges: 4 threads = 1 thread", "chamfered channel", "bit-identical columns", same);
    }
    std::printf("=== v33.2. CAD face borders as feature edges of the sector rule (Params::featureEdges, nodeRing)\n");
    {
        // flat plate, the bottom split into two CAD faces at x = 4 (same patch, 0 deg): the patch / angle rule sees no
        // feature there; listed, every node of the seam gets one more layer sector (one more predicted cell per layer)
        Box3 b = makeBox(8, 6, 5, 8, 6, 5, {1});
        for (size_t t = 0; t < b.s.tri.size(); ++t)
        {
            const auto& q = b.s.tri[t];
            const V3 c = (1.0 / 3.0) * (b.s.x[q[0]] + b.s.x[q[1]] + b.s.x[q[2]]);
            if (b.s.triFace[t] == 1 && c.x < 4) b.s.triFace[t] = 7;
        }
        bl::checkSurface(b.s, 1e-9);
        std::vector<uint64_t> seam, sharpOnly;
        auto key = [](int a, int c) { return a < c ? (uint64_t(uint32_t(a)) << 32) | uint32_t(c) : (uint64_t(uint32_t(c)) << 32) | uint32_t(a); };
        int nSeamNodes = 0;
        for (size_t v = 0; v < b.s.x.size(); ++v) nSeamNodes += b.s.x[v].x == 4 && b.s.x[v].z == 0;
        for (size_t t = 0; t < b.s.tri.size(); ++t)
            for (int e = 0; e < 3; ++e)
            {
                const int a = b.s.tri[t][e], c = b.s.tri[t][(e + 1) % 3];
                const V3 &pa = b.s.x[a], &pc = b.s.x[c];
                if (pa.x == 4 && pc.x == 4 && pa.z == 0 && pc.z == 0) seam.push_back(key(a, c));
                if (pa.z == 0 && pc.z == 0 && pa.y == 0 && pc.y == 0) sharpOnly.push_back(key(a, c)); // already sharp (box edge)
            }
        for (auto* l : {&seam, &sharpOnly}) std::sort(l->begin(), l->end()), l->erase(std::unique(l->begin(), l->end()), l->end());
        auto run = [&](const std::vector<uint64_t>* list, int threads) {
            bl::Params P;
            P.N = 3, P.growth = 1.2, P.mode = bl::Mode::FirstHeight, P.value = 0.1, P.checkCells = true, P.threads = threads;
            P.featureEdges = list;
            bl::Generator g(b.s, P, planeProjector(b));
            return g.run();
        };
        const bl::Result R0 = run(nullptr, 1), R1 = run(&seam, 1), R2 = run(&sharpOnly, 1), R3 = run(&seam, 2);
        checkTrue("CAD seam list: stage succeeds", "8 x 6 plate, bottom = two CAD faces", "ok", R0.ok && R1.ok && R2.ok && R3.ok);
        check("CAD seam list: seam edges / nodes", "x = 4 on the bottom", 7, double(nSeamNodes), 0);
        check("CAD seam list: one more sector per seam node", "cells checked (list) - (no list), 3 layers", 3.0 * nSeamNodes,
              double(R1.nCellsChecked - R0.nCellsChecked), 0);
        check("no list = v33.1 rule; already-sharp edges listed change nothing", "cells checked", double(R0.nCellsChecked), double(R2.nCellsChecked), 0);
        check("CAD seam list: 2 threads = 1 thread", "cells checked", double(R1.nCellsChecked), double(R3.nCellsChecked), 0);
        bool same = R0.col.size() == R1.col.size();
        for (size_t i = 0; same && i < R0.col.size(); ++i)
            for (size_t k = 0; same && k < R0.col[i].pos.size(); ++k)
                same = R0.col[i].pos[k].x == R1.col[i].pos[k].x && R0.col[i].pos[k].y == R1.col[i].pos[k].y && R0.col[i].pos[k].z == R1.col[i].pos[k].z;
        checkTrue("CAD seam list: the columns themselves are unchanged", "flat seam (no cell fails)", "bit-identical columns", same);
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
