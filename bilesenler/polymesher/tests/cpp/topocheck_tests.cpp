// topocheck_tests.cpp - unit tests of pm_topocheck.hpp (cells with fewer than 4 faces; boundary topology counts).
// Plain main(), no framework.  Build and run (from the repository root):
//   g++ -O1 -std=c++17 -fopenmp -I. tests/cpp/topocheck_tests.cpp -o topocheck_tests && ./topocheck_tests
// Every check prints: name | input | expected | actual | PASS/FAIL.  Exit code 1 if any check fails.
// Expected values are counted by hand from the fixtures below.
#include "pm_topocheck.hpp"

#include <cstdio>
#include <string>
#include <vector>

static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, long expected, long actual)
{
    const bool ok = expected == actual;
    std::printf("%-44s | %-60s | exp %-4ld | act %-4ld | %s\n", name.c_str(), input.c_str(), expected, actual, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

using Faces = std::vector<std::vector<int>>;
struct Mesh
{
    Faces faces;
    std::vector<int> owner, neigh; // neigh.size() = internal faces (they come first)
    int nCells = 0, nP = 0;
    int nI() const { return int(neigh.size()); }
};
static ptc::BoundaryTopo topo(const Mesh& m)
{
    return ptc::boundaryTopo(int(m.faces.size()), m.nI(), m.nP, m.nCells, m.owner.data(), m.neigh.data(), [&](int f) -> const std::vector<int>& { return m.faces[f]; }, 1);
}
static int few(const Mesh& m)
{
    return ptc::fewFaceCellsFromCounts(ptc::cellFaceCounts(m.nCells, int(m.faces.size()), m.nI(), m.owner.data(), m.neigh.data()));
}

// one hexahedron, points 0..7 (bottom 0-3, top 4-7), six boundary faces
static Mesh hex()
{
    Mesh m;
    m.nP = 8, m.nCells = 1;
    m.faces = {{0, 3, 2, 1}, {4, 5, 6, 7}, {0, 1, 5, 4}, {1, 2, 6, 5}, {2, 3, 7, 6}, {3, 0, 4, 7}};
    m.owner = {0, 0, 0, 0, 0, 0};
    return m;
}
// two stacked hexahedra sharing the face 4-5-6-7 (cells 0 and 1), points 0..11
static Mesh twoHex()
{
    Mesh m;
    m.nP = 12, m.nCells = 2;
    m.faces = {{4, 5, 6, 7},                                                                          // internal 0 | 1
               {0, 3, 2, 1}, {0, 1, 5, 4}, {1, 2, 6, 5}, {2, 3, 7, 6}, {3, 0, 4, 7},                  // cell 0 boundary
               {8, 9, 10, 11}, {4, 8, 9, 5}, {5, 9, 10, 6}, {6, 10, 11, 7}, {7, 11, 8, 4}};           // cell 1 boundary
    m.owner = {0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1};
    m.neigh = {1};
    return m;
}

int main()
{
    // ---- fewer than 4 faces
    {
        Mesh m = hex();
        check("fewFaces hex", "one hexahedron (6 faces)", 0, few(m));
        // a tetrahedron has exactly 4 faces: valid
        Mesh t;
        t.nP = 4, t.nCells = 1, t.faces = {{0, 2, 1}, {0, 1, 3}, {1, 2, 3}, {2, 0, 3}}, t.owner = {0, 0, 0, 0};
        check("fewFaces tet", "tetrahedron (4 faces): not flagged", 0, few(t));
        // a 2-face cell: two triangles on the same three points (zero-thickness sheet)
        Mesh s;
        s.nP = 3, s.nCells = 1, s.faces = {{0, 1, 2}, {0, 2, 1}}, s.owner = {0, 0};
        check("fewFaces sheet2", "cell of two faces on the same 3 points", 1, few(s));
        check("topo sheet2 dup", "the two faces have the same vertex set", 1, topo(s).dup);
        // a 3-face cell
        Mesh u;
        u.nP = 4, u.nCells = 1, u.faces = {{0, 1, 2}, {0, 2, 3}, {0, 3, 1}}, u.owner = {0, 0, 0};
        check("fewFaces sheet3", "cell of three faces", 1, few(u));
        // two hexes, one of them a 2-face cell next to a hex: cells 0 (hex, 6 faces incl. the shared one) and 1 (2 faces)
        Mesh w = twoHex();
        w.faces.resize(7), w.owner.resize(7); // cell 1 keeps only two faces: the shared one and boundary face 6
        check("fewFaces mixed", "hex + cell with the shared face and one wall face", 1, few(w));
        const std::vector<int> cnt = ptc::cellFaceCounts(w.nCells, int(w.faces.size()), w.nI(), w.owner.data(), w.neigh.data());
        check("cellFaceCounts", "face counts of the cells 0 / 1", 6 * 10 + 2, cnt[0] * 10 + cnt[1]);
        // CSR form
        const int start[4] = {0, 6, 8, 12};
        check("fewFaceCells CSR", "rows of 6, 2 and 4 faces", 1, ptc::fewFaceCells(start, 3));
    }
    // ---- boundary topology
    {
        Mesh h = hex();
        const ptc::BoundaryTopo a = topo(h);
        check("topo hex dup", "closed hex", 0, a.dup);
        check("topo hex nonManifold", "every edge on two faces", 0, a.nonManifold);
        check("topo hex misoriented", "outward faces: each edge once per direction", 0, a.misoriented);
        check("topo hex regions", "one connected region", 1, a.regions);
        check("topo hex ok", "ok()", 1, a.ok());
        Mesh t = twoHex();
        const ptc::BoundaryTopo b = topo(t);
        check("topo twoHex regions", "two cells joined by an internal face", 1, b.regions);
        check("topo twoHex dup", "the shared face is internal, counted once", 0, b.dup);
        // duplicate boundary face: the wall face 1-2-6-5 listed twice (second one reversed)
        Mesh d = h;
        d.faces.push_back({5, 6, 2, 1}), d.owner.push_back(0);
        const ptc::BoundaryTopo c = topo(d);
        check("topo duplicate wall", "wall face listed twice (same vertex set)", 1, c.dup);
        check("topo duplicate wall both", "...both on walls", 1, c.dupWall);
        check("topo duplicate not ok", "ok() false, defects >= 1", 1, !c.ok() && c.defects() >= 1);
        check("topo duplicate faces", "the pair is reported (2 face ids)", 2, long(c.dupFaces.size()));
        // an internal face that duplicates another internal face
        Mesh e = twoHex();
        e.faces.insert(e.faces.begin() + 1, {4, 5, 6, 7}), e.owner.insert(e.owner.begin() + 1, 0), e.neigh.push_back(1);
        const ptc::BoundaryTopo f = topo(e);
        check("topo duplicate internal", "two internal faces with one vertex set (not walls)", 1, f.dup);
        check("topo duplicate internal wall", "dupWall counts boundary pairs only", 0, f.dupWall);
        // repeated point
        Mesh r = hex();
        r.faces[1] = {4, 5, 5, 7};
        check("topo repeated", "a face lists a point twice", 1, topo(r).repeated);
        // missing wall face: the open edges are on one face only
        Mesh o = hex();
        o.faces.pop_back(), o.owner.pop_back();
        check("topo open edges", "5 of 6 faces: 4 edges on one face", 4, topo(o).nonManifold);
        // two disconnected cells
        Mesh x = hex(), y = hex();
        for (auto& fc : y.faces)
            for (int& v : fc) v += 8;
        for (int& c : y.owner) c = 1;
        x.faces.insert(x.faces.end(), y.faces.begin(), y.faces.end()), x.owner.insert(x.owner.end(), y.owner.begin(), y.owner.end());
        x.nP = 16, x.nCells = 2;
        check("topo two regions", "two separate hexes", 2, topo(x).regions);
        check("topo two regions ok", "disconnected regions alone are not a defect", 1, topo(x).ok());
    }
    // ---- Gmsh warning line
    {
        int n = -1, f = -1;
        check("gmsh warning", "\"Warning : 2 elements remain invalid in surface 78\"", 1, ptc::parseGmshInvalid("Warning : 2 elements remain invalid in surface 78", n, f));
        check("gmsh warning count", "count", 2, n);
        check("gmsh warning face", "surface tag", 78, f);
        check("gmsh warning bare", "\"13 elements remain invalid in surface 5\"", 13, (ptc::parseGmshInvalid("13 elements remain invalid in surface 5", n, f), n));
        check("gmsh other line", "\"Info : Meshing surface 78\" is not the warning", 0, ptc::parseGmshInvalid("Info    : Meshing surface 78 (Plane, Frontal-Delaunay)", n, f));
        check("gmsh no number", "\"elements remain invalid in surface 3\"", 0, ptc::parseGmshInvalid("elements remain invalid in surface 3", n, f));
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
