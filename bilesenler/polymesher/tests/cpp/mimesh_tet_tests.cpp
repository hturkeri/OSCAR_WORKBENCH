// MiMesh tet cekirdegi baslangici (mimesh/mm_tet.hpp) - bagimsiz birim testleri: 3B Delaunay (Bowyer-Watson) gecerli,
// Delaunay ozelligi tam (komsu kuresi icinde nokta yok, tam predikatla denetlenir), dejenere girdiler (izgara: esduzlemli /
// eskureli, tekrarlanan nokta), hacim korunumu, sinir uygunluk hasadi.
#include "mimesh/mm_tetmesh.hpp"
#include <cmath>
#include <cstdio>
#include <random>

using namespace pm::mimesh;
static int nPass = 0, nFail = 0;
static void check(const char* what, bool ok)
{
    if (ok) ++nPass;
    else ++nFail, std::printf("BASARISIZ: %s\n", what);
}
static double volume(const std::vector<double>& x, const Delaunay3& d)
{
    double V = 0;
    d.forEachTet([&](const int* v) { V += pred::orient3d(&x[3 * std::size_t(v[0])], &x[3 * std::size_t(v[1])], &x[3 * std::size_t(v[2])], &x[3 * std::size_t(v[3])]) / 6; });
    return V;
}

int main()
{
    std::mt19937 g(7);
    std::uniform_real_distribution<double> U(0, 1);
    {
        std::vector<double> x;
        for (int i = 0; i < 3000; ++i)
            for (int k = 0; k < 3; ++k) x.push_back(U(g));
        Delaunay3 d(x);
        check("rastgele: yapi gecerli", d.valid());
        check("rastgele: Delaunay ihlali yok", d.nonDelaunayFaces() == 0);
        check("rastgele: tet sayisi makul (~6.5 n)", d.numTets() > 15000 && d.numTets() < 22000);
    }
    {
        std::vector<double> x;
        for (int i = 0; i < 8; ++i)
            for (int j = 0; j < 8; ++j)
                for (int k = 0; k < 8; ++k) x.push_back(i), x.push_back(j), x.push_back(k);
        x.push_back(2), x.push_back(3), x.push_back(4); // repeated point
        Delaunay3 d(x);
        check("izgara: yapi gecerli", d.valid());
        check("izgara: Delaunay ihlali yok", d.nonDelaunayFaces() == 0);
        check("izgara: tekrarlanan nokta atlandi", d.stats().duplicates == 1);
        check("izgara: hacim 7^3", std::abs(volume(x, d) - 343.0) < 1e-9);
    }
    {
        std::vector<double> x;
        for (int i = 0; i < 500; ++i)
        {
            const double t = U(g) * 6.283185307179586, u = std::acos(2 * U(g) - 1);
            x.push_back(std::sin(u) * std::cos(t)), x.push_back(std::sin(u) * std::sin(t)), x.push_back(std::cos(u));
        }
        Delaunay3 d(x);
        check("kure yuzeyi (eskureli yakin): gecerli ve Delaunay", d.valid() && d.nonDelaunayFaces() == 0);
    }
    {
        // a cube surface mesh (2x2 grid per face) as tet input: Delaunay of its points recovers every boundary triangle
        TetInput in;
        TetVolume v;
        v.tag = 1;
        std::map<std::array<int, 3>, int> id;
        auto pt = [&](int a, int b, int c) {
            auto it = id.find({a, b, c});
            if (it != id.end()) return it->second;
            const int i = int(in.tags.size());
            id[{a, b, c}] = i, in.tags.push_back(std::size_t(i + 1)), in.xyz.push_back(a), in.xyz.push_back(b), in.xyz.push_back(c);
            return i;
        };
        for (int f = 0; f < 6; ++f)
        {
            const int ax = f / 2, side = f % 2 ? 2 : 0;
            for (int i = 0; i < 2; ++i)
                for (int j = 0; j < 2; ++j)
                {
                    auto P = [&](int a, int b) {
                        int c[3];
                        c[ax] = side, c[(ax + 1) % 3] = a, c[(ax + 2) % 3] = b;
                        return pt(c[0], c[1], c[2]);
                    };
                    // diagonals alternate so that no 4 cospherical points make the triangulation ambiguous on a face
                    const int p00 = P(i, j), p10 = P(i + 1, j), p11 = P(i + 1, j + 1), p01 = P(i, j + 1);
                    const int tri[2][3] = {{p00, p10, p11}, {p00, p11, p01}};
                    for (auto& t : tri) in.tri.insert(in.tri.end(), t, t + 3), in.triFace.push_back(f + 1);
                }
            v.faces.push_back({f + 1, true});
        }
        orientVolume(in, v);
        in.volumes.push_back(v);
        const auto r = harvestConformity(in, true);
        check("kup yuzeyi: kapali", checkClosed(in).empty());
        check("kup yuzeyi: Delaunay gecerli", r.structureOk && r.nonDelaunay == 0);
        check("kup yuzeyi: hasat sayilari (48 ucgen, 72 kenar)", r.triangles == 48 && r.edges == 72);
        // a square split by either diagonal is Delaunay (4 cocircular points): only the count is fixed, not which ones
        check("kup yuzeyi: eksik ucgen her eksik kenar icin 2", r.missingTriangles == 2 * r.missingEdges);
        // the faces' own diagonals (fixed above) are brought back by flips; the surface stays as it is
        const auto rr = harvestConformity(in, false, true);
        check("kup yuzeyi: takas + ic Steiner ile kurtarma tam", rr.edgeStuck + rr.edgeCol + rr.faceStuck + rr.faceCol == 0 && rr.structureAfter);
        check("kup yuzeyi: kurtarilacak kenar vardi", r.missingEdges > 0 || rr.edgeRec == 0);
        // full volume mesh with a size of 0.4 (edge 2): volume exact, every tet in volume 1, no slivers after the
        // quality pass
        in.size = [](double, double, double) { return 0.4; };
        TetOutput out;
        const auto m = meshTets(in, out);
        double V = 0;
        bool tagged = true;
        for (std::size_t t = 0; t < out.tetVolume.size(); ++t)
        {
            const double* P[4];
            for (int k = 0; k < 4; ++k)
            {
                const int q = out.tet[4 * t + std::size_t(k)];
                P[k] = q < int(in.numPoints()) ? &in.xyz[3 * std::size_t(q)] : &out.newXyz[3 * std::size_t(q - int(in.numPoints()))];
            }
            V += pred::orient3d(P[0], P[1], P[2], P[3]) / 6;
            tagged = tagged && out.tetVolume[t] == 1;
        }
        check("kup hacim agi: basarili", m.ok && out.failures.empty());
        check("kup hacim agi: hacim 8", std::fabs(V - 8) < 1e-9);
        check("kup hacim agi: ic noktalar eklendi", m.newPoints > 20 && out.newVolume.size() == m.newPoints);
        check("kup hacim agi: tetler hacim 1'de", tagged);
        check("kup hacim agi: en kucuk dihedral > 10 derece", m.minDihedral > 10);
    }
    {
        // blunt trailing edge cap under a thin boundary layer (kanat-govde, MiMesh): a flat strip of cocircular quads,
        // the wing caps beside it mirror-symmetric, so the tets outside the strip have vertices coplanar with its
        // edges. The strip diagonal a-b (points 9 and 16) is not made by flips; one point outside the strip that
        // replaces only the tets there (sideChain + addSteinerInto) gives the 4-4 flip.
        const double P[][3] = {
            {-0.4558, -0.6242, 0.9435},
            {-0.9763, -0.7421, -0.2719},
            {-0.4850, -0.6282, -0.4862},
            {-0.4758, -0.6270, -0.0145},
            {-0.4644, -0.6254, 0.4633},
            {-0.4895, -0.6285, -0.9385},
            {-0.9566, -0.7394, 0.2010},
            {-0.0000, -0.4859, -1.1981},
            {-0.0000, -0.4859, -0.7188},
            {-0.0000, -0.4859, -0.2396},
            {0.0000, -0.4859, 0.2396},
            {0.0000, -0.4859, 0.7189},
            {0.0000, -0.4859, 1.1981},
            {-0.0000, 0.4859, -1.1981},
            {-0.0000, 0.4859, -0.7188},
            {-0.0000, 0.4859, -0.2396},
            {0.0000, 0.4859, 0.2396},
            {0.0000, 0.4859, 0.7189},
            {0.0000, 0.4859, 1.1981},
            {-0.4558, 0.6242, 0.9435},
            {-0.9763, 0.7421, -0.2719},
            {-0.4850, 0.6282, -0.4862},
            {-0.4758, 0.6270, -0.0145},
            {-0.4644, 0.6254, 0.4633},
            {-0.4895, 0.6285, -0.9385},
            {-0.9566, 0.7394, 0.2010},
        };
        std::vector<double> x;
        for (auto& p : P) x.insert(x.end(), p, p + 3);
        Delaunay3 d(x);
        d.dropFar();
        const int a = 9, b = 16;
        Delaunay3 c = d;
        check("firar kenari seridi: kosegen takasla kurulamiyor (dejenere halka)", !d.hasEdge(a, b) && c.recoverEdge(a, b) == Delaunay3::Rec::Stuck);
        const double out[3] = {-1, 0, 0};
        const std::vector<int> ch = d.sideChain(a, b, out);
        check("firar kenari seridi: dis taraf zinciri bulundu", !ch.empty());
        const int v = d.addSteinerInto(-0.054, 0, 0, ch);
        check("firar kenari seridi: dis noktayla kosegen kuruldu", v >= 0 && d.recoverEdge(a, b) == Delaunay3::Rec::Recovered && d.valid());
    }
    std::printf("mimesh_tet: %d gecti, %d basarisiz\n", nPass, nFail);
    return nFail ? 1 : 0;
}
