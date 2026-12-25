// MiMesh tet cekirdegi baslangici (mimesh/mm_tet.hpp) - bagimsiz birim testleri: 3B Delaunay (Bowyer-Watson) gecerli,
// Delaunay ozelligi tam (komsu kuresi icinde nokta yok, tam predikatla denetlenir), dejenere girdiler (izgara: esduzlemli /
// eskureli, tekrarlanan nokta), hacim korunumu, sinir uygunluk hasadi.
#include "mimesh/mm_tetmesh.hpp"
#include <cmath>
#include <cstdio>
#include <random>
#ifndef M_PI // (not in <cmath> of a strict ISO C++ build, e.g. MinGW -std=c++17)
#define M_PI 3.14159265358979323846
#endif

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
        // reservation rounds (grid fill + refinement on all threads): the mesh does not depend on the thread count
        // nor on the run; the volume stays exact; the old serial path (reserve off) still meshes
        in.size = [](double, double, double) { return 0.12; };
        TetMeshOptions o1;
        o1.threads = 1, o1.reserve = true;
        TetOutput a1, a1b, a2, a4, off;
        const auto r1 = meshTets(in, a1, o1), r1b = meshTets(in, a1b, o1);
        o1.threads = 2;
        const auto r2 = meshTets(in, a2, o1);
        o1.threads = 4;
        const auto r4 = meshTets(in, a4, o1);
        o1.reserve = false;
        const auto r0 = meshTets(in, off, o1);
        auto vol = [&](const TetOutput& o) {
            double W = 0;
            for (std::size_t t = 0; t < o.tetVolume.size(); ++t)
            {
                const double* P[4];
                for (int k = 0; k < 4; ++k)
                {
                    const int q = o.tet[4 * t + std::size_t(k)];
                    P[k] = q < int(in.numPoints()) ? &in.xyz[3 * std::size_t(q)] : &o.newXyz[3 * std::size_t(q - int(in.numPoints()))];
                }
                W += pred::orient3d(P[0], P[1], P[2], P[3]) / 6;
            }
            return W;
        };
        check("rezervasyon: basarili, binlerce ic nokta", r1.ok && r2.ok && r4.ok && r1.newPoints > 2000);
        check("rezervasyon: hacim 8", std::fabs(vol(a1) - 8) < 1e-9 && std::fabs(vol(a4) - 8) < 1e-9);
        check("rezervasyon: kosudan kosuya ayni ag", r1b.ok && a1.tet == a1b.tet && a1.newXyz == a1b.newXyz);
        check("rezervasyon: 1 ve 2 is parcacigi ayni ag", a1.tet == a2.tet && a1.newXyz == a2.newXyz);
        check("rezervasyon: 1 ve 4 is parcacigi ayni ag", a1.tet == a4.tet && a1.newXyz == a4.newXyz);
        check("rezervasyon acikken ag eski yolunkinden baska (turlar calisti)", a1.tet != off.tet || a1.newXyz != off.newXyz);
        check("rezervasyon kapali: eski yol calisiyor, hacim 8", r0.ok && std::fabs(vol(off) - 8) < 1e-9 && off.newVolume.size() == r0.newPoints);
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
    {
        // A thin sector through its axis (30 degrees about x) with the options of 'mesher mimesh' (ODT in place, no quality
        // flips): the side nodes lie on their planes only to rounding (y = O(1e-13), as after a boundary-layer move) and the
        // nodes of side b are the rotated images of side a (periodic copy). Two neighbouring nodes of a and their images
        // are then coplanar AND cocircular to rounding, and the Delaunay tet of the four can be flat (volume ~1e-16: the
        // core mesh of tests/data/periyodik/pasta was rejected for one such tet). With TetMeshOptions::flatSplit meshTets
        // splits a flat tet of four fixed points with a point at its centroid. Variants 2 and 21 hold one flat tet each
        // without it.
        // Variant 20 needs the last resort of the boundary recovery (an edge of the flat end cap crossed by its other
        // diagonal on the hull: Delaunay3::splitEdgeAt + partVertex); it failed there before. (Variant 41 of this family
        // is recovered only with MIMESH_TET_KURTARMA_ERKEN=1 and is not used.)
        for (int variant : {0, 2, 7, 20, 21, 33})
        {
            TetInput in;
            const int n = 6;
            const double ang = 30.0 * M_PI / 180.0, c = std::cos(ang), s = std::sin(ang);
            auto add = [&](double x, double y, double z) {
                in.tags.push_back(in.tags.size() + 1), in.xyz.insert(in.xyz.end(), {x, y, z});
                return int(in.tags.size()) - 1;
            };
            std::vector<int> ax(n + 1), a1(n + 1), a2(n + 1), b1(n + 1), b2(n + 1);
            for (int i = 0; i <= n; ++i)
            {
                const double x = 3.1 * i + 0.37 * std::sin(1.7 * i + variant), r1 = 4.8 + 0.3 * std::sin(2.3 * i + 0.7 * variant), r2 = 9.0;
                const double y1 = 1e-13 * std::sin(5.1 * i + variant), y2 = 1e-13 * std::cos(3.3 * i + variant);
                ax[std::size_t(i)] = add(x, 0, 0);
                a1[std::size_t(i)] = add(x, y1, r1), a2[std::size_t(i)] = add(x, y2, r2);
                b1[std::size_t(i)] = add(x, c * y1 - s * r1, s * y1 + c * r1), b2[std::size_t(i)] = add(x, c * y2 - s * r2, s * y2 + c * r2);
            }
            auto tri = [&](int f, int p, int q, int r) { in.tri.insert(in.tri.end(), {p, q, r}), in.triFace.push_back(f); };
            for (std::size_t i = 0; i < std::size_t(n); ++i)
            {
                for (int side = 0; side < 2; ++side)
                {
                    const auto &r1 = side ? b1 : a1, &r2 = side ? b2 : a2;
                    tri(1 + side, ax[i], ax[i + 1], r1[i + 1]), tri(1 + side, ax[i], r1[i + 1], r1[i]);
                    tri(1 + side, r1[i], r1[i + 1], r2[i + 1]), tri(1 + side, r1[i], r2[i + 1], r2[i]);
                }
                tri(3, a2[i], a2[i + 1], b2[i + 1]), tri(3, a2[i], b2[i + 1], b2[i]);
            }
            for (int e = 0; e < 2; ++e)
            {
                const std::size_t i = e ? std::size_t(n) : 0;
                tri(4 + e, ax[i], a1[i], b1[i]), tri(4 + e, a1[i], a2[i], b2[i]), tri(4 + e, a1[i], b2[i], b1[i]);
            }
            TetVolume v;
            v.tag = 1;
            for (int f = 1; f <= 5; ++f) v.faces.push_back({f, true});
            const bool oriented = orientVolume(in, v);
            in.volumes.push_back(v);
            double vSurf = 0; // enclosed volume from the oriented surface
            for (std::size_t t = 0; t < in.triFace.size(); ++t)
            {
                const double *p = &in.xyz[3 * std::size_t(in.tri[3 * t])], *q = &in.xyz[3 * std::size_t(in.tri[3 * t + 1])], *r = &in.xyz[3 * std::size_t(in.tri[3 * t + 2])];
                const double det = p[0] * (q[1] * r[2] - q[2] * r[1]) - p[1] * (q[0] * r[2] - q[2] * r[0]) + p[2] * (q[0] * r[1] - q[1] * r[0]);
                vSurf += (v.faces[std::size_t(in.triFace[t] - 1)].second ? 1 : -1) * det / 6;
            }
            in.size = [](double, double, double) { return 6.0; };
            TetMeshOptions o;
            o.odtRounds = 4, o.odtInPlace = true, o.qualityFlips = false, o.refine = 1.2, o.sliverFix = 0.3, o.sliverSplit = 0;
            if (variant == 2 || variant == 21) // without the split (the default) these two hold a flat tet
            {
                TetOutput o0;
                const auto m0 = meshTets(in, o0, o);
                std::vector<double> x0 = in.xyz;
                x0.insert(x0.end(), o0.newXyz.begin(), o0.newXyz.end());
                int flat0 = 0;
                for (std::size_t t = 0; t < o0.tetVolume.size(); ++t)
                {
                    const double* P[4];
                    for (std::size_t k = 0; k < 4; ++k) P[k] = &x0[3 * std::size_t(o0.tet[4 * t + k])];
                    double l2 = 0;
                    for (int i = 0; i < 4; ++i)
                        for (int k = i + 1; k < 4; ++k)
                            l2 = std::max(l2, (P[i][0] - P[k][0]) * (P[i][0] - P[k][0]) + (P[i][1] - P[k][1]) * (P[i][1] - P[k][1]) + (P[i][2] - P[k][2]) * (P[i][2] - P[k][2]));
                    flat0 += !(pred::orient3d(P[0], P[1], P[2], P[3]) / 6 > 1e-14 * l2 * std::sqrt(l2));
                }
                check(("eksenden gecen ince sektor (varyant " + std::to_string(variant) + "): bolme kapaliyken duz tet var (testin konusu)").c_str(),
                      m0.ok && flat0 == 1 && m0.splits == 0);
            }
            o.flatSplit = 1e-9; // the last resort of 'mesher mimesh' (MiMesh.FlatTetSplit)
            TetOutput out;
            const auto m = meshTets(in, out, o);
            std::vector<double> x = in.xyz;
            x.insert(x.end(), out.newXyz.begin(), out.newXyz.end());
            int flat = 0;
            double V = 0;
            for (std::size_t t = 0; t < out.tetVolume.size(); ++t)
            {
                const double* P[4];
                for (std::size_t k = 0; k < 4; ++k) P[k] = &x[3 * std::size_t(out.tet[4 * t + k])];
                const double vol = pred::orient3d(P[0], P[1], P[2], P[3]) / 6;
                double l2 = 0;
                for (int i = 0; i < 4; ++i)
                    for (int k = i + 1; k < 4; ++k)
                        l2 = std::max(l2, (P[i][0] - P[k][0]) * (P[i][0] - P[k][0]) + (P[i][1] - P[k][1]) * (P[i][1] - P[k][1]) + (P[i][2] - P[k][2]) * (P[i][2] - P[k][2]));
                V += vol, flat += !(vol > 1e-14 * l2 * std::sqrt(l2)); // polyMesher's zero-volume test of the core tets
            }
            const std::string w = "eksenden gecen ince sektor (varyant " + std::to_string(variant) + "): ";
            check((w + "yuzey yonlendirildi, ag tamam").c_str(), oriented && m.ok && !out.tetVolume.empty());
            check((w + "duz (sifir hacimli) tet yok").c_str(), flat == 0);
            check((w + "hacim korunuyor").c_str(), std::abs(V / std::abs(vSurf) - 1) < 1e-9);
            if (variant == 2 || variant == 21) check((w + "duz tet bir noktayla bolundu").c_str(), m.splits >= 1);
        }
    }
    {
        // needleSplit: a short protected edge (two nodes 0.03 apart on the axis) of half a wheel of far points (radius
        // ~1.3; the two on the hull at 0.45, as the needle triangles of a surface): every tet on it has shape <= sqrt(6) e / L. A point beside the edge raises the worst shape
        // of the tets it replaces; the triangulation stays valid, and a tet without a short protected edge is refused
        std::vector<double> x{0, 0, -0.015, 0, 0, 0.015};
        for (int i = 0; i < 6; ++i)
        {
            // (half a wheel: the short edge lies on the hull, as a boundary edge does)
            const double a = 3.141592653589793 * (0.08 + 0.84 * i / 5), r = (i == 0 || i == 5 ? 0.45 : 1.3) + 0.03 * i; // (near on the hull: the needle triangles)
            x.push_back(r * std::cos(a)), x.push_back(r * std::sin(a)), x.push_back(0.02 * (i % 2));
        }
        x.push_back(0.1), x.push_back(0.3), x.push_back(1.2), x.push_back(-0.1), x.push_back(0.3), x.push_back(-1.2);
        Delaunay3 d(x);
        d.dropFar();
        check("igne: baslangic gecerli", d.valid());
        std::vector<int> region(d.slots(), 0);
        int T = -1, other = -1;
        double q0 = 1e300;
        for (std::size_t t = 0; t < d.slots(); ++t)
        {
            if (!d.alive(int(t))) continue;
            int n01 = 0;
            for (int i = 0; i < 4; ++i) n01 += d.vert(int(t), i) < 2;
            if (n01 == 2) q0 = std::min(q0, d.shape(int(t))), T = int(t);
            else other = int(t);
        }
        check("igne: kisa kenarda tet var ve kotu", T >= 0 && q0 < 0.11);
        check("igne: korunmayan kisa kenar reddedilir", T >= 0 && d.needleSplit(T, region, 0.11) < 0);
        d.protectEdge(0, 1);
        check("igne: kisa kenari olmayan tet reddedilir", other >= 0 && d.needleSplit(other, region, 0.11) < 0);
        const std::size_t np0 = d.numAllPoints();
        int nv = -1;
        for (std::size_t t = 0; t < d.slots() && nv < 0; ++t) // (the first tet on the edge that takes a point)
        {
            if (!d.alive(int(t))) continue;
            int n01 = 0;
            for (int i = 0; i < 4; ++i) n01 += d.vert(int(t), i) < 2;
            if (n01 == 2) nv = d.needleSplit(int(t), region, 0.11);
        }
        check("igne: nokta eklendi", nv >= 0 && d.numAllPoints() == np0 + 1);
        check("igne: ag gecerli", d.valid());
        double q1 = 1e300;
        bool regOk = region.size() >= d.slots();
        for (std::size_t t = 0; t < d.slots() && regOk; ++t)
        {
            if (!d.alive(int(t))) continue;
            regOk = region[t] == 0;
            int n01 = 0;
            for (int i = 0; i < 4; ++i) n01 += d.vert(int(t), i) < 2;
            if (n01 == 2) q1 = std::min(q1, d.shape(int(t)));
        }
        check("igne: yeni tetlerin bolgesi tasindi", regOk);
        check("igne: kisa kenardaki en kotu tet iyilesti", nv >= 0 && q1 > q0 + 1e-6);
    }
    {
        // lastMade: the tets of the last insertion, when tracking is on
        std::vector<double> x;
        std::mt19937 g2(11);
        std::uniform_real_distribution<double> U2(0, 1);
        for (int i = 0; i < 200; ++i)
            for (int k = 0; k < 3; ++k) x.push_back(U2(g2));
        Delaunay3 d(x);
        d.trackMade(true);
        const int v = d.addSteiner(0.5, 0.5, 0.5);
        bool all = v >= 0 && !d.lastMade().empty();
        std::size_t starN = 0;
        for (std::size_t t = 0; t < d.slots(); ++t)
            if (d.alive(int(t)))
                for (int i = 0; i < 4; ++i) starN += d.vert(int(t), i) == v;
        for (int t : d.lastMade()) all = all && d.alive(t) && (d.vert(t, 0) == v || d.vert(t, 1) == v || d.vert(t, 2) == v || d.vert(t, 3) == v);
        check("lastMade: son eklemenin tetleri (yildizin tamami)", all && starN == d.lastMade().size());
        d.trackMade(false);
    }
    {
        // SizedPointSearch: a fine wall patch (size 1) and a coarse far field (size 150), as around an aircraft: the
        // answer of a search over all points, and a query near the wall does not read the whole wall
        std::vector<double> x, h;
        for (int i = 0; i < 120; ++i)
            for (int j = 0; j < 120; ++j) x.push_back(i), x.push_back(j), x.push_back(0), h.push_back(1 + 0.3 * U(g));
        for (int i = 0; i < 300; ++i)
        {
            for (int k = 0; k < 3; ++k) x.push_back(3000 * (U(g) - 0.5));
            h.push_back(150);
        }
        const double f = 0.45;
        const SizedPointSearch s(x, h.size(), h, f, 3000);
        bool same = true;
        std::size_t seen = 0, nNear = 0;
        const int nq = 2000;
        for (int q = 0; q < nq; ++q)
        {
            const double y[3] = {120 * U(g), 120 * U(g), 8 * U(g)}, hy = 1 + 0.2 * y[2];
            bool all = false;
            for (std::size_t i = 0; i < h.size(); ++i)
            {
                const double d2 = (x[3 * i] - y[0]) * (x[3 * i] - y[0]) + (x[3 * i + 1] - y[1]) * (x[3 * i + 1] - y[1]) + (x[3 * i + 2] - y[2]) * (x[3 * i + 2] - y[2]);
                all = all || d2 < f * (hy + h[i]) * f * (hy + h[i]);
            }
            same = same && s.nearPoint(y, hy, &seen) == all, nNear += all;
        }
        check("boyutlu arama: butun noktalari tarayan aramayla ayni", same && nNear > 0 && nNear < std::size_t(nq));
        check("boyutlu arama: sorgu basina okunan nokta < 200 (14400 duvar noktasi)", seen < 200u * std::size_t(nq));
    }
    {
        // liveFrom: exactly the vertices that have a live tet (not the dropped far vertices), highest first
        std::vector<double> x;
        for (int i = 0; i < 300; ++i)
            for (int k = 0; k < 3; ++k) x.push_back(U(g));
        Delaunay3 d(x);
        d.dropFar();
        const int v = d.addSteiner(0.5, 0.5, 0.5);
        const std::vector<int> live = d.liveFrom(int(x.size() / 3));
        check("liveFrom: yalniz tetli noktalar", v >= 0 && live == std::vector<int>{v});
        std::vector<char> has(d.numAllPoints(), 0);
        for (std::size_t t = 0; t < d.slots(); ++t)
            if (d.alive(int(t)))
                for (int i = 0; i < 4; ++i) has[std::size_t(d.vert(int(t), i))] = 1;
        const std::vector<int> all = d.liveFrom(0);
        check("liveFrom: azalan sirada, eksiksiz", std::is_sorted(all.rbegin(), all.rend()) && long(all.size()) == long(std::count(has.begin(), has.end(), char(1))));
    }
    std::printf("mimesh_tet: %d gecti, %d basarisiz\n", nPass, nFail);
    return nFail ? 1 : 0;
}
