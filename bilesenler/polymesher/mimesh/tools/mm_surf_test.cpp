// mm_surf_test.cpp - MiMesh yuzey agini (mm_surfmesh.hpp) ayni modelde Gmsh'in yuzey agiyla karsilastirir (Faz 2 gelistirme araci).
// Geometri sorgulari Gmsh uzerinden (pm_kernel_gmsh.hpp); ag MiMesh'te uretilir, depoya yazilmaz.
// Kullanim: mm_surf_test model.step h [egrilik_N=0] [extend=1]
#include "../../pm_kernel_gmsh.hpp"
#include "../mm_surfmesh.hpp"
#include <chrono>
#include <cstdio>

using namespace pm;
static double q3(const mimesh::P3& a, const mimesh::P3& b, const mimesh::P3& c)
{
    double u[3], v[3], n[3];
    for (int k = 0; k < 3; ++k) u[k] = b[k] - a[k], v[k] = c[k] - a[k];
    n[0] = u[1] * v[2] - u[2] * v[1], n[1] = u[2] * v[0] - u[0] * v[2], n[2] = u[0] * v[1] - u[1] * v[0];
    const double A2 = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
    const double s = mimesh::dist(a, b) * mimesh::dist(a, b) + mimesh::dist(b, c) * mimesh::dist(b, c) + mimesh::dist(c, a) * mimesh::dist(c, a);
    return s > 0 ? 2 * std::sqrt(3.0) * A2 / s : 0;
}
struct Stat
{
    size_t tris = 0, nodes = 0;
    double qmin = 1, qsum = 0, lsum = 0;
    size_t nl = 0, bad = 0;
    void add(const mimesh::P3& a, const mimesh::P3& b, const mimesh::P3& c)
    {
        const double q = q3(a, b, c);
        qmin = std::min(qmin, q), qsum += q, ++tris, bad += q < 0.3;
        lsum += mimesh::dist(a, b) + mimesh::dist(b, c) + mimesh::dist(c, a), nl += 3;
    }
    void print(const char* n, double secs) const
    {
        std::printf("%-7s ucgen=%7zu  q_min=%.3f q_ort=%.3f q<0.3=%zu  kenar_ort=%.4g  sure=%.2fs\n", n, tris, qmin, tris ? qsum / tris : 0, bad, nl ? lsum / nl : 0, secs);
    }
};

int main(int argc, char** argv)
{
    if (argc < 3) { std::fprintf(stderr, "kullanim: mm_surf_test model.step h [egrilik_N] [extend]\n"); return 2; }
    const double h = std::atof(argv[2]);
    const double N = argc > 3 ? std::atof(argv[3]) : 0;
    const int ext = argc > 4 ? std::atoi(argv[4]) : 1;
    auto& K = kern::gmshKernel();
    K.s.initialize(0, nullptr, false, false);
    K.s.setOptionNumber("General.Terminal", 0);
    kern::vectorpair imp;
    K.g.importShapes(argv[1], imp, true, "");
    K.g.synchronize();
    K.s.setOptionNumber("Mesh.MeshSizeMax", h);
    K.s.setOptionNumber("Mesh.MeshSizeFromCurvature", N);
    K.s.setOptionNumber("Mesh.MeshSizeExtendFromBoundary", ext);
    K.s.setOptionNumber("Mesh.Algorithm", 6);
    // ---- MiMesh
    auto t0 = std::chrono::steady_clock::now();
    mimesh::SizeField sf(K.g);
    sf.sizeMax = h, sf.fromCurvature = N, sf.extendFromBoundary = ext != 0;
    mimesh::CurveMesher cm(K.g, sf);
    mimesh::FaceMesher fm(K.g, sf);
    kern::vectorpair cs, fs, ps;
    K.g.getEntities(ps, 0), K.g.getEntities(cs, 1), K.g.getEntities(fs, 2);
    std::map<int, mimesh::CurveMesh> curves;
    std::map<int, mimesh::CurveNodes> cn;
    std::map<std::size_t, mimesh::P3> X;
    std::size_t next = 0;
    std::map<int, std::size_t> pnode;
    for (auto& [d, p] : ps)
    {
        std::vector<double> x;
        K.g.getValue(0, p, {}, x);
        pnode[p] = ++next, X[next] = {x[0], x[1], x[2]};
    }
    for (auto& [d, c] : cs)
    {
        auto C = cm.mesh(c);
        mimesh::CurveNodes n;
        if (!C.degenerate)
        {
            n.ids.push_back(pnode.at(C.v0));
            for (size_t i = 1; i + 1 < C.t.size(); ++i) n.ids.push_back(++next), X[next] = C.x[i];
            n.ids.push_back(pnode.at(C.v1));
        }
        curves[c] = C, cn[c] = n;
    }
    Stat sm;
    int fail = 0;
    std::map<int, size_t> perFaceM;
    mimesh::tri2d::Options opt;
    if (const char* a = std::getenv("MM_ACCEPT")) opt.acceptRadius = std::atof(a);
    for (auto& [d, f] : fs)
    {
        auto F = fm.mesh(f, curves, cn, opt);
        if (!F.error.empty()) { std::printf("  yuz %d: MiMesh basaramadi: %s\n", f, F.error.c_str()); ++fail; continue; }
        std::vector<mimesh::P3> P(F.uv.size());
        for (size_t i = 0; i < F.nB; ++i) P[i] = X.at(F.bnd[i]);
        for (size_t i = F.nB; i < F.uv.size(); ++i) P[i] = F.x[i - F.nB];
        double fq = 1;
        for (auto& t : F.tri) sm.add(P[t[0]], P[t[1]], P[t[2]]), fq = std::min(fq, q3(P[t[0]], P[t[1]], P[t[2]]));
        if (fq < 0.3)
        {
            int nbv = 0;
            for (auto& t : F.tri)
                if (q3(P[t[0]], P[t[1]], P[t[2]]) == fq) nbv = (t[0] < int(F.nB)) + (t[1] < int(F.nB)) + (t[2] < int(F.nB));
            std::printf("  yuz %d: MiMesh q_min %.3f (%zu ucgen; en kotu ucgenin %d kosesi sinirda)\n", f, fq, F.tri.size(), nbv);
        }
        perFaceM[f] = F.tri.size();
    }
    const double tm = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    sm.print("MiMesh", tm);
    std::fflush(stdout);
    // ---- Gmsh
    t0 = std::chrono::steady_clock::now();
    K.h.generate(2);
    const double tg = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    Stat sg;
    std::vector<std::size_t> nt;
    std::vector<double> co, pa;
    K.m.getNodes(nt, co, pa, -1, -1, true, false);
    std::map<std::size_t, mimesh::P3> GX;
    for (size_t i = 0; i < nt.size(); ++i) GX[nt[i]] = {co[3 * i], co[3 * i + 1], co[3 * i + 2]};
    int orientPlus = 0, orientMinus = 0, nPlus = 0, nMinus = 0;
    std::map<int, size_t> perFaceG;
    for (auto& [d, f] : fs)
    {
        std::vector<std::size_t> et, en;
        K.m.getElementsByType(2, et, en, f, 0, 1);
        perFaceG[f] = en.size() / 3;
        for (size_t i = 0; i + 2 < en.size(); i += 3)
        {
            auto &a = GX[en[i]], &b = GX[en[i + 1]], &c = GX[en[i + 2]];
            sg.add(a, b, c);
            if (i == 0)
            { // orientation vs getNormal at the centroid
                mimesh::P3 m{(a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3, (a[2] + b[2] + c[2]) / 3};
                std::vector<double> cp, uv, nn;
                K.g.getClosestPoint(2, f, {m[0], m[1], m[2]}, cp, uv);
                K.g.getNormal(f, uv, nn);
                std::vector<double> dd;
                K.g.getDerivative(2, f, uv, dd);
                double tn[3], u[3], v[3];
                for (int k = 0; k < 3; ++k) u[k] = b[k] - a[k], v[k] = c[k] - a[k];
                tn[0] = u[1] * v[2] - u[2] * v[1], tn[1] = u[2] * v[0] - u[0] * v[2], tn[2] = u[0] * v[1] - u[1] * v[0];
                double suv[3] = {dd[1] * dd[5] - dd[2] * dd[4], dd[2] * dd[3] - dd[0] * dd[5], dd[0] * dd[4] - dd[1] * dd[3]};
                const double s = tn[0] * suv[0] + tn[1] * suv[1] + tn[2] * suv[2];
                (s > 0 ? orientPlus : orientMinus)++;
                (tn[0] * nn[0] + tn[1] * nn[1] + tn[2] * nn[2] > 0 ? nPlus : nMinus)++;
            }
        }
    }
    sg.print("Gmsh", tg);
    std::printf("MiMesh basaramayan yuz: %d / %zu ; Gmsh ucgen yonu (u x v'ye gore): + %d, - %d ; normale gore + %d - %d\n", fail, fs.size(), orientPlus, orientMinus, nPlus, nMinus);
    if (std::getenv("MM_PERFACE"))
        for (auto& [f, n] : perFaceG) std::printf("  yuz %d: Gmsh %zu MiMesh %zu\n", f, n, perFaceM.count(f) ? perFaceM[f] : 0);
    K.s.finalize();
    return 0;
}
