// mm_islem_karsilastir.cpp - polyMesher'in cekirdekten istedigi islemler icin MiMesh / Gmsh karsilastirmasi
// (performans + dogruluk). Her islem pm::kern arayuzu uzerinden, polyMesher'in cagirdigi bicimde cagrilir.
//
// Derleme (polymesher kokunden): bash mimesh/tools/islem_derle.sh <gmsh-sdk> [cikti]
// Kullanim: mm_islem_karsilastir model.step [h]     h: hedef ag boyu (varsayilan: kosegen / 35)
// Cikti satirlari (tools/islem_ozet.py okur):
//   ISLEM <model> <islem> <cekirdek> <cagri> <toplam_s> <olcut>=<deger> ...
#include "../../pm_kernel_select.hpp"
#include "../mm_geom.hpp"
#include "../mm_store.hpp"
#include "../mm_tetmesh.hpp"
#include "../mm_dualest.hpp"
#include <chrono>
#include <cstdio>
#include <random>
#include <set>
#include <unordered_set>

using namespace pm;
using Clock = std::chrono::steady_clock;
static double secs(Clock::time_point a) { return std::chrono::duration<double>(Clock::now() - a).count(); }
static std::string M;

static void line(const char* op, const char* k, std::size_t calls, double s, const std::string& extra)
{
    std::printf("ISLEM %s %s %s %zu %.6f %s\n", M.c_str(), op, k, calls, s, extra.c_str());
    std::fflush(stdout);
}
static std::string kv(const char* k, double v)
{
    char b[96];
    std::snprintf(b, sizeof b, "%s=%.6g ", k, v);
    return b;
}
static double d3(const double* a, const double* b) { return std::sqrt((a[0] - b[0]) * (a[0] - b[0]) + (a[1] - b[1]) * (a[1] - b[1]) + (a[2] - b[2]) * (a[2] - b[2])); }

// surface mesh in the (Gmsh) store against the CAD (OCCT, exact): area, node and centroid deviation, angles
static void surfaceMetrics(const char* k, double seconds, mimesh::OccGeom& occ, double diag, double h)
{
    kern::MeshStore& m = kern::store();
    std::vector<std::size_t> nt;
    std::vector<double> xyz, par;
    m.getNodes(nt, xyz, par, -1, -1, false, false);
    std::unordered_map<std::size_t, std::size_t> at;
    for (std::size_t i = 0; i < nt.size(); ++i) at[nt[i]] = i;
    kern::vectorpair fs;
    occ.getEntities(fs, 2);
    double aMesh = 0, aCad = 0, minAng = 180, maxDevN = 0, maxDevC = 0, sumDevC = 0;
    std::size_t nTri = 0, below20 = 0, obtuse = 0, nC = 0;
    for (auto& [d, f] : fs)
    {
        double a;
        occ.getMass(2, f, a);
        aCad += a;
        std::vector<std::size_t> et, en;
        m.getElementsByType(2, et, en, f);
        std::vector<double> cent;
        for (std::size_t t = 0; t + 2 < en.size(); t += 3)
        {
            const double* P[3];
            bool ok = true;
            for (int j = 0; j < 3; ++j)
            {
                auto it = at.find(en[t + std::size_t(j)]);
                if (it == at.end()) { ok = false; break; }
                P[j] = &xyz[3 * it->second];
            }
            if (!ok) continue;
            ++nTri;
            const double u[3] = {P[1][0] - P[0][0], P[1][1] - P[0][1], P[1][2] - P[0][2]}, w[3] = {P[2][0] - P[0][0], P[2][1] - P[0][1], P[2][2] - P[0][2]};
            const double cr[3] = {u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]};
            aMesh += 0.5 * std::sqrt(cr[0] * cr[0] + cr[1] * cr[1] + cr[2] * cr[2]);
            double tmin = 180, tmax = 0;
            for (int j = 0; j < 3; ++j)
            {
                const double* A = P[j];
                const double* B = P[(j + 1) % 3];
                const double* C = P[(j + 2) % 3];
                const double x[3] = {B[0] - A[0], B[1] - A[1], B[2] - A[2]}, y[3] = {C[0] - A[0], C[1] - A[1], C[2] - A[2]};
                const double lx = std::sqrt(x[0] * x[0] + x[1] * x[1] + x[2] * x[2]), ly = std::sqrt(y[0] * y[0] + y[1] * y[1] + y[2] * y[2]);
                if (lx > 0 && ly > 0)
                {
                    const double ang = std::acos(std::max(-1.0, std::min(1.0, (x[0] * y[0] + x[1] * y[1] + x[2] * y[2]) / (lx * ly)))) * 57.29577951308232;
                    tmin = std::min(tmin, ang), tmax = std::max(tmax, ang);
                }
            }
            minAng = std::min(minAng, tmin), below20 += tmin < 20, obtuse += tmax > 90; // obtuse: circumcentre outside
            for (int q = 0; q < 3; ++q) cent.push_back((P[0][q] + P[1][q] + P[2][q]) / 3);
        }
        // centroid deviation (chord error), every 4th triangle
        std::vector<double> sub, cc, pp;
        for (std::size_t i = 0; i < cent.size() / 3; i += 4) sub.insert(sub.end(), &cent[3 * i], &cent[3 * i] + 3);
        if (!sub.empty())
        {
            occ.getClosestPoint(2, f, sub, cc, pp);
            for (std::size_t i = 0; i < sub.size() / 3; ++i)
            {
                const double dv = d3(&sub[3 * i], &cc[3 * i]);
                maxDevC = std::max(maxDevC, dv), sumDevC += dv, ++nC;
            }
        }
        std::vector<std::size_t> fn;
        std::vector<double> fx, fp, fc, fq;
        m.getNodes(fn, fx, fp, 2, f, false, false);
        if (!fx.empty())
        {
            occ.getClosestPoint(2, f, fx, fc, fq);
            for (std::size_t i = 0; i < fx.size() / 3; ++i) maxDevN = std::max(maxDevN, d3(&fx[3 * i], &fc[3 * i]));
        }
    }
    // polyMesher's pass-1 size of a node (mean length of its edges) and of a face (25th percentile over its nodes)
    std::string faceP25;
    {
        std::vector<std::size_t> et, en;
        m.getElementsByType(2, et, en);
        std::set<std::pair<std::size_t, std::size_t>> E;
        for (std::size_t i = 0; i + 2 < en.size(); i += 3)
            for (int e = 0; e < 3; ++e) E.insert(std::minmax(at[en[i + std::size_t(e)]], at[en[i + std::size_t((e + 1) % 3)]]));
        std::vector<double> sum(nt.size(), 0), cnt(nt.size(), 0);
        for (auto& [a, b] : E)
        {
            const double l = d3(&xyz[3 * a], &xyz[3 * b]);
            sum[a] += l, sum[b] += l, cnt[a] += 1, cnt[b] += 1;
        }
        std::vector<double> all;
        for (std::size_t i = 0; i < nt.size(); ++i)
            if (cnt[i] > 0) all.push_back(sum[i] / cnt[i] / h);
        std::sort(all.begin(), all.end());
        std::vector<double> fp;
        for (auto& [d, f] : fs)
        {
            std::vector<std::size_t> fn;
            std::vector<double> fx, fq;
            m.getNodes(fn, fx, fq, 2, f, true, false);
            std::vector<double> hs;
            for (auto t : fn)
                if (cnt[at[t]] > 0) hs.push_back(sum[at[t]] / cnt[at[t]] / h);
            std::sort(hs.begin(), hs.end());
            if (!hs.empty()) fp.push_back(hs[std::size_t(0.25 * double(hs.size() - 1))]);
            if (std::getenv("MIMESH_ISLEM_YUZ"))
            {
                std::vector<std::size_t> in2;
                std::vector<double> x2, q2;
                m.getNodes(in2, x2, q2, 2, f, false, false);
                std::vector<double> h2;
                for (auto t : in2)
                    if (cnt[at[t]] > 0) h2.push_back(sum[at[t]] / cnt[at[t]]);
                std::sort(h2.begin(), h2.end());
                std::fprintf(stderr, "[YUZ] %s yuz=%d ic=%zu p25=%.4g\n", k, f, in2.size(), h2.empty() ? 0.0 : h2[std::size_t(0.25 * double(h2.size() - 1))]);
            }
        }
        std::sort(fp.begin(), fp.end());
        faceP25 = kv("dugum_kenar_p25_h", all.empty() ? 0 : all[all.size() / 4]) + kv("dugum_kenar_p50_h", all.empty() ? 0 : all[all.size() / 2]) +
                  kv("yuz_p25_min_h", fp.empty() ? 0 : fp.front()) + kv("yuz_p25_medyan_h", fp.empty() ? 0 : fp[fp.size() / 2]);
    }
    line("yuzey_agi", k, 1, seconds,
         faceP25 + kv("ucgen", double(nTri)) + kv("alan_hata_yuzde", 100 * (aMesh - aCad) / aCad) + kv("dugum_sapma_kosegen", maxDevN / diag) +
             kv("merkez_sapma_max_h", maxDevC / h) + kv("merkez_sapma_ort_h", nC ? sumDevC / double(nC) / h : 0) + kv("en_kucuk_aci", minAng) +
             kv("aci20_alti_yuzde", nTri ? 100.0 * double(below20) / double(nTri) : 0) + kv("genis_aci_yuzde", nTri ? 100.0 * double(obtuse) / double(nTri) : 0));
}


// polyMesher's dual (pmDual: tetDualPoint 'blend'): dual point = circumcentre, pulled towards the centroid when its
// smallest barycentric coordinate is below beta = 0.04. A dual face per interior edge, from the dual points of the
// tets around it in rotation order; non-orthogonality = angle between the edge and the face's area normal.

static void tetMetrics(const char* k, double seconds, const std::vector<double>& X, const std::vector<int>& T, double vCad)
{
    double V = 0, md = 180;
    std::size_t b10 = 0, n = T.size() / 4;
    for (std::size_t t = 0; t < n; ++t)
    {
        const double* P[4];
        for (int j = 0; j < 4; ++j) P[j] = &X[3 * std::size_t(T[4 * t + std::size_t(j)])];
        V += std::fabs(mimesh::pred::orient3d(P[0], P[1], P[2], P[3])) / 6;
        const double m = mimesh::tetdetail::minDihedral(P[0], P[1], P[2], P[3]);
        md = std::min(md, m), b10 += m < 10;
    }
    line("tet_agi", k, 1, seconds,
         kv("tet", double(n)) + kv("hacim_hata_yuzde", vCad > 0 ? 100 * (V - vCad) / vCad : 0) + kv("en_kucuk_dihedral", md) +
             kv("dihedral10_alti_yuzde", n ? 100.0 * double(b10) / double(n) : 0));
    const mimesh::DualStats ds = mimesh::dualEstimate(X, T);
    line("dual_tahmini", k, 1, 0,
         kv("hucre", double(ds.cells)) + kv("cevrel_pay", ds.circ) + kv("nonortho_ort", ds.avg) + kv("nonortho_max", ds.max) + kv("nonortho40_ustu_yuzde", ds.over40));
}

int main(int argc, char** argv)
{
    if (argc < 2) { std::fprintf(stderr, "kullanim: mm_islem_karsilastir model.step [h]\n"); return 2; }
    const std::string file = argv[1];
    M = file.substr(file.find_last_of('/') + 1);
    M = M.substr(0, M.find_last_of('.'));
    std::string why;
    kern::Session& gs = kern::gmshKernel().s;
    gs.initialize();
    gs.setOptionNumber("General.Terminal", 0);
    gs.setOptionNumber("General.Verbosity", 0);

    // ---------------------------------------------------------------- 1. STEP import + topology
    kern::Geom& gg = kern::gmshKernel().g;
    kern::vectorpair imp;
    auto t0 = Clock::now();
    gs.addModel("g");
    gg.importShapes(file, imp);
    gg.synchronize();
    const double tImpG = secs(t0);
    mimesh::OccGeom occ;
    kern::Geom& og = occ;
    t0 = Clock::now();
    og.importShapes(file, imp);
    og.synchronize();
    occ.resolveFaceNames();
    const double tImpM = secs(t0);
    std::size_t cnt[2][4] = {};
    for (int d = 0; d < 4; ++d)
    {
        kern::vectorpair e;
        gg.getEntities(e, d), cnt[0][d] = e.size();
        og.getEntities(e, d), cnt[1][d] = e.size();
    }
    const bool sameTopo = std::equal(cnt[0], cnt[0] + 4, cnt[1]);
    line("step_okuma", "gmsh", 1, tImpG, kv("yuz", double(cnt[0][2])) + kv("egri", double(cnt[0][1])));
    line("step_okuma", "mimesh", 1, tImpM, kv("yuz", double(cnt[1][2])) + kv("egri", double(cnt[1][1])) + kv("topoloji_esit", sameTopo));
    double bb[6];
    og.getBoundingBox(-1, -1, bb[0], bb[1], bb[2], bb[3], bb[4], bb[5]);
    const double diag = std::sqrt((bb[3] - bb[0]) * (bb[3] - bb[0]) + (bb[4] - bb[1]) * (bb[4] - bb[1]) + (bb[5] - bb[2]) * (bb[5] - bb[2]));
    const double h = argc > 2 ? std::atof(argv[2]) : diag / 35;

    // ---------------------------------------------------------------- 2. geometry queries (one point per call, as polyMesher)
    if (sameTopo)
    {
        std::mt19937 rng(7);
        std::uniform_real_distribution<double> U(0, 1);
        kern::vectorpair fs, cs;
        og.getEntities(fs, 2), og.getEntities(cs, 1);
        struct Q
        {
            int dim, tag;
            std::vector<double> uv, x, probe;
        };
        std::vector<Q> qs;
        // points on the surface: OCCT values at random (u, v) inside the face's parameter box
        for (auto& [d, f] : fs)
        {
            std::vector<double> lo, hi;
            og.getParametrizationBounds(2, f, lo, hi);
            for (int i = 0; i < 12; ++i)
            {
                Q q{2, f, {lo[0] + (hi[0] - lo[0]) * (0.05 + 0.9 * U(rng)), lo[1] + (hi[1] - lo[1]) * (0.05 + 0.9 * U(rng))}, {}, {}};
                og.getValue(2, f, q.uv, q.x);
                if (q.x.size() != 3) continue;
                q.probe = q.x;
                for (int k = 0; k < 3; ++k) q.probe[std::size_t(k)] += (U(rng) - 0.5) * 0.04 * diag;
                qs.push_back(q);
            }
        }
        for (auto& [d, c] : cs)
        {
            std::string ty;
            og.getType(1, c, ty);
            if (ty == "Unknown" || ty == "Degenerated") continue; // no 3D curve (pole edge)
            std::vector<double> lo, hi;
            og.getParametrizationBounds(1, c, lo, hi);
            for (int i = 0; i < 6; ++i)
            {
                Q q{1, c, {lo[0] + (hi[0] - lo[0]) * (0.05 + 0.9 * U(rng))}, {}, {}};
                og.getValue(1, c, q.uv, q.x);
                if (q.x.size() != 3) continue;
                q.probe = q.x;
                for (int k = 0; k < 3; ++k) q.probe[std::size_t(k)] += (U(rng) - 0.5) * 0.04 * diag;
                qs.push_back(q);
            }
        }
        kern::Geom* K[2] = {&gg, &og};
        const char* KN[2] = {"gmsh", "mimesh"};
        for (int dim : {1, 2})
        {
            const std::string sfx = dim == 1 ? "_egri" : "_yuzey";
            // getValue
            std::vector<std::vector<double>> val(2);
            double tv[2] = {0, 0}, tc[2] = {0, 0}, tp[2] = {0, 0}, tn[2] = {0, 0}, tk[2] = {0, 0};
            std::vector<double> dist[2], rt[2], nrm[2], cur[2];
            std::size_t outBox[2] = {0, 0};
            std::size_t n = 0;
            for (int k = 0; k < 2; ++k)
            {
                for (auto& q : qs)
                {
                    if (q.dim != dim) continue;
                    std::vector<double> x, cp, pc, nv, cv, p2, x2;
                    auto a = Clock::now();
                    K[k]->getValue(dim, q.tag, q.uv, x);
                    tv[k] += secs(a);
                    val[std::size_t(k)].insert(val[std::size_t(k)].end(), x.begin(), x.end());
                    a = Clock::now();
                    K[k]->getClosestPoint(dim, q.tag, q.probe, cp, pc);
                    tc[k] += secs(a);
                    // a foot that is not on the (trimmed) entity does not count: OCCT's nearest point of the foot
                    // must be the foot itself (Gmsh may answer on the untrimmed curve / surface)
                    bool inBox = cp.size() == 3;
                    if (inBox)
                    {
                        std::vector<double> c2, p2x;
                        og.getClosestPoint(dim, q.tag, cp, c2, p2x);
                        inBox = c2.size() == 3 && d3(c2.data(), cp.data()) <= 1e-6 * diag;
                    }
                    outBox[k] += !inBox;
                    dist[k].push_back(cp.size() == 3 && inBox ? d3(cp.data(), q.probe.data()) : 1e300);
                    a = Clock::now();
                    K[k]->getParametrization(dim, q.tag, q.x, p2);
                    tp[k] += secs(a);
                    K[k]->getValue(dim, q.tag, p2, x2);
                    rt[k].push_back(x2.size() == 3 ? d3(x2.data(), q.x.data()) : 1e300);
                    a = Clock::now();
                    if (dim == 2) K[k]->getNormal(q.tag, q.uv, nv);
                    else K[k]->getDerivative(1, q.tag, q.uv, nv);
                    tn[k] += secs(a);
                    double l = nv.size() == 3 ? std::sqrt(nv[0] * nv[0] + nv[1] * nv[1] + nv[2] * nv[2]) : 0;
                    for (double& v : nv) v /= (l > 0 ? l : 1);
                    nrm[k].insert(nrm[k].end(), nv.begin(), nv.end());
                    a = Clock::now();
                    K[k]->getCurvature(dim, q.tag, q.uv, cv);
                    tk[k] += secs(a);
                    cur[k].push_back(cv.empty() ? 0 : std::fabs(cv[0]));
                }
            }
            n = dist[0].size();
            if (!n) continue;
            double dval = 0, nAng = 0, kRel = 0;
            std::size_t worseC[2] = {0, 0};
            double excessC[2] = {0, 0}, rtMax[2] = {0, 0};
            for (std::size_t i = 0; i < n; ++i)
            {
                dval = std::max(dval, d3(&val[0][3 * i], &val[1][3 * i]));
                if (nrm[0].size() >= 3 * (i + 1) && nrm[1].size() >= 3 * (i + 1))
                {
                    const double c = std::fabs(nrm[0][3 * i] * nrm[1][3 * i] + nrm[0][3 * i + 1] * nrm[1][3 * i + 1] + nrm[0][3 * i + 2] * nrm[1][3 * i + 2]);
                    nAng = std::max(nAng, std::acos(std::min(1.0, c)) * 57.29577951308232);
                }
                const double km = std::max(cur[0][i], cur[1][i]);
                if (km > 1e-9 / diag) kRel = std::max(kRel, std::fabs(cur[0][i] - cur[1][i]) / km);
                const double best = std::min(dist[0][i], dist[1][i]);
                for (int k = 0; k < 2; ++k)
                {
                    const double ex = dist[k][i] - best;
                    if (dist[k][i] > 1e299) continue; // counted as outside its box
                    if (ex > 1e-7 * diag) ++worseC[k];
                    excessC[k] = std::max(excessC[k], ex / diag);
                    rtMax[k] = std::max(rtMax[k], rt[k][i] / diag);
                }
            }
            for (int k = 0; k < 2; ++k)
            {
                line(("getValue" + sfx).c_str(), KN[k], n, tv[k], k ? kv("fark_kosegen", dval / diag) : "");
                line(("closestPoint" + sfx).c_str(), KN[k], n, tc[k], kv("uzak_kalan_yuzde", 100.0 * double(worseC[k]) / double(n)) + kv("fazla_mesafe_max_kosegen", excessC[k]) +
                                                                     kv("varlik_disi_yuzde", 100.0 * double(outBox[k]) / double(n)));
                line(("parametrization" + sfx).c_str(), KN[k], n, tp[k], kv("gidis_donus_hata_max_kosegen", rtMax[k]));
                line((dim == 2 ? "normal_yuzey" : "turev_egri"), KN[k], n, tn[k], k ? kv("aci_fark_max_derece", nAng) : "");
                line(("egrilik" + sfx).c_str(), KN[k], n, tk[k], k ? kv("bagil_fark_max", kRel) : "");
            }
        }
        // bounding boxes and areas / lengths
        double tb[2] = {0, 0}, tm[2] = {0, 0}, bbD = 0, massD = 0;
        std::size_t nb = 0;
        for (int dim : {1, 2})
        {
            kern::vectorpair e;
            og.getEntities(e, dim);
            for (auto& [d, t] : e)
            {
                double b[2][6], ms[2];
                for (int k = 0; k < 2; ++k)
                {
                    auto a = Clock::now();
                    K[k]->getBoundingBox(dim, t, b[k][0], b[k][1], b[k][2], b[k][3], b[k][4], b[k][5]);
                    tb[k] += secs(a);
                    a = Clock::now();
                    K[k]->getMass(dim, t, ms[k]);
                    tm[k] += secs(a);
                }
                for (int j = 0; j < 6; ++j) bbD = std::max(bbD, std::fabs(b[0][j] - b[1][j]) / diag);
                if (std::max(ms[0], ms[1]) > 0) massD = std::max(massD, std::fabs(ms[0] - ms[1]) / std::max(ms[0], ms[1]));
                ++nb;
            }
        }
        for (int k = 0; k < 2; ++k)
        {
            line("boundingBox", KN[k], nb, tb[k], k ? kv("fark_max_kosegen", bbD) : "");
            line("getMass", KN[k], nb, tm[k], k ? kv("bagil_fark_max", massD) : "");
        }
    }

    // ---------------------------------------------------------------- 3. curve + surface mesh, 4. tet
    auto setSizes = [&] {
        kern::session().setOptionNumber("Mesh.MeshSizeMax", h);
        kern::session().setOptionNumber("Mesh.MeshSizeMin", h / 4);
        kern::session().setOptionNumber("Mesh.MeshSizeFromCurvature", std::getenv("MIMESH_ISLEM_EGRILIK") ? std::atof(std::getenv("MIMESH_ISLEM_EGRILIK")) : 0.0);
        kern::session().setOptionNumber("Mesh.Algorithm", 6);
    };
    for (const char* k : {"gmsh", "mimesh"})
    {
        if (!kern::select(k, why)) { std::fprintf(stderr, "%s\n", why.c_str()); return 1; }
        kern::session().clearAll();
        kern::session().addModel(M);
        kern::geom().importShapes(file, imp);
        kern::geom().synchronize();
        setSizes();
        auto a = Clock::now();
        try
        {
            kern::mesher().generate(1);
            const double t1 = secs(a);
            std::vector<std::size_t> et, en;
            std::size_t nSeg = 0;
            kern::vectorpair cs;
            kern::geom().getEntities(cs, 1);
            for (auto& [d, c] : cs) { kern::store().getElementsByType(1, et, en, c); nSeg += et.size(); }
            line("egri_agi", k, 1, t1, kv("parca", double(nSeg)));
            a = Clock::now();
            kern::mesher().generate(2);
            surfaceMetrics(k, secs(a), occ, diag, h);
        }
        catch (std::exception& e)
        {
            line("yuzey_agi", k, 1, secs(a), std::string("HATA=") + e.what());
            continue;
        }
        if (std::string(k) != "gmsh") continue;
        // the tets on the same (Gmsh) surface mesh: MiMesh meshTets, then Gmsh generate(3)
        kern::vectorpair vs;
        kern::geom().getEntities(vs, 3);
        std::vector<int> vols;
        double vCad = 0;
        for (auto& [d, v] : vs)
        {
            vols.push_back(v);
            double mv;
            occ.getMass(3, v, mv);
            vCad += mv;
        }
        {
            mimesh::TetInput in = mimesh::collectTetInput(kern::geom(), kern::store(), vols);
            in.size = [&](double, double, double) { return h; };
            mimesh::TetOutput out;
            mimesh::TetMeshOptions topt;
            if (const char* e = std::getenv("MIMESH_TET_ODT")) topt.odtRounds = std::atoi(e), topt.qualityFlips = topt.odtRounds == 0;
            if (const char* e = std::getenv("MIMESH_TET_INCE")) topt.refine = std::atof(e);
            if (const char* e = std::getenv("MIMESH_TET_BOLME")) topt.sliverSplit = std::atof(e);
            if (const char* e = std::getenv("MIMESH_TET_SLIVER")) topt.sliverFix = std::atof(e);
            a = Clock::now();
            const auto r = mimesh::meshTets(in, out, topt);
            const double tm = secs(a);
            if (topt.odtRounds)
                std::fprintf(stderr, "[ODT] tur=%zu/%d bolme=%zu durma=%s\n", r.odtRounds, topt.odtRounds, r.splits,
                             r.odtStop.empty() ? "-" : r.odtStop.c_str());
            if (!r.ok)
            {
                std::string w = r.why;
                for (char& ch : w) ch = ch == ' ' ? '_' : ch;
                line("tet_agi", "mimesh", 1, tm, "HATA=" + w);
                line("sinir_kurtarma", "mimesh", 1, r.boundary.recoverSeconds,
                     kv("eksik_kenar", double(r.boundary.missingEdges)) + kv("steiner", double(r.boundary.steiner)) +
                         kv("kalan", double(r.boundary.edgeStuck + r.boundary.faceStuck)) + kv("dogrusal", double(r.boundary.edgeCol + r.boundary.faceCol)));
            }
            else
            {
                std::vector<double> X = in.xyz;
                X.insert(X.end(), out.newXyz.begin(), out.newXyz.end());
                tetMetrics("mimesh", tm, X, out.tet, vCad);
                line("sinir_kurtarma", "mimesh", 1, r.boundary.recoverSeconds,
                     kv("eksik_kenar", double(r.boundary.missingEdges)) + kv("steiner", double(r.boundary.steiner)) +
                         kv("kalan", double(r.boundary.edgeStuck + r.boundary.faceStuck)));
            }
        }
        a = Clock::now();
        kern::mesher().generate(3);
        const double tg = secs(a);
        std::vector<std::size_t> nt;
        std::vector<double> xyz, par;
        kern::store().getNodes(nt, xyz, par, -1, -1, false, false);
        std::unordered_map<std::size_t, int> at;
        for (std::size_t i = 0; i < nt.size(); ++i) at[nt[i]] = int(i);
        std::vector<int> T;
        for (int v : vols)
        {
            std::vector<std::size_t> et, en;
            kern::store().getElementsByType(4, et, en, v);
            for (std::size_t x : en) T.push_back(at[x]);
        }
        tetMetrics("gmsh", tg, xyz, T, vCad);
    }

    // ---------------------------------------------------------------- 5. mesh store: write / read 200k nodes, 400k triangles
    {
        kern::select("gmsh", why);
        kern::session().clearAll();
        kern::session().addModel(M + "_depo");
        kern::geom().importShapes(file, imp);
        kern::geom().synchronize();
        mimesh::Store own(kern::geom());
        kern::MeshStore* S[2] = {&kern::gmshKernel().m, &own};
        const char* KN[2] = {"gmsh", "mimesh"};
        const std::size_t N = 200000;
        std::vector<std::size_t> tags(N), tri;
        std::vector<double> X(3 * N);
        for (std::size_t i = 0; i < N; ++i) tags[i] = i + 1, X[3 * i] = double(i % 1000), X[3 * i + 1] = double(i / 1000), X[3 * i + 2] = 0;
        for (std::size_t i = 0; i + 1001 < N; i += 1)
            if ((i + 1) % 1000) tri.insert(tri.end(), {i + 1, i + 2, i + 1002, i + 1, i + 1002, i + 1001});
        kern::vectorpair fs;
        kern::geom().getEntities(fs, 2);
        const int f = fs.front().second;
        for (int k = 0; k < 2; ++k)
        {
            auto a = Clock::now();
            S[k]->addNodes(2, f, tags, X, {});
            S[k]->addElementsByType(f, 2, {}, tri);
            const double tw = secs(a);
            a = Clock::now();
            std::vector<std::size_t> nt, et, en;
            std::vector<double> xyz, par;
            for (int r = 0; r < 5; ++r)
            {
                S[k]->getNodes(nt, xyz, par, -1, -1, false, false);
                S[k]->getElementsByType(2, et, en, f);
            }
            const double tr = secs(a) / 5;
            const bool ok = nt.size() == N && en.size() == tri.size();
            line("depo_yazma", KN[k], 2, tw, kv("dugum", double(N)) + kv("ucgen", double(tri.size() / 3)));
            line("depo_okuma", KN[k], 2, tr, kv("dogru", ok));
            S[k]->clearMesh();
        }
    }
    return 0;
}
