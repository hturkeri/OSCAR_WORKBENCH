// planar_tests.cpp - unit tests of pm_planar.hpp (face warp measure, node flattening with its acceptance rule, cuts).
// Plain main(), no framework.  Build and run (from the repository root):
//   g++ -O1 -std=c++17 -I. tests/cpp/planar_tests.cpp -o planar_tests && ./planar_tests
// Every check prints: name | input | expected | actual | tolerance | PASS/FAIL.  Exit code 1 if any check fails.
// The expected values are independent geometric references (closed forms, the diagonal formula of a skew quad, the
// shoelace area, conservation of the vector area, edge bookkeeping of the pieces) - not a second run of the code.
#include "pm_planar.hpp"

#include <cstdio>
#include <map>
#include <string>

using namespace pln;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-44s | %-56s | exp %-22.15g | act %-22.15g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-44s | %-56s | exp %-22s | act %-22s | tol %-8s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)", "exact",
                ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

// ---- independent helpers
static V areaVector(const std::vector<V>& p, const Piece& q) // fan about the first vertex (the vector area of a closed loop
{                                                            // does not depend on the fan point)
    V S;
    for (size_t i = 1; i + 1 < q.size(); ++i) S = S + 0.5 * cross(p[q[i]] - p[q[0]], p[q[i + 1]] - p[q[0]]);
    return S;
}
static Piece iota(int n)
{
    Piece q(n);
    for (int i = 0; i < n; ++i) q[i] = i;
    return q;
}
// connectivity of a cut: every edge of the polygon lies in exactly one piece with its direction, every other edge of
// a piece (a diagonal) appears exactly twice, once per direction
static bool connectivityOk(int n, const std::vector<Piece>& pcs)
{
    std::map<std::pair<int, int>, int> cnt;
    for (auto& q : pcs)
    {
        if (q.size() < 3) return false;
        for (size_t i = 0; i < q.size(); ++i) cnt[{q[i], q[(i + 1) % q.size()]}]++;
    }
    for (int i = 0; i < n; ++i)
    {
        if (cnt[{i, (i + 1) % n}] != 1) return false;
        if (cnt.count({(i + 1) % n, i}) && cnt[{(i + 1) % n, i}] != 0) return false;
    }
    for (auto& [e, c] : cnt)
    {
        if (c == 0) continue;
        const bool orig = e.second == (e.first + 1) % n;
        if (orig) continue;
        if (c != 1 || cnt[{e.second, e.first}] != 1) return false;
    }
    return true;
}
static double worstPieceW(const std::vector<V>& p, const std::vector<Piece>& pcs)
{
    double w = 0;
    for (auto& q : pcs) w = std::max(w, measure(p.data(), q.data(), int(q.size())).W);
    return w;
}
static double minPieceFrac(const std::vector<V>& p, const std::vector<Piece>& pcs)
{
    const Piece all = iota(int(p.size()));
    const V S = areaVector(p, all);
    double f = 1e300;
    for (auto& q : pcs) f = std::min(f, dot(areaVector(p, q), S) / dot(S, S));
    return f;
}
static std::vector<V> warpedQuad(double e) // unit square, corners alternately +e / -e
{
    return {{0, 0, e}, {1, 0, -e}, {1, 1, e}, {0, 1, -e}};
}
static std::vector<V> saddleHexagon(double e)
{
    std::vector<V> p;
    for (int i = 0; i < 6; ++i) p.push_back({std::cos(i * M_PI / 3), std::sin(i * M_PI / 3), (i % 2 ? -e : e)});
    return p;
}
static V rotX(V a, double deg)
{
    const double c = std::cos(deg * M_PI / 180), s = std::sin(deg * M_PI / 180);
    return {a.x, c * a.y - s * a.z, s * a.y + c * a.z};
}

int main()
{
    std::printf("=== A. warp measure W = d / D_h\n");
    {
        // planar square in a tilted plane
        std::vector<V> sq = {{0, 0, 0}, {1, 0, 0}, {1, 1, 0}, {0, 1, 0}};
        for (auto& v : sq) v = rotX(v, 37.0) + V{3, -2, 5};
        const Measure m = measure(sq.data(), nullptr, 4, true);
        check("planar square: W", "unit square rotated 37 deg about x, shifted", 0, m.W, 1e-14);
        check("planar square: area", "", 1, m.area, 1e-14);
        check("planar square: flatness ratio", "", 1, m.flat, 1e-14);
        check("planar square: D_h = 4 A / P", "", 1, m.dh, 1e-14);
    }
    {
        // warped quad, closed form: A = 1 (projected), d = e, P = 4 sqrt(1 + 4 e^2)  ->  W = e sqrt(1 + 4 e^2)
        const double e = 0.05;
        const std::vector<V> q = warpedQuad(e);
        const Measure m = measure(q.data(), nullptr, 4, true);
        check("warped quad: W closed form", "corners +-0.05 on the unit square", e * std::sqrt(1 + 4 * e * e), m.W, 1e-14);
        check("warped quad: d", "", e, m.d, 1e-15);
        check("warped quad: d / sqrt(A)", "", e, m.dSqrtA, 1e-14);
        checkTrue("warped quad: flatness ratio < 1", "", "true", m.flat < 1 && m.flat > 0.9);
    }
    {
        // twisted thin side quad (boundary-layer like): reference by the diagonals of a skew quad:
        // S = 1/2 (c - a) x (d - b), slab thickness = distance of the two diagonals
        const double L = 1, h = 0.05, th = 0.2;
        const std::vector<V> q = {{0, 0, 0}, {L, 0, 0}, {L, h * std::sin(th), h * std::cos(th)}, {0, 0, h}};
        const V e1 = q[2] - q[0], e2 = q[3] - q[1], S = 0.5 * cross(e1, e2);
        const double dist = std::abs(dot(q[1] - q[0], cross(e1, e2))) / norm(cross(e1, e2));
        double P = 0;
        for (int i = 0; i < 4; ++i) P += norm(q[(i + 1) % 4] - q[i]);
        const Measure m = measure(q.data(), nullptr, 4);
        check("thin twisted quad: area (diagonals)", "L 1, h 0.05, twist 0.2 rad", norm(S), m.area, 1e-15);
        check("thin twisted quad: W (diagonal distance)", "", 0.5 * dist * P / (4 * norm(S)), m.W, 1e-13);
        checkTrue("thin twisted quad: W follows the twist", "W within 15 % of twist / 8", "true", std::abs(m.W / (th / 8) - 1) < 0.15);
        checkTrue("thin twisted quad: d / sqrt(A) fades", "d / sqrt(A) < W / 2 at aspect ratio 20", "true", m.dSqrtA < 0.5 * m.W);
    }
    {
        // triangles: W = 0 by definition, also for a zero-area one - which is reported by its area, not by W
        const std::vector<V> t = {{0, 0, 0}, {1, 0, 0}, {0.3, 0.7, 0.4}}, t0 = {{0, 0, 0}, {1, 0, 0}, {2, 0, 0}};
        check("triangle: W", "any triangle", 0, measure(t.data(), nullptr, 3, true).W, 0);
        check("zero-area triangle: W", "three collinear points", 0, measure(t0.data(), nullptr, 3).W, 0);
        check("zero-area triangle: area", "W = 0 does not prove a valid face", 0, measure(t0.data(), nullptr, 3).area, 1e-300);
    }
    std::vector<V> cShape = {{0, 0, 0}, {3, 0, 0}, {3, 1, 0}, {1, 1, 0}, {1, 2, 0}, {3, 2, 0}, {3, 3, 0}, {0, 3, 0}};
    {
        // concave planar polygon ("C"): area by the shoelace formula = 7; a fan triangle about the vertex average is negative
        const Measure m = measure(cShape.data(), nullptr, 8, true);
        check("concave C: area keeps the sign", "9 - 2 (shoelace)", 7, m.area, 1e-13);
        check("concave C: W", "planar", 0, m.W, 1e-15);
        checkTrue("concave C: negative fan triangle seen", "negFan >= 1", "true", m.negFan >= 1);
        // the same polygon with the opposite orientation: still W = 0 (orientation is a separate check), normal flipped
        std::vector<V> rev(cShape.rbegin(), cShape.rend());
        const Measure r = measure(rev.data(), nullptr, 8);
        check("reversed C: W", "wrong orientation is not a warp", 0, r.W, 1e-15);
        check("reversed C: normal flipped", "n_z", -m.nrm.z, r.nrm.z, 1e-15);
    }
    {
        // degenerate polygons with n > 3 are never "planar" by accident
        const std::vector<V> line = {{0, 0, 0}, {1, 0, 0}, {2, 0, 0}, {3, 0, 0}};
        const std::vector<V> bow = {{0, 0, 0}, {1, 1, 0}, {1, 0, 0}, {0, 1, 0}}; // self-intersecting: vector area 0
        checkTrue("collinear quad: flagged", "W = kDegenerate", "true", measure(line.data(), nullptr, 4).W == kDegenerate);
        checkTrue("bow-tie quad: flagged", "self-intersecting, zero vector area", "true", measure(bow.data(), nullptr, 4).W == kDegenerate);
    }
    {
        // scale change: the same face in mm and in m
        std::vector<V> a = saddleHexagon(0.07), b = a;
        for (auto& v : b) v = 0.001 * v;
        const double wa = measure(a.data(), nullptr, 6).W, wb = measure(b.data(), nullptr, 6).W;
        check("scale: W(mm) = W(m)", "saddle hexagon x 0.001", wa, wb, 1e-13 * wa);
    }
    std::printf("=== B. threshold: a face exactly at the tolerance IS treated\n");
    {
        const double tol = 0.05;
        checkTrue("W == tol", "needsWork(0.05, 0.05)", "true", needsWork(tol, tol));
        checkTrue("W just above the work limit", "tol (1 - 0.5e-6)", "true", needsWork(tol * (1 - 0.5e-6), tol));
        checkTrue("W at the work limit", "tol (1 - 1e-6): not treated", "true", !needsWork(workLimit(tol), tol));
        checkTrue("W below", "0.0499", "true", !needsWork(0.0499, tol));
        const std::vector<V> q = warpedQuad(0.05);
        const double w = measure(q.data(), nullptr, 4).W;
        CutRules r;
        r.tol = w; // the tolerance equals the warp of the face exactly
        checkTrue("cut at W == tol", "warped quad, tol = its own W", "2 pieces", cutPolygon(q.data(), 4, r).size() == 2);
        r.tol = w * (1 + 1e-5);
        checkTrue("no cut just below tol", "tol = W (1 + 1e-5)", "1 piece", cutPolygon(q.data(), 4, r).size() == 1);
    }
    std::printf("=== C. flattening of a node: step limit, one step, acceptance, rollback\n");
    {
        const PlaneRef pl{{0, 0, 0}, {0, 0, 1}};
        // normal deviation 0.2, nearest other vertex at distance 1 -> limit 0.5: on the plane in one step
        const V x1{0.3, 0.4, 0.2}, o1[2] = {{1.3, 0.4, 0.2}, {0.3, 2.4, 0.2}};
        const double l1 = stepLimit(x1, o1, 2);
        bool lim = true;
        const V y1 = correction(x1, &pl, 1, l1, &lim);
        check("step limit", "nearest other vertex at 1", 0.5, l1, 1e-15);
        check("deviation 0.2 -> 0 in one step", "s = 0.2 < limit 0.5", 0, y1.z, 1e-16);
        checkTrue("deviation 0.2: not limited, no tangential move", "", "true", !lim && y1.x == x1.x && y1.y == x1.y);
        // deviation 2 with the same limit: only 0.5 closer; the next step measures again
        const V x2{0, 0, 2}, o2[1] = {{1, 0, 2}};
        const V y2 = correction(x2, &pl, 1, stepLimit(x2, o2, 1), &lim);
        check("deviation 2 -> 1.5", "limit 0.5", 1.5, y2.z, 1e-15);
        checkTrue("deviation 2: limited", "", "true", lim);
        const V o3[1] = {{1, 0, 1.5}};
        const V y3 = correction(y2, &pl, 1, stepLimit(y2, o3, 1));
        check("second step: 1.5 -> 1.0", "iterate and measure", 1.0, y3.z, 1e-15);
        const V dup[2] = {{0, 0, 2}, {0, 3, 2}};
        check("step limit ignores a coincident vertex", "others: the node itself and one at 3", 1.5, stepLimit(x2, dup, 2), 1e-15);
        check("step limit without other vertices", "", 0, stepLimit(x2, dup, 0), 0);
        checkTrue("limit 0: no move", "", "true", correction(x2, &pl, 1, 0.0).z == 2);
        // two planes: the node goes to their intersection line, not along it
        const PlaneRef two[2] = {{{0, 0, 0}, {0, 0, 1}}, {{0, 0, 0}, {0, 1, 0}}};
        const V y4 = correction({5, 0.1, 0.2}, two, 2, 10);
        checkTrue("two planes: onto both, no drift along the line", "x stays 5", "true", std::abs(y4.y) < 1e-8 && std::abs(y4.z) < 1e-8 && std::abs(y4.x - 5) < 1e-12);
    }
    {
        // acceptance by the warp: below the OLD NEIGHBOURHOOD MAXIMUM - not "each face below its own old value"
        const double w0[2] = {0.10, 0.02}, a[2] = {0.05, 0.04}, b[2] = {0.10, 0.01}, c[2] = {0.09, 0.09};
        checkTrue("accept: both below the old maximum", "old {0.10, 0.02} new {0.05, 0.04}", "accepted", acceptWarp(w0, a, 2));
        checkTrue("... although one face got worse", "0.02 -> 0.04", "own-value rule says no", !everyFaceImproves(w0, a, 2));
        checkTrue("reject: a face stays at the old maximum", "new {0.10, 0.01}", "rejected", !acceptWarp(w0, b, 2));
        checkTrue("accept: second face rises to 0.09", "new {0.09, 0.09}", "accepted", acceptWarp(w0, c, 2));
        checkTrue("extra condition: worse and above tol 0.05", "0.02 -> 0.09", "rejected", !noFaceWorse(w0, c, 2, 0.05));
        checkTrue("extra condition: worse inside the tolerance", "0.02 -> 0.04, tol 0.05", "allowed", noFaceWorse(w0, a, 2, 0.05));
    }
    {
        // one lifted corner of a planar quad; guarded correction with rollback
        std::vector<V> p = {{0, 0, 0}, {1, 0, 0}, {1, 1, 0.3}, {0, 1, 0}};
        const std::vector<std::vector<int>> faces = {{0, 1, 2, 3}};
        const std::vector<V> keep = p;
        const double w0 = measure(p.data(), nullptr, 4).W;
        const int rc = tryFlatten(p, 2, faces, 0.5, 0.01, [] { return false; }); // the cell check fails
        checkTrue("rollback after a failed cell check", "return -2", "coordinates bitwise restored",
                  rc == -2 && p[2].x == keep[2].x && p[2].y == keep[2].y && p[2].z == keep[2].z);
        const int rc0 = tryFlatten(p, 2, faces, 0.0, 0.01, [] { return true; });
        checkTrue("no room to move (limit 0)", "return -3", "unchanged", rc0 == -3 && p[2].z == keep[2].z);
        int steps = 0, last = 1;
        while (steps < 50 && (last = tryFlatten(p, 2, faces, 0.05, 0.01, [] { return true; })) == 1) ++steps; // small limit: several steps
        const double w1 = measure(p.data(), nullptr, 4).W;
        checkTrue("limited steps: several needed, then within tol", "limit 0.05, lift 0.3, tol 0.01", "steps > 1, W <= tol", steps > 1 && last == 0 && w1 <= 0.01 && w1 < w0);
        checkTrue("other vertices untouched", "", "true", p[0].z == 0 && p[1].z == 0 && p[3].z == 0 && p[0].x == 0 && p[1].x == 1);
        const std::vector<V> flat = p;
        const int rc2 = tryFlatten(p, 2, faces, 0.5, 0.01, [] { return true; });
        checkTrue("no move when the neighbourhood is within tol", "return 0", "unchanged", rc2 == 0 && p[2].z == flat[2].z);
        // warp rule rejection: the node belongs to two faces; flattening by the first one alone would lift the second
        std::vector<V> t = {{0, 0, 0}, {1, 0, 0}, {1, 1, 0.3}, {0, 1, 0}, {2, 0, 0.3}, {2, 1, 0.3}};
        const std::vector<std::vector<int>> one = {{0, 1, 2, 3}};
        const std::vector<V> tk = t;
        const double wB0 = measure(t.data(), std::vector<int>{1, 4, 5, 2}.data(), 4).W;
        (void)wB0;
        const int rc3 = tryFlatten(t, 2, {{0, 1, 2, 3}, {1, 4, 5, 2}}, 0.5, 0.01, [] { return true; });
        const double wA = measure(t.data(), std::vector<int>{0, 1, 2, 3}.data(), 4).W, wB = measure(t.data(), std::vector<int>{1, 4, 5, 2}.data(), 4).W;
        const double wAold = measure(tk.data(), std::vector<int>{0, 1, 2, 3}.data(), 4).W, wBold = measure(tk.data(), std::vector<int>{1, 4, 5, 2}.data(), 4).W;
        checkTrue("two faces: result obeys the rule or is restored", "", "true",
                  (rc3 == 1 && wA < std::max(wAold, wBold) && wB < std::max(wAold, wBold)) || (rc3 < 0 && t[2].z == tk[2].z));
    }
    std::printf("=== D. cuts\n");
    CutRules rules;
    rules.tol = 0.01;
    {
        const std::vector<V> q = warpedQuad(0.05);
        CutStats st;
        const auto pcs = cutPolygon(q.data(), 4, rules, &st);
        checkTrue("warped quad: two triangles", "", "2 pieces, 1 cut", pcs.size() == 2 && st.cuts == 1 && pcs[0].size() == 3 && pcs[1].size() == 3);
        checkTrue("warped quad: connectivity", "edges once, diagonal twice (opposite)", "true", connectivityOk(4, pcs));
        const V S = areaVector(q, iota(4)), S2 = areaVector(q, pcs[0]) + areaVector(q, pcs[1]);
        check("warped quad: vector area conserved", "|sum S_piece - S|", 0, norm(S2 - S), 1e-15);
    }
    {
        // hexagon folded along the diagonal 0-3: two planar halves; the best cut is that diagonal
        std::vector<V> p;
        for (int i = 0; i < 6; ++i) p.push_back({std::cos(i * M_PI / 3), std::sin(i * M_PI / 3), 0});
        for (int i : {4, 5}) p[i].z = -0.4 * p[i].y; // the lower half turned about the x axis
        CutStats st;
        const auto pcs = cutPolygon(p.data(), 6, rules, &st);
        checkTrue("folded hexagon: one cut, two quads", "fold along 0-3", "2 pieces", pcs.size() == 2 && st.cuts == 1 && st.deeper == 0);
        check("folded hexagon: pieces have no warp left", "max W of the pieces", 0, worstPieceW(p, pcs), 1e-14);
        checkTrue("folded hexagon: the cut is the fold", "", "pieces 0123 / 3450", pcs.size() == 2 && pcs[0] == Piece({0, 1, 2, 3}) && pcs[1] == Piece({3, 4, 5, 0}));
    }
    {
        const std::vector<V> p = saddleHexagon(0.08);
        CutStats st;
        const auto pcs = cutPolygon(p.data(), 6, rules, &st);
        checkTrue("saddle hexagon: every piece measured within tol", "alternating +-0.08", "true", worstPieceW(p, pcs) <= rules.tol && st.unresolved == 0);
        checkTrue("saddle hexagon: more than one cut, counted", "second cuts of a piece", "deeper >= 1", st.cuts >= 2 && st.deeper >= 1 && int(pcs.size()) == st.cuts + 1);
        checkTrue("saddle hexagon: connectivity", "", "true", connectivityOk(6, pcs));
        V S2;
        for (auto& q : pcs) S2 = S2 + areaVector(p, q);
        check("saddle hexagon: vector area conserved", "", 0, norm(S2 - areaVector(p, iota(6))), 1e-14);
        checkTrue("saddle hexagon: no tiny piece", "min area share >= 0.02 or relaxed rule counted", "true", minPieceFrac(p, pcs) >= 0.02 || st.relaxedArea > 0);
        // not every piece is a triangle by assumption, and a looser tolerance needs fewer pieces
        CutRules loose = rules;
        loose.tol = 0.06;
        checkTrue("saddle hexagon: fewer pieces at tol 0.06", "", "true", cutPolygon(p.data(), 6, loose).size() < pcs.size());
        // scale change: identical decisions in mm and m
        std::vector<V> pm = p;
        for (auto& v : pm) v = 0.001 * v;
        checkTrue("scale: the same pieces in m and mm", "saddle hexagon x 0.001", "identical index lists", cutPolygon(pm.data(), 6, rules) == pcs);
    }
    {
        // planar polygons (convex and concave) are not cut
        CutStats st;
        const auto pcs = cutPolygon(cShape.data(), 8, rules, &st);
        checkTrue("planar concave C: not cut", "", "1 piece, 0 cuts", pcs.size() == 1 && st.cuts == 0 && pcs[0] == iota(8));
        // warped concave C: the pieces must all have a positive share of the area (no folded piece), area conserved
        std::vector<V> w = cShape;
        w[2].z = 0.3, w[5].z = -0.3, w[7].z = 0.2;
        const auto pw = cutPolygon(w.data(), 8, rules, &st);
        checkTrue("warped concave C: cut, connectivity kept", "", "true", pw.size() >= 2 && connectivityOk(8, pw));
        checkTrue("warped concave C: no folded or empty piece", "signed area share of every piece > 0", "true", minPieceFrac(w, pw) > 0);
        V S2;
        for (auto& q : pw) S2 = S2 + areaVector(w, q);
        check("warped concave C: vector area conserved", "", 0, norm(S2 - areaVector(w, iota(8))), 1e-13);
        checkTrue("warped concave C: within tol or counted as left", "", "true", worstPieceW(w, pw) <= rules.tol || st.unresolved + st.limitBroken > 0);
    }
    {
        // tiny-area safety: a nearly collinear, lifted vertex (the ear 0-1-2 has 0.025 % of the area)
        const std::vector<V> p = {{0, 0, 0}, {0.5, 0.0005, 0.03}, {1, 0, 0}, {1, 1, 0}, {0, 1, 0}};
        CutStats st;
        const auto pcs = cutPolygon(p.data(), 5, rules, &st);
        const double fr = minPieceFrac(p, pcs);
        checkTrue("sliver ear: no piece below the area share", "minAreaFrac 0.02", "true (or relaxed rule counted)", fr >= 0.02 || st.relaxedArea > 0);
        checkTrue("sliver ear: no empty / folded piece", "", "true", fr > 0 && connectivityOk(5, pcs));
        // a nearly degenerate sliver quad: both diagonals give a piece under the share -> only by the relaxed rule
        const std::vector<V> s = {{0, 0, 0}, {1, 0, 0.002}, {1.002, 0.004, 0}, {0.002, 0.004, 0.002}};
        CutStats s2;
        const auto ps = cutPolygon(s.data(), 4, rules, &s2);
        checkTrue("sliver quad: handled, pieces positive", "thin warped quad", "true", connectivityOk(4, ps) && (ps.size() == 1 || minPieceFrac(s, ps) > 0));
        // every cut refused by the area rule and no positive alternative: the face is left and counted
        const std::vector<V> bad = {{0, 0, 0}, {1, 0, 0}, {2, 0, 1e-3}, {3, 0, 0}, {1.5, 1e-9, 0}};
        CutStats s3;
        const auto pb = cutPolygon(bad.data(), 5, rules, &s3);
        checkTrue("nearly collinear pentagon: no invalid piece", "", "true", connectivityOk(5, pb) && (pb.size() == 1 || minPieceFrac(bad, pb) > 0));
    }
    {
        // the caller's limits: a cut that breaks a limit is not made (the face stays and is counted)
        const std::vector<V> q = warpedQuad(0.05);
        CutStats st;
        auto pcs = cutPolygon(q.data(), nullptr, 4, rules, [](const Piece&, const Piece&) { return 2.0; }, &st);
        checkTrue("limit-breaking cut not made", "score 2 for every cut", "1 piece, counted", pcs.size() == 1 && st.cuts == 0 && st.limitBroken == 1);
        CutRules strict = rules;
        strict.keepLimits = false;
        pcs = cutPolygon(q.data(), nullptr, 4, strict, [](const Piece&, const Piece&) { return 2.0; }, &st);
        checkTrue("planarStrict: the cut is made and counted", "", "2 pieces", pcs.size() == 2 && st.limitBroken == 1);
        pcs = cutPolygon(q.data(), nullptr, 4, strict, [](const Piece&, const Piece&) { return 6.0; }, &st);
        checkTrue("invalid cut never made", "score 6 >= hardScore", "1 piece", pcs.size() == 1 && st.cuts == 0 && st.unresolved == 1);
        // of two admissible diagonals the one that keeps the limit is taken
        pcs = cutPolygon(q.data(), nullptr, 4, rules, [](const Piece& a, const Piece&) { return a[0] == 0 ? 2.0 : 0.5; }, &st);
        checkTrue("limit-keeping diagonal preferred", "diagonal 0-2 breaks the limit", "cut 1-3", pcs.size() == 2 && pcs[0][0] == 1);
    }
    std::printf("=== E. periodic pair: identical cuts, pieces paired again\n");
    {
        // face A and its partner B = T(A) (rotation 30 deg about x); B is stored in the cyclic convention:
        // vertex k of A <-> vertex (n - k) % n of B
        std::vector<V> a = saddleHexagon(0.08), img(6), b(6);
        a[1].z += 0.03; // no symmetry
        for (int k = 0; k < 6; ++k) img[k] = rotX(a[k], 30.0), b[(6 - k) % 6] = img[k];
        CutStats st;
        const auto pa = cutPolygon(a.data(), 6, rules, &st, img.data());
        const auto pb = mirrorPieces(pa, 6);
        checkTrue("same number of pieces", "", "true", pa.size() == pb.size() && pa.size() >= 2);
        bool pairOk = true, firstOk = true;
        for (size_t i = 0; i < pa.size() && i < pb.size(); ++i)
        {
            const size_t m = pa[i].size();
            pairOk = pairOk && pb[i].size() == m;
            for (size_t k = 0; k < m && pairOk; ++k) // vertex k of piece A <-> vertex (m - k) % m of piece B, by coordinates
                pairOk = norm(rotX(a[pa[i][k]], 30.0) - b[pb[i][(m - k) % m]]) < 1e-14;
            firstOk = firstOk && norm(rotX(a[pa[i][0]], 30.0) - b[pb[i][0]]) < 1e-14;
        }
        checkTrue("piece i of B is the image of piece i of A", "cyclic convention holds piece by piece", "true", pairOk);
        checkTrue("first vertices correspond", "", "true", firstOk);
        checkTrue("B pieces: connectivity of B", "", "true", connectivityOk(6, pb));
        checkTrue("both sides within tol", "measured on A and on B", "true", worstPieceW(a, pa) <= rules.tol && worstPieceW(b, pb) <= rules.tol);
        // orientation of the B pieces follows B (opposite to the image of A)
        bool orient = true;
        const V SB = areaVector(b, iota(6));
        for (auto& q : pb) orient = orient && dot(areaVector(b, q), SB) > 0;
        checkTrue("B pieces keep the orientation of B", "", "true", orient);
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
