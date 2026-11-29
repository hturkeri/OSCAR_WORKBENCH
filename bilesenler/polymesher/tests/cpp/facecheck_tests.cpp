// facecheck_tests.cpp - unit tests of pm_facecheck.hpp (face-face topology: OpenFOAM checkFaceFaces rules).
// Plain main(), no framework.  Build and run (from the repository root):
//   g++ -O1 -std=c++17 -I. tests/cpp/facecheck_tests.cpp -o facecheck_tests && ./facecheck_tests
// Every check prints: name | input | expected | actual | PASS/FAIL.  Exit code 1 if any check fails.
// The expected values are counted by hand from the definitions (OpenFOAM primitiveMeshCheck.C): duplicate = all
// vertices of the smaller face on the larger one, baffle = same vertex set, order = shared points not one consecutive
// run in both faces (same or reversed order); counts are faces (lower index of a failing pair).
#include "pm_facecheck.hpp"

#include <cstdio>
#include <string>
#include <vector>

static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, long expected, long actual)
{
    const bool ok = expected == actual;
    std::printf("%-46s | %-58s | exp %-6ld | act %-6ld | %s\n", name.c_str(), input.c_str(), expected, actual, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

using Faces = std::vector<std::vector<int>>;
static pfc::FaceFaceResult run(const Faces& F, bool flags = false)
{
    int nP = 0;
    for (auto& f : F)
        for (int v : f) nP = std::max(nP, v + 1);
    return pfc::checkFaceFaces(nP, int(F.size()), [&](int f) -> const std::vector<int>& { return F[f]; }, flags, 100);
}

int main()
{
    // ---- sharedRunConsecutive
    {
        const std::vector<int> A{0, 1, 2, 3, 4}, B{2, 1, 0, 5, 6};
        check("run: 3-chain reversed", "A=(0 1 2 3 4) B=(2 1 0 5 6), n=3", 1, pfc::sharedRunConsecutive(A, B, 3));
        const std::vector<int> C{3, 4, 0, 1, 7};
        check("run: wraps around index 0 in A", "A=(0 1 2 3 4) C=(3 4 0 1 7), n=4", 1, pfc::sharedRunConsecutive(A, C, 4));
        const std::vector<int> D{0, 9, 2, 8};
        check("run: two points, not adjacent in A", "A=(0 1 2 3 4) D=(0 9 2 8), n=2", 0, pfc::sharedRunConsecutive(A, D, 2));
        const std::vector<int> E{1, 0, 7, 8};
        check("run: one edge, reversed", "A=(0 1 2 3 4) E=(1 0 7 8), n=2", 1, pfc::sharedRunConsecutive(A, E, 2));
        const std::vector<int> G{0, 5, 1, 6};
        check("run: adjacent in A, not in B", "A=(0 1 2 3 4) G=(0 5 1 6), n=2", 0, pfc::sharedRunConsecutive(A, G, 2));
        const std::vector<int> H{4, 0, 1, 9};
        check("run: same direction, run across A's end", "A=(0 1 2 3 4) H=(4 0 1 9), n=3", 1, pfc::sharedRunConsecutive(A, H, 3));
    }
    // ---- unit cube: every pair shares an edge or nothing
    {
        const Faces cube{{0, 3, 2, 1}, {4, 5, 6, 7}, {0, 1, 5, 4}, {3, 7, 6, 2}, {0, 4, 7, 3}, {1, 2, 6, 5}};
        const auto r = run(cube);
        check("cube: duplicate", "6 quads", 0, r.duplicate);
        check("cube: order", "6 quads", 0, r.order);
        check("cube: baffle", "6 quads", 0, r.baffle);
    }
    // ---- triangle whose vertices are all vertices of a hexagon
    {
        const Faces F{{0, 1, 2, 3, 4, 5}, {0, 2, 4}};
        const auto r = run(F, true);
        check("triangle on hexagon: duplicate", "(0..5), (0 2 4)", 1, r.duplicate);
        check("triangle on hexagon: order (not counted)", "(0..5), (0 2 4)", 0, r.order);
        check("triangle on hexagon: flag of the triangle", "flag[1] bit 1", 1, r.flag[1] & 1);
        check("triangle on hexagon: pair kept", "pairs", 1, long(r.pairs.size()));
    }
    // ---- the PLANAR case: F and G share the chain 0-1-2; F cut along (0, 2)
    {
        const Faces before{{0, 1, 2, 3, 4}, {2, 1, 0, 5, 6}};
        const auto r0 = run(before);
        check("chain 0-1-2 shared, uncut: duplicate", "F=(0 1 2 3 4) G=(2 1 0 5 6)", 0, r0.duplicate);
        check("chain 0-1-2 shared, uncut: order", "F=(0 1 2 3 4) G=(2 1 0 5 6)", 0, r0.order);
        const Faces after{{2, 1, 0, 5, 6}, {0, 1, 2}, {2, 3, 4, 0}};
        const auto r1 = run(after, true);
        check("cut along (0,2): piece (0 1 2) inside G", "G, (0 1 2), (2 3 4 0)", 1, r1.duplicate);
        check("cut along (0,2): (2 3 4 0) / G non-consecutive", "shares 0, 2; not adjacent in G", 1, r1.order);
        check("cut along (0,2): flag of the piece (0 1 2)", "flag[1] bit 1", 1, r1.flag[1] & 1);
        check("cut along (0,2): flag of (2 3 4 0)", "flag[2] bit 4", 4, r1.flag[2] & 4);
        // the other diagonal (1, 3) is fine: pieces (1 2 3), (3 4 0 1); (3 4 0 1) shares 0, 1 with G (an edge)
        const Faces ok{{2, 1, 0, 5, 6}, {1, 2, 3}, {3, 4, 0, 1}};
        const auto r2 = run(ok);
        check("cut along (1,3): duplicate", "G, (1 2 3), (3 4 0 1)", 0, r2.duplicate);
        check("cut along (1,3): order", "G, (1 2 3), (3 4 0 1)", 0, r2.order);
    }
    // ---- same vertex set (baffle), and a non-consecutive pair of quads
    {
        const Faces F{{0, 1, 2, 3}, {3, 2, 1, 0}};
        const auto r = run(F);
        check("same vertex set: baffle", "(0 1 2 3), (3 2 1 0)", 1, r.baffle);
        check("same vertex set: duplicate", "(0 1 2 3), (3 2 1 0)", 0, r.duplicate);
        const Faces Q{{0, 1, 2, 3}, {0, 4, 2, 5}};
        const auto q = run(Q);
        check("quads sharing opposite corners: order", "(0 1 2 3), (0 4 2 5)", 1, q.order);
    }
    // ---- counting: one face with two failing partners counts once; thread count does not change the result
    {
        const Faces F{{0, 2, 4}, {0, 1, 2, 3, 4, 5}, {0, 6, 2, 7, 4, 8}};
        const auto r = run(F);
        check("one face, two larger faces: counted once", "(0 2 4) in two hexagons", 1, r.duplicate);
        check("two hexagons sharing 0, 2, 4: order", "non-consecutive", 1, r.order);
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
