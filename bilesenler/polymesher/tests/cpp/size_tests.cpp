// size_tests.cpp - unit tests and error analysis of pm_size.hpp (target length field h(x): ideal stepped model, graph
// propagation, direct source-distance update, envelope).  Plain main(), no framework, no Gmsh.  From the repository root:
//   g++ -O1 -std=c++17 -I. tests/cpp/size_tests.cpp -o size_tests && ./size_tests
// Every check prints: name | input | expected | actual | tolerance | PASS/FAIL.  Exit code 1 if any check fails.
// The "analysis" lines are measurements on lattice carriers (box, narrow channel, bend) quoted in docs/hacim_buyume.md.
#include "pm_size.hpp"

#include <cstdio>
#include <functional>
#include <map>
#include <string>

using namespace pms;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-52s | %-50s | exp %-20.14g | act %-20.14g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-52s | %-50s | exp %-20s | act %-20s | tol %-8s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)", "exact",
                ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
template <class F> static bool throws(F&& f)
{
    try { f(); }
    catch (const std::exception&) { return true; }
    return false;
}

// ---- 1-D chain carrier (degenerate "tets" are not needed: the graph is given directly)
static Carrier chain(const std::vector<double>& pos)
{
    Carrier c;
    for (double p : pos) c.x.push_back({p, 0, 0});
    const int n = int(pos.size());
    c.adjStart.assign(n + 1, 0);
    for (int i = 0; i < n; ++i)
    {
        if (i > 0) c.adj.push_back(i - 1), c.adjLen.push_back(pos[i] - pos[i - 1]);
        if (i + 1 < n) c.adj.push_back(i + 1), c.adjLen.push_back(pos[i + 1] - pos[i]);
        c.adjStart[i + 1] = int(c.adj.size());
    }
    return c;
}

// ---- lattice carrier: grid cells marked as fluid are split into 6 Kuhn tets each (conforming)
struct Lattice
{
    Carrier c;
    std::vector<char> boundary; // node on the boundary of the fluid region
    int nx, ny, nz;
    double dx;
    std::map<std::array<int, 3>, int> id;
    int node(int i, int j, int k) const
    {
        const auto it = id.find({i, j, k});
        return it == id.end() ? -1 : it->second;
    }
};
static Lattice lattice(int nx, int ny, int nz, double dx, const std::function<bool(int, int, int)>& fluid, bool faceLinks, double jitter = 0)
{
    Lattice L;
    L.nx = nx, L.ny = ny, L.nz = nz, L.dx = dx;
    auto get = [&](int i, int j, int k) {
        const auto key = std::array<int, 3>{i, j, k};
        auto it = L.id.find(key);
        if (it != L.id.end()) return it->second;
        const int v = int(L.c.x.size());
        L.c.x.push_back({i * dx, j * dx, k * dx});
        L.id[key] = v;
        return v;
    };
    static const int perm[6][3] = {{0, 1, 2}, {0, 2, 1}, {1, 0, 2}, {1, 2, 0}, {2, 0, 1}, {2, 1, 0}};
    for (int k = 0; k < nz; ++k)
        for (int j = 0; j < ny; ++j)
            for (int i = 0; i < nx; ++i)
            {
                if (!fluid(i, j, k)) continue;
                for (auto& p : perm)
                {
                    int a[3] = {i, j, k};
                    std::array<int, 4> t;
                    t[0] = get(a[0], a[1], a[2]);
                    for (int s = 0; s < 3; ++s) a[p[s]]++, t[s + 1] = get(a[0], a[1], a[2]);
                    if (Carrier::orient(L.c.x[t[0]], L.c.x[t[1]], L.c.x[t[2]], L.c.x[t[3]]) < 0) std::swap(t[2], t[3]);
                    L.c.tet.push_back(t);
                }
            }
    // boundary nodes: a node is interior when all 8 grid cells around it are fluid
    L.boundary.assign(L.c.x.size(), 0);
    for (auto& [key, v] : L.id)
    {
        bool all = true;
        for (int dk = -1; dk <= 0; ++dk)
            for (int dj = -1; dj <= 0; ++dj)
                for (int di = -1; di <= 0; ++di)
                {
                    const int i = key[0] + di, j = key[1] + dj, k = key[2] + dk;
                    all = all && i >= 0 && j >= 0 && k >= 0 && i < nx && j < ny && k < nz && fluid(i, j, k);
                }
        L.boundary[v] = !all;
    }
    if (jitter > 0) // interior nodes displaced by a fixed pseudo-random vector (irregular tets, no exact ties)
    {
        uint64_t st = 88172645463325252ull;
        auto rnd = [&] { st ^= st << 13, st ^= st >> 7, st ^= st << 17; return double(st % 2000001) / 1000000.0 - 1.0; };
        std::vector<P3> x0 = L.c.x;
        for (auto& [key, v] : L.id)
        {
            const double a = rnd(), b = rnd(), c2 = rnd();
            if (!L.boundary[v]) L.c.x[v] = {x0[v].x + jitter * dx * a, x0[v].y + jitter * dx * b, x0[v].z + jitter * dx * c2};
        }
        for (auto& t : L.c.tet)
            if (Carrier::orient(L.c.x[t[0]], L.c.x[t[1]], L.c.x[t[2]], L.c.x[t[3]]) <= 0) throw std::runtime_error("test lattice: jitter inverted a tet");
    }
    L.c.buildGraph(faceLinks);
    L.c.buildLocator();
    return L;
}
struct Cmp
{
    double minR = 1e300, maxR = 0, meanR = 0;
    long nDiff = 0, n = 0;
};
static Cmp compare(const std::vector<double>& ref, const std::vector<double>& h, const std::vector<char>* mask = nullptr)
{
    Cmp c;
    for (size_t v = 0; v < ref.size(); ++v)
    {
        if (mask && !(*mask)[v]) continue;
        const double r = h[v] / ref[v];
        c.minR = std::min(c.minR, r), c.maxR = std::max(c.maxR, r), c.meanR += r, c.nDiff += std::abs(r - 1) > 1e-9, ++c.n;
    }
    if (c.n) c.meanR /= c.n;
    return c;
}

int main()
{
    std::printf("=== A. ideal stepped model h_k = min(hmax, h0 g^k), d_k = h0 (g^k - 1)/(g - 1)\n");
    {
        const double h0 = 0.5, g = 1.2, hmax = 100;
        long double d = 0;
        for (int k = 0; k <= 12; ++k)
        {
            if (k == 1 || k == 5 || k == 12)
            {
                char in[64];
                std::snprintf(in, sizeof in, "h0 = 0.5, g = 1.2, k = %d", k);
                check("closed form d_k against direct summation", in, double(d), idealStepDistance(h0, g, k), 1e-12);
                check("h = h0 + (g - 1) d at the step points", in, idealStepSize(h0, g, k, hmax), idealSize(h0, g, double(d), hmax), 1e-12);
            }
            d += (long double)h0 * std::pow((long double)g, k);
        }
        check("g = 1: d_k = k h0 (no division)", "h0 = 0.5, k = 7", 3.5, idealStepDistance(0.5, 1.0, 7), 0);
        check("g = 1: constant size", "h0 = 0.5, d = 123", 0.5, idealSize(0.5, 1.0, 123.0, hmax), 0);
        check("hmax saturation (stepped)", "h0 = 0.5, g = 1.2, k = 40, hmax = 3", 3.0, idealStepSize(0.5, 1.2, 40, 3.0), 0);
        check("hmax saturation (continuous)", "h0 = 0.5, d = 1000, hmax = 3", 3.0, idealSize(0.5, 1.2, 1000, 3.0), 0);
        checkTrue("g < 1 rejected", "g = 0.9", "throws", throws([] { validate(0.9, 0.5, 3); }));
        checkTrue("g NaN rejected", "g = NaN", "throws", throws([] { validate(std::nan(""), 0.5, 3); }));
        checkTrue("zero source size rejected", "h0 = 0", "throws", throws([] { validate(1.2, 0.0, 3); }));
        checkTrue("negative source size rejected", "h0 = -1", "throws", throws([] { validate(1.2, -1.0, 3); }));
        checkTrue("hmax below the source size rejected", "h0 = 2, hmax = 1", "throws", throws([] { validate(1.2, 2.0, 1.0); }));
        checkTrue("valid parameters accepted", "g = 1, h0 = hmax = 1", "no throw", !throws([] { validate(1.0, 1.0, 1.0); }));
    }

    std::printf("=== A2. stale wall source seen from the BL cap (single source, wall-normal, uncompressed; arithmetic example only)\n");
    {
        // 3 layers, r = 1.2, last layer t_N = 0.272 L_b: T_BL = 0.272 L_b (1 + 1/1.2 + 1/1.2^2); old field at the cap = h_s + (g - 1) T_BL
        const double Lb = 1.0, tN = 0.272 * Lb, T = tN * (1 + 1 / 1.2 + 1 / (1.2 * 1.2));
        check("T_BL of the 3-layer profile", "t_N = 0.272 L_b, r = 1.2", 0.68755556, T, 5e-9);
        check("extra size of the old wall source at the cap", "(g - 1) T_BL, g = 1.2", 0.13751111, sourceUpdate(1e9, Lb, 1.2, T) - Lb, 5e-9);
        check("... relative to h_s = L_b", "h_old(cap) / h_s", 1.1375111, idealSize(Lb, 1.2, T, 1e9) / Lb, 5e-8);
        // envelope with the source moved to the cap: no extra size at the cap node itself
        check("source rebuilt at the cap: size at the cap", "d = 0", Lb, idealSize(Lb, 1.2, 0.0, 1e9), 0);
    }

    std::printf("=== B. graph propagation on a 1-D chain placed at the ideal step points\n");
    {
        const double h0 = 0.5, g = 1.2, hmax = 2.0;
        std::vector<double> pos;
        double d = 0;
        for (int k = 0; k <= 14; ++k) pos.push_back(d), d += idealStepSize(h0, g, k, hmax);
        Carrier c = chain(pos);
        std::vector<double> h(pos.size(), hmax);
        h[0] = h0;
        propagateGraph(c, h, g - 1.0);
        double err = 0;
        for (size_t k = 0; k < pos.size(); ++k) err = std::max(err, std::abs(h[k] - idealStepSize(h0, g, int(k), hmax)));
        check("chain: h_k = min(hmax, h0 g^k) at every node", "15 nodes, h0 0.5, g 1.2, hmax 2", 0.0, err, 1e-12);
        check("chain: saturated at hmax", "last node", hmax, h.back(), 0);
        check("chain: step 5 below the cap", "k = 5", 0.5 * std::pow(1.2, 5), h[5], 1e-12);
        // g = 1: one constant size everywhere (the smallest source), no division
        std::vector<double> h1(pos.size(), hmax);
        h1[0] = h0;
        propagateGraph(c, h1, 0.0);
        double mx = 0;
        for (double v : h1) mx = std::max(mx, v);
        check("chain, g = 1: constant size", "alpha = 0", h0, mx, 0);
        // two sources: the smaller envelope wins at every node
        std::vector<double> pos2;
        for (int i = 0; i <= 20; ++i) pos2.push_back(i);
        Carrier c2 = chain(pos2);
        std::vector<double> h2(21, 100.0);
        h2[0] = 0.5, h2[20] = 1.0;
        propagateGraph(c2, h2, 0.2);
        double e2 = 0;
        for (int i = 0; i <= 20; ++i) e2 = std::max(e2, std::abs(h2[i] - std::min(0.5 + 0.2 * i, 1.0 + 0.2 * (20 - i))));
        check("chain: two sources, minimum of both", "h = 0.5 at x = 0, 1.0 at x = 20", 0.0, e2, 1e-12);
        // every update only reduces: a small size set by the user inside is kept and acts as a source
        std::vector<double> h3(21, 100.0);
        h3[0] = 0.5, h3[10] = 0.3;
        const std::vector<double> init = h3;
        propagateGraph(c2, h3, 0.2);
        bool never = true;
        for (int i = 0; i <= 20; ++i) never = never && h3[i] <= init[i];
        checkTrue("field smoothing never enlarges a size", "user size 0.3 at node 10", "h <= initial everywhere", never);
        check("... the user's small size is kept", "node 10", 0.3, h3[10], 0);
        check("... and limits its neighbours", "node 9: min(0.5 + 1.8, 0.3 + 0.2)", 0.5, h3[9], 1e-15);
        check("gradient limit met on every edge", "max |dh| / (alpha l)", 1.0, maxEdgeGradient(c2, h3, 0.2), 1e-12);
        checkTrue("alpha < 0 rejected by the propagation", "alpha = -0.1", "throws", throws([&] { std::vector<double> t(21, 1.0); propagateGraph(c2, t, -0.1); }));
        checkTrue("non-positive node size rejected", "h = 0 at a node", "throws", throws([&] { std::vector<double> t(21, 1.0); t[3] = 0; propagateGraph(c2, t, 0.2); }));
    }

    std::printf("=== C. direct source-distance update ('source', 3A): arithmetic\n");
    {
        check("h(s) + (g - 1) d, d = 0", "g_in 1.2, h(s) 0.5 mm, h_current 10", 0.5, sourceUpdate(10.0, 0.5, 1.2, 0.0), 0);
        check("h(s) + (g - 1) d, d = 1 mm", "g_in 1.2, h(s) 0.5 mm", 0.7, sourceUpdate(10.0, 0.5, 1.2, 1.0), 1e-15);
        check("h(s) + (g - 1) d, d = 5 mm", "g_in 1.2, h(s) 0.5 mm", 1.5, sourceUpdate(10.0, 0.5, 1.2, 5.0), 1e-15);
        check("limited by the current size", "d = 5 mm, h_current = 1 mm", 1.0, sourceUpdate(1.0, 0.5, 1.2, 5.0), 0);
        check("stored in single precision", "d = 1 mm: float(0.7)", double(float(0.7)), sourceUpdate(10.0, 0.5, 1.2, 1.0, true), 0);
        check("single - double difference of that value", "|float(0.7) - 0.7|", 0.0, std::abs(double(float(0.7)) - 0.7), 2e-8);
        checkTrue("replacement: clearly nearer source", "d_new = 1, d_old = 1.03", "replaces", sourceReplaces(1.0, 1.03 * 1.03));
        checkTrue("replacement: equality does not replace", "1.0404 d_new^2 = d_old^2 (d_new 1, d_old^2 1.0404)", "keeps", !sourceReplaces(1.0, 1.0404));
        checkTrue("replacement: within 2 % does not replace", "d_new = 1, d_old = 1.01", "keeps", !sourceReplaces(1.0, 1.01 * 1.01));
        checkTrue("replacement: zero old distance never replaced", "d_old = 0", "keeps", !sourceReplaces(0.0, 0.0));
        check("replacement factor is 1.02^2, unrelated to g", "kSourceReplace", 1.02 * 1.02, kSourceReplace, 1e-15);
        // chain: two sources; the assignment is by proximity, the size by the assigned source only
        std::vector<double> pos;
        for (int i = 0; i <= 20; ++i) pos.push_back(i);
        Carrier c = chain(pos);
        std::vector<char> isS(21, 0);
        std::vector<double> hS(21, 0), h(21, 100.0);
        isS[0] = isS[20] = 1, hS[0] = 0.5, hS[20] = 3.0;
        const SourceResult r = propagateSource(c, isS, hS, h, 0.2);
        checkTrue("source: every node assigned", "chain of 21 nodes", "0 unreached", r.nUnreached == 0);
        checkTrue("source: assignment by proximity", "node 12 is nearer to x = 20", "assigned to node 20", r.src[12] == 20 && r.src[8] == 0);
        check("source: size from the assigned source", "node 12: 3.0 + 0.2 x 8", 4.6, h[12], 1e-12);
        check("... while the envelope over both sources is smaller", "node 12: 0.5 + 0.2 x 12", 2.9, std::min(0.5 + 0.2 * 12, 3.0 + 0.2 * 8), 1e-12);
        long nAbove = 0;
        const double gm = maxEdgeGradient(c, h, 0.2, &nAbove);
        checkTrue("source: the growth limit is NOT guaranteed", "jump where the assignment changes", "an edge steeper than alpha exists", gm > 1.5 && nAbove >= 1);
        std::printf("    analysis: chain 'source' max edge gradient = %.3f x alpha on %ld edge(s)\n", gm, nAbove);
        // single precision storage changes the node values by rounding only
        std::vector<double> hf(21, 100.0);
        propagateSource(c, isS, hS, hf, 0.2, true);
        double dm = 0;
        for (int i = 0; i <= 20; ++i) dm = std::max(dm, std::abs(hf[i] - h[i]) / h[i]);
        checkTrue("source: single vs double storage", "relative difference", "< 1e-7, > 0", dm < 1e-7 && dm > 0);
    }

    std::printf("=== D. lattice carriers: box (convex), narrow channel (thin solid wall), bend (L)\n");
    const double alpha = 0.2;
    {
        // box 16^3, dx 1, all boundary nodes are sources of size 1 except the face x = 0 (size 0.25)
        for (int links = 0; links <= 1; ++links)
        {
            Lattice L = lattice(16, 16, 16, 1.0, [](int, int, int) { return true; }, links);
            const int n = int(L.c.x.size());
            std::vector<char> isS(n, 0);
            std::vector<double> hS(n, 0), cap(n, 50.0);
            for (int v = 0; v < n; ++v)
                if (L.boundary[v]) isS[v] = 1, hS[v] = L.c.x[v].x == 0 ? 0.25 : 1.0;
            std::vector<double> init = cap;
            for (int v = 0; v < n; ++v)
                if (isS[v]) init[v] = hS[v];
            const std::vector<double> env = envelopeBrute(L.c.x, isS, hS, cap, alpha);
            std::vector<double> hg = init, hs = init;
            propagateGraph(L.c, hg, alpha);
            const SourceResult sr = propagateSource(L.c, isS, hS, hs, alpha);
            const Cmp cg = compare(env, hg), cs = compare(env, hs);
            long na = 0;
            const double gs = maxEdgeGradient(L.c, hs, alpha, &na);
            std::printf("    analysis box 16^3 %s: graph/envelope min %.4f mean %.4f max %.4f (%ld of %ld nodes differ) | source/envelope min %.4f mean %.4f max %.4f "
                        "(%ld differ), source max gradient %.2f x alpha on %ld edges, replaced %ld | graph edges %ld + face links %ld\n",
                        links ? "with face links" : "tet edges only", cg.minR, cg.meanR, cg.maxR, cg.nDiff, cg.n, cs.minR, cs.meanR, cs.maxR, cs.nDiff, gs, na,
                        sr.nReplaced, L.c.nTetEdges, L.c.nFaceLinks);
            checkTrue(std::string("box: graph never below the envelope") + (links ? " (links)" : ""), "convex domain: envelope = exact in-domain field",
                      "min ratio >= 1", cg.minR >= 1 - 1e-12);
            checkTrue(std::string("box: graph overestimate bounded") + (links ? " (links)" : ""), "Kuhn lattice", links ? "max ratio < 1.10" : "max ratio < 1.20",
                      cg.maxR < (links ? 1.10 : 1.20));
            checkTrue(std::string("box: source never below the envelope") + (links ? " (links)" : ""), "one assigned source instead of the minimum", "min ratio >= 1",
                      cs.minR >= 1 - 1e-12);
            check(std::string("box: graph meets the growth limit") + (links ? " (links)" : ""), "max edge gradient / alpha", 1.0, maxEdgeGradient(L.c, hg, alpha), 1e-9);
            if (links)
            {
                // evaluation: node values reproduced, in-tet values within the growth limit of the vertices
                check("eval: graph field at a node = node value", "node 1234", hg[1234], evalGraph(L.c, hg, alpha, L.c.x[1234]), 1e-12);
                const P3 q{7.3, 8.6, 5.1};
                double w[4];
                const int t = L.c.locate(q, w);
                checkTrue("eval: point located in a tet", "(7.3, 8.6, 5.1)", "found, barycentric sum 1", t >= 0 && std::abs(w[0] + w[1] + w[2] + w[3] - 1) < 1e-12);
                const double hq = evalGraph(L.c, hg, alpha, q);
                bool ok = true;
                for (int v : L.c.tet[t]) ok = ok && hq <= hg[v] + alpha * dist(q, L.c.x[v]) + 1e-12;
                checkTrue("eval: within the growth limit of the tet vertices", "(7.3, 8.6, 5.1)", "h(q) <= h(v) + alpha |q - v|", ok);
                const double hl = evalLinear(L.c, hs, q);
                double lo = 1e300, hi = 0;
                for (int v : L.c.tet[t]) lo = std::min(lo, hs[v]), hi = std::max(hi, hs[v]);
                checkTrue("eval: linear interpolation between the vertex values", "(7.3, 8.6, 5.1)", "min <= h(q) <= max", hl >= lo - 1e-12 && hl <= hi + 1e-12);
                checkTrue("eval: point outside every tet -> nearest node", "(-3, 8, 8)", "finite value", std::isfinite(evalGraph(L.c, hg, alpha, {-3, 8, 8})) && L.c.locate({-3, 8, 8}, w) < 0);
                // determinism: renumbering the nodes gives the same field
                Carrier R = L.c;
                const int nn = int(R.x.size());
                std::vector<int> perm(nn);
                for (int v = 0; v < nn; ++v) perm[v] = (v * 7919 + 13) % nn; // bijection (7919 prime, not a divisor of nn)
                std::vector<char> seen(nn, 0);
                bool bij = true;
                for (int v = 0; v < nn; ++v) bij = bij && !seen[perm[v]], seen[perm[v]] = 1;
                for (int v = 0; v < nn; ++v) R.x[perm[v]] = L.c.x[v];
                for (auto& tt : R.tet)
                {
                    for (int& v : tt) v = perm[v];
                    if (Carrier::orient(R.x[tt[0]], R.x[tt[1]], R.x[tt[2]], R.x[tt[3]]) < 0) std::swap(tt[2], tt[3]);
                }
                R.buildGraph(true);
                std::vector<double> hr(nn);
                for (int v = 0; v < nn; ++v) hr[perm[v]] = init[v];
                propagateGraph(R, hr, alpha);
                double dmax = 0;
                for (int v = 0; v < nn; ++v) dmax = std::max(dmax, std::abs(hr[perm[v]] - hg[v]));
                checkTrue("graph: independent of the node numbering", "nodes renumbered by a bijection", "identical field (bitwise)", bij && dmax == 0);
                // unit change: the same decisions.  Graph: any scale.  Source: the result depends on the order in which
                // equidistant sources arrive; an exact (power of two) scaling keeps that order, and so does any scaling on
                // a mesh without exact ties (jittered lattice below).  On this symmetric lattice x 1e-3 changes the ties.
                auto scaled = [&](const Lattice& A, const std::vector<double>& in, const std::vector<char>& iS, const std::vector<double>& hSrc, double f, double& dg, double& ds, long& nSrcDiff) {
                    Carrier M = A.c;
                    for (auto& p : M.x) p.x *= f, p.y *= f, p.z *= f;
                    M.buildGraph(true);
                    const int m = int(M.x.size());
                    std::vector<double> a0 = in, b0 = in, a1(m), b1(m), hSm(m);
                    for (int v = 0; v < m; ++v) a1[v] = b1[v] = in[v] * f, hSm[v] = hSrc[v] * f;
                    propagateGraph(A.c, a0, alpha), propagateGraph(M, a1, alpha);
                    const SourceResult r0 = propagateSource(A.c, iS, hSrc, b0, alpha), r1 = propagateSource(M, iS, hSm, b1, alpha);
                    dg = ds = 0, nSrcDiff = 0;
                    for (int v = 0; v < m; ++v)
                        dg = std::max(dg, std::abs(a1[v] / f - a0[v]) / a0[v]), ds = std::max(ds, std::abs(b1[v] / f - b0[v]) / b0[v]), nSrcDiff += r0.src[v] != r1.src[v];
                };
                double dg, ds;
                long nd;
                scaled(L, init, isS, hS, 1e-3, dg, ds, nd);
                check("mm vs m: graph field scales with the unit", "regular lattice, x 1e-3", 0.0, dg, 1e-12);
                std::printf("    analysis box, regular lattice x 1e-3: 'source' assignment differs at %ld nodes, max relative size difference %.3f (exact ties broken by rounding)\n", nd, ds);
                scaled(L, init, isS, hS, 1.0 / 1024, dg, ds, nd);
                check("source: exact scaling (x 2^-10) gives the same field", "regular lattice", 0.0, ds, 1e-12);
                checkTrue("source: exact scaling gives the same assignment", "regular lattice, x 2^-10", "identical", nd == 0);
                Lattice J = lattice(16, 16, 16, 1.0, [](int, int, int) { return true; }, true, 0.2);
                scaled(J, init, isS, hS, 1e-3, dg, ds, nd);
                check("mm vs m: graph field, irregular carrier", "jittered lattice, x 1e-3", 0.0, dg, 1e-12);
                check("mm vs m: source field, irregular carrier", "jittered lattice, x 1e-3", 0.0, ds, 1e-12);
                checkTrue("mm vs m: same source assignment, irregular carrier", "jittered lattice, x 1e-3", "identical", nd == 0);
                // error of the graph distance against the straight distance in a convex domain: one source in the middle
                for (int jl = 0; jl < 3; ++jl)
                {
                    Lattice E = lattice(16, 16, 16, 1.0, [](int, int, int) { return true; }, jl != 1, jl == 0 ? 0.0 : 0.2);
                    const int ne = int(E.c.x.size()), mid = E.node(8, 8, 8);
                    std::vector<double> he(ne, 1e6);
                    he[mid] = 0.5;
                    propagateGraph(E.c, he, alpha);
                    double mx = 0, mean = 0, dmx = 0, dmean = 0;
                    for (int v = 0; v < ne; ++v)
                    {
                        if (v == mid) continue;
                        const double d = dist(E.c.x[v], E.c.x[mid]), ex = 0.5 + alpha * d, dgr = (he[v] - 0.5) / alpha;
                        mx = std::max(mx, he[v] / ex), mean += he[v] / ex, dmx = std::max(dmx, dgr / d), dmean += dgr / d;
                    }
                    std::printf("    analysis box, one source in the middle, %s: graph distance / straight distance mean %.4f max %.4f | size ratio h_graph / h_exact mean %.4f max %.4f "
                                "(h0 0.5, alpha 0.2, distances up to %.1f) | tet edges %ld, face links %ld\n",
                                jl == 0 ? "regular Kuhn lattice" : jl == 1 ? "jittered lattice, tet edges only" : "jittered lattice, with face links", dmean / (ne - 1), dmx,
                                mean / (ne - 1), mx, 8 * std::sqrt(3.0), E.c.nTetEdges, E.c.nFaceLinks);
                    if (jl == 0) checkTrue("graph distance never below the straight distance", "regular lattice, centre source", "min ratio >= 1", dmean / (ne - 1) >= 1 && mx >= 1);
                    if (jl == 0) checkTrue("graph distance stretch bounded on the Kuhn lattice", "positive diagonals only: worst measured direction", "max < 1.5", dmx < 1.5);
                }
                // single precision storage on the graph field
                std::vector<double> hf = init;
                propagateGraph(L.c, hf, alpha, true);
                double dm = 0;
                for (int v = 0; v < nn; ++v) dm = std::max(dm, std::abs(hf[v] - hg[v]) / hg[v]);
                std::printf("    analysis box: single vs double storage of the graph field, max relative difference %.3e\n", dm);
                checkTrue("graph: single vs double storage", "relative difference", "< 1e-6", dm < 1e-6);
                // g = 1 on the lattice: one constant size
                std::vector<double> h1 = init;
                propagateGraph(L.c, h1, 0.0);
                double mx = 0;
                for (double v : h1) mx = std::max(mx, v);
                check("lattice, g = 1: constant size = smallest source", "alpha = 0", 0.25, mx, 0);
            }
        }
    }
    {
        // Narrow channel: two slots (each 4 cells wide in y) separated by a solid wall 1 cell thick, joined at the far
        // end (U turn).  Slot A (y < 4) has fine walls (h = 0.1), slot B (y > 5) coarse walls (h = 1).  dx = 0.5.
        const int nx = 40, ny = 9, nz = 4;
        const double dx = 0.5;
        auto fluid = [&](int i, int j, int) { return j != 4 || i >= nx - 4; };
        Lattice L = lattice(nx, ny, nz, dx, fluid, true);
        const int n = int(L.c.x.size());
        std::vector<char> isS(n, 0), inB(n, 0);
        std::vector<double> hS(n, 0), cap(n, 5.0);
        for (int v = 0; v < n; ++v)
        {
            const double y = L.c.x[v].y, x = L.c.x[v].x;
            inB[v] = y >= 5 * dx && x <= 20 * dx; // slot B, away from the U turn
            if (!L.boundary[v]) continue;
            isS[v] = 1, hS[v] = (y <= 4 * dx && x <= (nx - 4) * dx) ? 0.1 : 1.0;
        }
        std::vector<double> init = cap;
        for (int v = 0; v < n; ++v)
            if (isS[v]) init[v] = hS[v];
        const std::vector<double> env = envelopeBrute(L.c.x, isS, hS, cap, alpha);
        std::vector<double> hg = init, hs = init;
        propagateGraph(L.c, hg, alpha);
        const SourceResult sr = propagateSource(L.c, isS, hS, hs, alpha);
        const Cmp eB = compare(init, env, &inB); // envelope against the node's own source / cap in slot B
        double envMinB = 1e300, gMinB = 1e300, sMinB = 1e300;
        long leak = 0, leakG = 0, leakS = 0, nB = 0, crossSrc = 0;
        for (int v = 0; v < n; ++v)
        {
            if (!inB[v]) continue;
            ++nB;
            envMinB = std::min(envMinB, env[v]), gMinB = std::min(gMinB, hg[v]), sMinB = std::min(sMinB, hs[v]);
            leak += env[v] < 1.0 - 1e-9, leakG += hg[v] < 1.0 - 1e-9, leakS += hs[v] < 1.0 - 1e-9;
            if (sr.src[v] >= 0 && hS[sr.src[v]] < 0.5) ++crossSrc;
        }
        (void)eB;
        std::printf("    analysis narrow channel (slot width 2.0, solid wall 0.5 thick, fine side h 0.1, coarse side h 1.0): in the coarse slot, %ld nodes:\n"
                    "      envelope: min h %.4f, %ld nodes below the slot's own wall size 1.0 (the fine wall acts through the solid)\n"
                    "      graph   : min h %.4f, %ld nodes below 1.0\n      source  : min h %.4f, %ld nodes below 1.0, %ld nodes assigned to a fine source\n",
                    nB, envMinB, leak, gMinB, leakG, sMinB, leakS, crossSrc);
        check("channel: envelope lets the opposite wall act through the solid", "coarse slot, node on the separating wall: 0.1 + 0.2 x 0.5", 0.2, envMinB, 1e-12);
        checkTrue("channel: envelope reduces sizes in the coarse slot", "nodes with h < 1.0", "> 0", leak > 0);
        check("channel: graph keeps the coarse slot's own size", "coarse slot (20 cells from the U turn): min h", 1.0, gMinB, 1e-12);
        check("channel: graph, no node reduced through the solid", "nodes with h < 1.0", 0.0, double(leakG), 0);
        check("channel: source keeps the coarse slot's own size", "coarse slot: min h", 1.0, sMinB, 1e-12);
        check("channel: source, no node assigned to a fine source", "coarse slot", 0.0, double(crossSrc), 0);
        // around the U turn the fine wall does act, along the in-domain path: the graph value follows the path length
        const int far = L.node(nx - 10, 7, 2); // in slot B, 6 cells before the turn
        const double pathLower = 0.1 + alpha * dist(L.c.x[far], P3{(nx - 4) * dx, 4 * dx, L.c.x[far].z});
        checkTrue("channel: graph value near the turn >= in-domain lower bound", "slot B, 3 units before the turn", "h >= 0.1 + alpha x straight distance to the wall end",
                  hg[far] >= std::min(1.0, pathLower) - 1e-12);
        const Cmp cg = compare(env, hg), cs = compare(env, hs), gs = compare(hg, hs);
        std::printf("    analysis narrow channel, all %ld nodes: graph/envelope mean %.4f max %.4f (%ld differ) | source/envelope mean %.4f max %.4f (%ld differ) | "
                    "source/graph min %.4f max %.4f (%ld differ)\n", cg.n, cg.meanR, cg.maxR, cg.nDiff, cs.meanR, cs.maxR, cs.nDiff, gs.minR, gs.maxR, gs.nDiff);
    }
    {
        // Bend (L): legs 6 cells wide, dx 0.5; fine source only on the end face of leg 1 (x = 0), everything else coarse cap.
        const int nx = 30, ny = 30, nz = 4;
        const double dx = 0.5;
        auto fluid = [&](int i, int j, int) { return j < 6 || i >= nx - 6; };
        Lattice L = lattice(nx, ny, nz, dx, fluid, true);
        const int n = int(L.c.x.size());
        std::vector<char> isS(n, 0);
        std::vector<double> hS(n, 0), cap(n, 50.0);
        for (int v = 0; v < n; ++v)
            if (L.boundary[v] && L.c.x[v].x == 0) isS[v] = 1, hS[v] = 0.2;
        std::vector<double> init = cap;
        for (int v = 0; v < n; ++v)
            if (isS[v]) init[v] = hS[v];
        const std::vector<double> env = envelopeBrute(L.c.x, isS, hS, cap, alpha);
        std::vector<double> hg = init, hs = init;
        propagateGraph(L.c, hg, alpha);
        propagateSource(L.c, isS, hS, hs, alpha);
        // exact in-domain distance from the face x = 0 to a point of leg 2: around the inner corner C = ((nx-6) dx, 6 dx)
        const double cx = (nx - 6) * dx, cy = 6 * dx;
        double maxOver = 0, maxUnderEnv = 0, maxSrc = 0, meanOver = 0;
        long m = 0;
        for (int v = 0; v < n; ++v)
        {
            const P3& p = L.c.x[v];
            if (p.y <= cy + 4 * dx) continue; // well inside leg 2
            // shortest in-domain path: straight to the corner from the nearest point of the face x = 0 at the same z, then straight to p
            // (valid for p not visible from the face; the face spans y in [0, 6 dx])
            const double toCorner = cx; // from (0, cy) to the corner along y = cy
            const double exact = 0.2 + alpha * (toCorner + std::sqrt((p.x - cx) * (p.x - cx) + (p.y - cy) * (p.y - cy)));
            maxOver = std::max(maxOver, hg[v] / exact), meanOver += hg[v] / exact, ++m;
            maxUnderEnv = std::max(maxUnderEnv, exact / env[v]);
            maxSrc = std::max(maxSrc, exact / hs[v]);
        }
        meanOver /= std::max(1L, m);
        std::printf("    analysis bend (L, legs 3.0 wide, source on one end face, %ld nodes deep in the second leg): graph / exact in-domain field mean %.4f max %.4f | "
                    "exact / envelope max %.4f (the straight line cuts the corner) | exact / source max %.4f\n", m, meanOver, maxOver, maxUnderEnv, maxSrc);
        checkTrue("bend: graph never below the exact in-domain field", "second leg", "ratio >= 1", meanOver >= 1 - 1e-9);
        checkTrue("bend: graph overestimate bounded", "second leg", "max ratio < 1.10", maxOver < 1.10);
        checkTrue("bend: envelope is below the in-domain field", "straight line through the solid corner", "exact / envelope > 1.02", maxUnderEnv > 1.02);
        checkTrue("bend: source uses the straight distance as well", "distance from the source coordinate", "exact / source > 1.02", maxSrc > 1.02);
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
