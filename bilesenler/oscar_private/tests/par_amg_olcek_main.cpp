// OSCAR Private — İP-8a2 GAMG ölçeklenme test sürücüsü (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ).
// Derleme (bkz. par_amg_olcek.sh):
//   g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_amg_olcek_main.cpp src/linearAlgebra/linsolve.cpp src/linearAlgebra/amg.cpp
//       src/parallel/decomposition/partition.cpp src/parallel/decomposition/decomp.cpp src/parallel/communication/comm_thread.cpp src/mesh/mesh.cpp src/io/mesh/polymesh_io.cpp src/core/json.cpp
// Problem: par_poisson_main.cpp ile aynı Poisson denklemi (iki noktalı akı; Dirichlet yamaları, diğerleri sıfır akı).
// Ölçülenler (her P, kümeleme kipi ve ölçekleme seçeneği için, ThreadWorld):
//   GAMG-FCG yineleme sayısı, dağıtık seviye sayısı, toplanan seviyenin global boyutu, rank 0 kuyruk seviyesi,
//   global operatör karmaşıklığı (dağıtık seviyeler; Σ(n+nnz)/(n0+nnz0)), GAMG belleği (tüm rank'lar toplamı ve en
//   büyük rank), kurulum ve çözüm süresi (duvar saati; 2 çekirdekli bulut VM'de ThreadWorld -> yalnız göreli),
//   1-rank çözümüne bağıl fark (--ref1), K kez tekrar bit aynılığı (--det K).
// Kullanım:
//   par_amg_olcek (--box NX,NY,NZ | --weak HÜCRE_RANK | --polymesh DIZIN) [--ranks 4,16,64] [--agg pair,quad]
//                 [--scaling on,off] [--reltol 1e-8] [--maxiter 500] [--det K] [--ref1] [--acc-limit 1e-6]
//                 [--dirichlet ad=değer,...] [--part rcb|graph] [--growth 1.5]
//   --weak C   : her P için ~C·P hücreli küp kutu (n = round((C·P)^(1/3)))
//   --polymesh şablonu "%P" içerirse her P için ayrı ağ okunur (örn. /tmp/poli_%P/constant/polyMesh; zayıf ölçekleme)
//   --growth G : (pair/quad ve ölçekleme ayrı ayrı) iter(P) <= G · iter(ilk P) şartı; aşılırsa KALDI
// Çıkış kodu: 0 geçti, 1 kaldı, 2 kullanım hatası.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "../src/linearAlgebra/amg.hpp"
#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/linearAlgebra/linsolve.hpp"
#include "../src/parallel/decomposition/partition.hpp"

using namespace oscar;

namespace {

int gFail = 0;

double now() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

std::vector<std::string> splitList(const std::string& s) {
    std::vector<std::string> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) if (!t.empty()) v.push_back(t);
    return v;
}

std::uint64_t fnv1a(const std::vector<scalar>& v) {
    std::uint64_t h = 1469598103934665603ULL;
    const unsigned char* p = reinterpret_cast<const unsigned char*>(v.data());
    for (size_t i = 0; i < v.size() * sizeof(scalar); ++i) { h ^= p[i]; h *= 1099511628211ULL; }
    return h;
}

struct Problem {
    std::map<std::string, double> dirichlet;
    Vec3 bbMin, bbMax;
    double f(const Vec3& c) const {
        const double pi = 3.14159265358979323846;
        double xh = (c.x - bbMin.x) / std::max(1e-300, bbMax.x - bbMin.x);
        double yh = (c.y - bbMin.y) / std::max(1e-300, bbMax.y - bbMin.y);
        return std::sin(pi * xh) * std::cos(pi * yh);
    }
};

double coeffOf(const Vec3& Sf, double magSf, const Vec3& d) { return magSf * magSf / std::max(1e-300, std::fabs(dot(Sf, d))); }

void assemble(const SubMesh& s, Comm* comm, const Problem& pb, std::vector<label>& lo, LduAddr& addr,
              std::unique_ptr<LduMatrix>& A, std::vector<scalar>& b) {
    const Mesh& m = s.mesh;
    const label nInt = m.nInternalFaces();
    lo.assign(m.owner.begin(), m.owner.begin() + nInt);
    addr.lo = &lo;
    addr.up = &m.neighbour;
    addr.nCells = m.nCells;
    A = std::make_unique<LduMatrix>(addr);
    A->symmetric = true;
    b.assign(size_t(m.nCells), 0.0);
    for (label f = 0; f < nInt; ++f) {
        label P = m.owner[size_t(f)], N = m.neighbour[size_t(f)];
        double a = coeffOf(m.Sf[size_t(f)], m.magSf[size_t(f)], m.C[size_t(N)] - m.C[size_t(P)]);
        A->upper[size_t(f)] = A->lower[size_t(f)] = -a;
        A->diag[size_t(P)] += a;
        A->diag[size_t(N)] += a;
    }
    for (int p = 0; p < s.nOrigPatches; ++p) {
        const Patch& pt = m.patches[size_t(p)];
        auto it = pb.dirichlet.find(pt.name);
        if (it == pb.dirichlet.end() || pt.isEmpty()) continue;
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            label P = m.owner[size_t(f)];
            double a = coeffOf(m.Sf[size_t(f)], m.magSf[size_t(f)], m.Cf[size_t(f)] - m.C[size_t(P)]);
            A->diag[size_t(P)] += a;
            b[size_t(P)] += a * it->second;
        }
    }
    for (label c = 0; c < m.nCells; ++c) b[size_t(c)] -= pb.f(m.C[size_t(c)]) * m.V[size_t(c)];
    if (comm) {
        Halo halo(s);
        std::vector<std::vector<Vec3>> nbrC;
        halo.exchange(comm[0], m.C, nbrC, 7301);
        A->interfaces = makeInterfaces(s.procPatches);
        for (size_t i = 0; i < s.procPatches.size(); ++i) {
            const ProcPatch& pp = s.procPatches[i];
            const Patch& pt = m.patches[size_t(pp.patch)];
            for (size_t k = 0; k < pp.faceCells.size(); ++k) {
                label f = pt.start + label(k), P = pp.faceCells[k];
                double a = coeffOf(m.Sf[size_t(f)], m.magSf[size_t(f)], nbrC[i][k] - m.C[size_t(P)]);
                A->diag[size_t(P)] += a;
                A->interfaces[i].coeffs[k] = -a;
            }
        }
        A->setComm(comm);
    }
}

struct Result {
    std::vector<scalar> phi;   // global sıra
    SolveStats st;
    int levels = 0, tailLevels = 0, unscaled = 0;
    long long coarsest = 0, lev1 = 0;
    double opc = 0, memTotMB = 0, memMaxMB = 0, setup = 0, solve = 0;
};

Result runOne(std::vector<SubMesh>& subs, const Mesh& g, const Problem& pb, int P, const GamgOptions& o, double relTol,
              int maxIter) {
    Result res;
    res.phi.assign(size_t(g.nCells), 0.0);
    ThreadWorld world(P, 900.0);
    world.run([&](Comm& comm) {
        SubMesh& s = subs[size_t(comm.rank())];
        s.mesh.computeGeometry();
        syncProcFaceGeometry(s, comm);
        std::vector<label> lo;
        LduAddr addr;
        std::unique_ptr<LduMatrix> A;
        std::vector<scalar> b;
        assemble(s, &comm, pb, lo, addr, A, b);
        Gamg gm;
        gm.setOptions(o);
        const SolverControls sc{"PCG", 1e-300, relTol, maxIter};
        // 1. çözüm: kurulum + çözüm; 2. çözüm (aynı matris, x = 0): yalnız değer güncelleme + çözüm
        std::vector<scalar> x(size_t(s.mesh.nCells), 0.0);
        comm.barrier();
        const double t0 = now();
        gm.solve(*A, x, b, sc);
        comm.barrier();
        const double t1 = now();
        x.assign(size_t(s.mesh.nCells), 0.0);
        SolveStats st = gm.solve(*A, x, b, sc);
        comm.barrier();
        const double t2 = now();
        // istatistikler
        std::vector<double> v{0, 0, double(gm.memoryBytes())};
        const double oc = gm.operatorComplexity();
        // yerel (n+nnz) toplamları: oc · (n0 + nnz0); n0 + nnz0 = hücre + 2·iç yüz
        const double s0 = double(s.mesh.nCells) + 2.0 * double(lo.size());
        v[0] = oc * s0;
        v[1] = s0;
        std::vector<double> mx{double(gm.memoryBytes())};
        comm.allreduceSum(v);
        comm.allreduceMax(mx);
        auto all = comm.gatherVec(x, 0);
        if (comm.rank() == 0) {
            for (int r = 0; r < comm.size(); ++r)
                for (size_t c = 0; c < all[size_t(r)].size(); ++c)
                    res.phi[size_t(subs[size_t(r)].cellMap[c])] = all[size_t(r)][c];
            res.st = st;
            res.levels = gm.nLevels();
            res.tailLevels = gm.nTailLevels();
            res.coarsest = (long long)gm.coarsestSize();
            res.lev1 = (long long)gm.levelGlobalSize(1);
            res.unscaled = gm.nUnscaledLevels();
            res.opc = v[1] > 0 ? v[0] / v[1] : 0;
            res.memTotMB = v[2] / 1048576.0;
            res.memMaxMB = mx[0] / 1048576.0;
            res.setup = t1 - t0;
            res.solve = t2 - t1;
        }
    });
    return res;
}

}  // namespace

int main(int argc, char** argv) {
    std::string polyDir, dirichletArg, partName = "rcb", boxArg;
    long weak = 0;
    int maxIter = 500, det = 0;
    double relTol = 1e-8, accLimit = 1e-6, growth = 0;
    bool ref1 = false;
    std::vector<int> ranks = {4, 16, 64};
    std::vector<std::string> aggs = {"pair", "quad"}, scalings = {"on"};
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) { std::fprintf(stderr, "%s değer bekliyor\n", a.c_str()); std::exit(2); }
            return argv[++i];
        };
        if (a == "--box") boxArg = next();
        else if (a == "--weak") weak = std::stol(next());
        else if (a == "--polymesh") polyDir = next();
        else if (a == "--dirichlet") dirichletArg = next();
        else if (a == "--ranks") { ranks.clear(); for (auto& t : splitList(next())) ranks.push_back(std::stoi(t)); }
        else if (a == "--agg") aggs = splitList(next());
        else if (a == "--scaling") scalings = splitList(next());
        else if (a == "--reltol") relTol = std::stod(next());
        else if (a == "--maxiter") maxIter = std::stoi(next());
        else if (a == "--det") det = std::stoi(next());
        else if (a == "--ref1") ref1 = true;
        else if (a == "--acc-limit") accLimit = std::stod(next());
        else if (a == "--part") partName = next();
        else if (a == "--growth") growth = std::stod(next());
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (int(!boxArg.empty()) + int(weak > 0) + int(!polyDir.empty()) != 1) {
        std::fprintf(stderr, "--box, --weak ya da --polymesh (yalnız biri)\n");
        return 2;
    }
    for (const auto& a : aggs)
        if (a != "pair" && a != "quad") { std::fprintf(stderr, "--agg: pair | quad\n"); return 2; }
    for (const auto& a : scalings)
        if (a != "on" && a != "off") { std::fprintf(stderr, "--scaling: on | off\n"); return 2; }
    try {
        std::printf("%-22s %-5s %-4s %5s %9s %5s %5s %8s %8s %6s %7s %9s %9s %8s %8s %10s %s\n", "ağ", "küme", "ölç",
                    "P", "hücre", "iter", "sev", "sev1_g", "toplanan", "kuyruk", "op.karm", "bellekMB", "maxRankMB",
                    "kurulum", "çözüm", "1rank_fark", "özet");
        std::map<std::string, int> firstIter;   // (küme, ölç) -> ilk P'nin yineleme sayısı
        std::unique_ptr<Mesh> fixedMesh;
        Problem pbFixed;
        auto setup = [&](Mesh& g, Problem& pb, bool box) {
            for (auto& kv : splitList(dirichletArg.empty() ? (box ? std::string("sol=0,sag=1")
                                                                   : std::string("inlet=1,outlet=0,outlet_ana=0,outlet_kat2=0"))
                                                            : dirichletArg)) {
                auto p = kv.find('=');
                if (p == std::string::npos) throw Error("--dirichlet ad=değer bekler");
                pb.dirichlet[kv.substr(0, p)] = std::stod(kv.substr(p + 1));
            }
            g.computeGeometry();
            MeshQuality q = g.quality();
            pb.bbMin = q.bbMin;
            pb.bbMax = q.bbMax;
        };
        auto boxMesh = [](long nx, long ny, long nz) {
            std::ostringstream js;
            js << "{\"n\":[" << nx << "," << ny << "," << nz << "],\"min\":[0,0,0],\"max\":[1,1,1],"
               << "\"faces\":{\"xmin\":\"sol\",\"xmax\":\"sag\",\"ymin\":\"duvar\",\"ymax\":\"duvar\",\"zmin\":\"duvar\","
               << "\"zmax\":\"duvar\"},\"types\":{\"duvar\":\"wall\"}}";
            return makeBoxMesh(Json::parse(js.str()));
        };
        std::string tagFixed;
        const size_t pctP = polyDir.find("%P");   // şablon: her P için ayrı ağ (zayıf ölçekleme, polihedral)
        if (!polyDir.empty() && pctP == std::string::npos) {
            fixedMesh.reset(new Mesh(readPolyMesh(polyDir)));
            setup(*fixedMesh, pbFixed, false);
            tagFixed = polyDir.substr(polyDir.find_last_of('/') == std::string::npos ? 0 : polyDir.find_last_of('/') + 1);
            if (tagFixed == "polyMesh" || tagFixed.empty()) tagFixed = "polymesh";
        } else if (!boxArg.empty()) {
            auto d = splitList(boxArg);
            if (d.size() != 3) throw Error("--box NX,NY,NZ");
            fixedMesh.reset(new Mesh(boxMesh(std::stol(d[0]), std::stol(d[1]), std::stol(d[2]))));
            setup(*fixedMesh, pbFixed, true);
            tagFixed = "kutu" + d[0] + "x" + d[1] + "x" + d[2];
        }
        std::map<std::string, std::vector<scalar>> ref1Phi;
        for (int P : ranks) {
            std::unique_ptr<Mesh> wm;
            Problem pbW;
            Mesh* g = fixedMesh.get();
            Problem* pb = &pbFixed;
            std::string tag = tagFixed;
            if (!polyDir.empty() && pctP != std::string::npos) {
                std::string d = polyDir;
                d.replace(pctP, 2, std::to_string(P));
                wm.reset(new Mesh(readPolyMesh(d)));
                setup(*wm, pbW, false);
                g = wm.get();
                pb = &pbW;
                tag = "poli(P=" + std::to_string(P) + ")";
            } else if (weak > 0) {
                const long n = std::max(2L, std::lround(std::cbrt(double(weak) * P)));
                wm.reset(new Mesh(boxMesh(n, n, n)));
                setup(*wm, pbW, true);
                g = wm.get();
                pb = &pbW;
                tag = "kutu" + std::to_string(n) + "^3";
            }
            std::vector<int> part = P == 1 ? std::vector<int>(size_t(g->nCells), 0)
                                           : partition(*g, P, partMethodFromString(partName));
            for (const std::string& ag : aggs)
                for (const std::string& sc : scalings) {
                    GamgOptions o;
                    o.quadAggregation = ag == "quad";
                    o.coarseScaling = sc == "on";
                    std::vector<SubMesh> subs = decompose(*g, part, P);
                    // 1-rank referansı (sabit ağda, kipe göre bir kez)
                    const std::string key = ag + "/" + sc;
                    double diff = -1;
                    if (ref1 && weak == 0 && pctP == std::string::npos) {
                        if (!ref1Phi.count(key)) {
                            std::vector<int> p1(size_t(g->nCells), 0);
                            std::vector<SubMesh> s1 = decompose(*g, p1, 1);
                            ref1Phi[key] = runOne(s1, *g, *pb, 1, o, relTol, maxIter).phi;
                        }
                    }
                    Result r = runOne(subs, *g, *pb, P, o, relTol, maxIter);
                    if (ref1Phi.count(key)) {
                        double mxv = 0, dm = 0;
                        const auto& rf = ref1Phi[key];
                        for (size_t c = 0; c < r.phi.size(); ++c) {
                            mxv = std::max(mxv, std::fabs(rf[c]));
                            dm = std::max(dm, std::fabs(r.phi[c] - rf[c]));
                        }
                        diff = dm / std::max(mxv, 1e-300);
                        if (diff > accLimit) ++gFail;
                    }
                    std::string notes;
                    char buf[160];
                    const std::uint64_t h = fnv1a(r.phi);
                    std::snprintf(buf, sizeof buf, "hash=%016llx son_kalıntı=%.2e", (unsigned long long)h, r.st.finalResidual);
                    notes += buf;
                    if (det > 0) {
                        int same = 0;
                        for (int k = 0; k < det; ++k) {
                            std::vector<SubMesh> s2 = decompose(*g, part, P);
                            Result r2 = runOne(s2, *g, *pb, P, o, relTol, maxIter);
                            if (r2.phi == r.phi && r2.st.iterations == r.st.iterations) ++same;
                        }
                        std::snprintf(buf, sizeof buf, " det=%d/%d", same, det);
                        notes += buf;
                        if (same != det) ++gFail;
                    }
                    if (r.unscaled > 0) {
                        std::snprintf(buf, sizeof buf, " ölçeklemesiz_sev=%d", r.unscaled);
                        notes += buf;
                    }
                    const bool conv = r.st.finalResidual < relTol * r.st.initialResidual;
                    if (!conv) { notes += " YAKINSAMADI"; ++gFail; }
                    if (!firstIter.count(key)) firstIter[key] = r.st.iterations;
                    const double ratio = firstIter[key] > 0 ? double(r.st.iterations) / firstIter[key] : 0;
                    std::snprintf(buf, sizeof buf, " iter/iter0=%.2f", ratio);
                    notes += buf;
                    if (growth > 0 && ratio > growth) { notes += " BÜYÜME_AŞILDI"; ++gFail; }
                    std::printf("%-22s %-5s %-4s %5d %9lld %5d %5d %8lld %8lld %6d %7.3f %9.1f %9.2f %8.3f %8.3f %10.2e %s\n",
                                tag.c_str(), ag.c_str(), sc.c_str(), P, (long long)g->nCells, r.st.iterations, r.levels,
                                r.lev1, r.coarsest, r.tailLevels, r.opc, r.memTotMB, r.memMaxMB, r.setup, r.solve, diff,
                                notes.c_str());
                    std::fflush(stdout);
                }
        }
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        return 1;
    }
    std::printf("SONUÇ: %s (%d hata)\n", gFail ? "KALDI" : "GEÇTİ", gFail);
    return gFail ? 1 : 0;
}
