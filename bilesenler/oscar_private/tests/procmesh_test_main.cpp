// OSCAR Private — İP-8g1 test sürücüsü: yön-duyarlı alt ağ geometrisi + kanonik hücre yüz sırası + işlemci dizinleri.
// (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ)
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/procmesh_test_main.cpp src/parallel/decomposition/partition.cpp src/parallel/decomposition/decomp.cpp
//          src/parallel/communication/comm_thread.cpp src/mesh/mesh.cpp src/io/mesh/polymesh_io.cpp src/core/json.cpp -o procmesh_test
// Kullanım: procmesh_test --out <dizin> [--catal <polyMesh>] [--poly <polyMesh>] [--parts 2,3,4,8] [--json <dosya>]
//   Her ağ ve parça sayısı için:
//   A) Seri I1: yeni Mesh::computeGeometry = İP-8g1 öncesi algoritmanın (bu dosyada başvuru kopyası) BİT AYNI sonucu
//      (Cf, Sf, magSf, C, V, w, deltaCoeff, corrVec, skewVec, wallDist, cellFaces).
//   B) Bellek içi decompose(): alt ağda C/V/Cf/magSf global ile bit aynı, Sf = faceFlip * Sf_global TAM; iç yüz w/deltaCoeff/
//      corrVec/skewVec ve özgün sınır yüzü wallDist/deltaCoeff global ile bit aynı; cellFaces (global numarayla) = global
//      cellFaces (kanonik sıra); syncProcFaceGeometry (tek süreç + ThreadWorld) doğrulaması sıfır fark.
//   C) writeProcessorMeshes -> <out>/<ağ>_P<np>/processor<K>; readProcessorMesh(K) + tek halo değişimiyle nbrCells
//      = bellek içi SubMesh (tüm diziler, noktalar bit düzeyinde); okunan ağın geometrisi bellek içiyle bit aynı;
//      açılış doğrulaması (ThreadWorld) sıfır fark; label genişliği (32) ve hata yolları.
//   D) Negatif: tek Cf bitinin bozulması ve eski (yön-duyarsız) geometri doğrulamada HATA verir.
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <numeric>
#include <sstream>

#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/parallel/decomposition/partition.hpp"
#include "../src/io/mesh/polymesh_io.hpp"

using namespace oscar;

namespace {

int gFail = 0, gPass = 0;
std::ostringstream gJson;
bool gFirstJson = true;

void check(bool ok, const std::string& what) {
    if (ok) ++gPass;
    else { ++gFail; std::printf("  [HATA] %s\n", what.c_str()); }
}
void jsonRow(const std::string& obj) {
    gJson << (gFirstJson ? "\n  " : ",\n  ") << obj;
    gFirstJson = false;
}
double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
std::vector<int> parseList(const std::string& s) {
    std::vector<int> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(std::stoi(t));
    return v;
}
inline size_t z(label i) { return static_cast<size_t>(i); }
bool same(double a, double b) { return std::memcmp(&a, &b, sizeof(double)) == 0; }
bool same(const Vec3& a, const Vec3& b) { return std::memcmp(&a, &b, sizeof(Vec3)) == 0; }
template <class T>
bool sameVec(const std::vector<T>& a, const std::vector<T>& b) {
    return a.size() == b.size() && (a.empty() || std::memcmp(a.data(), b.data(), a.size() * sizeof(T)) == 0);
}

// ------------------------------------------------------------------ İP-8g1 öncesi computeGeometry (başvuru kopyası)
struct RefGeom {
    std::vector<Vec3> Sf, Cf, C, corrVec, skewVec;
    std::vector<scalar> magSf, V, w, deltaCoeff, wallDist;
    std::vector<std::vector<label>> cellFaces;
};
RefGeom refOldGeometry(const Mesh& m) {
    RefGeom r;
    const label nF = m.nFaces(), nI = m.nInternalFaces(), nCells = m.nCells;
    const auto& points = m.points;
    const auto& owner = m.owner;
    const auto& neighbour = m.neighbour;
    r.Sf.assign(z(nF), Vec3());
    r.magSf.assign(z(nF), 0.0);
    r.Cf.assign(z(nF), Vec3());
    for (label f = 0; f < nF; ++f) {
        const label n = m.faceSize(f);
        const label* fp = m.facePoints(f);
        if (n == 3) {
            const Vec3 &a = points[z(fp[0])], &b = points[z(fp[1])], &c = points[z(fp[2])];
            r.Cf[z(f)] = (a + b + c) / 3.0;
            r.Sf[z(f)] = 0.5 * cross(b - a, c - a);
        } else {
            Vec3 pAvg;
            for (label k = 0; k < n; ++k) pAvg += points[z(fp[k])];
            pAvg /= scalar(n);
            Vec3 sumN, sumAc;
            scalar sumA = 0;
            for (label k = 0; k < n; ++k) {
                const Vec3& p0 = points[z(fp[k])];
                const Vec3& p1 = points[z(fp[(k + 1) % n])];
                sumN += cross(p1 - p0, pAvg - p0);
            }
            scalar nm = mag(sumN);
            Vec3 nh = nm > VSMALL ? sumN / nm : Vec3();
            for (label k = 0; k < n; ++k) {
                const Vec3& p0 = points[z(fp[k])];
                const Vec3& p1 = points[z(fp[(k + 1) % n])];
                Vec3 c = p0 + p1 + pAvg;
                scalar a = dot(cross(p1 - p0, pAvg - p0), nh);
                sumA += a;
                sumAc += a * c;
            }
            r.Cf[z(f)] = std::fabs(sumA) > VSMALL ? sumAc / (3.0 * sumA) : pAvg;
            r.Sf[z(f)] = 0.5 * sumN;
        }
        r.magSf[z(f)] = mag(r.Sf[z(f)]);
    }
    std::vector<Vec3> cEst(z(nCells));
    std::vector<label> nCellFaces(z(nCells), 0);
    for (label f = 0; f < nF; ++f) { cEst[z(owner[z(f)])] += r.Cf[z(f)]; ++nCellFaces[z(owner[z(f)])]; }
    for (label f = 0; f < nI; ++f) { cEst[z(neighbour[z(f)])] += r.Cf[z(f)]; ++nCellFaces[z(neighbour[z(f)])]; }
    for (label c = 0; c < nCells; ++c) cEst[z(c)] /= scalar(std::max<label>(1, nCellFaces[z(c)]));
    r.C.assign(z(nCells), Vec3());
    r.V.assign(z(nCells), 0.0);
    auto addPyr = [&](label c, label f, scalar sign) {
        scalar pv = sign * dot(r.Sf[z(f)], r.Cf[z(f)] - cEst[z(c)]);
        Vec3 pc = 0.75 * r.Cf[z(f)] + 0.25 * cEst[z(c)];
        r.C[z(c)] += pv * pc;
        r.V[z(c)] += pv;
    };
    for (label f = 0; f < nF; ++f) addPyr(owner[z(f)], f, 1.0);
    for (label f = 0; f < nI; ++f) addPyr(neighbour[z(f)], f, -1.0);
    for (label c = 0; c < nCells; ++c) {
        if (std::fabs(r.V[z(c)]) > VSMALL) r.C[z(c)] /= r.V[z(c)];
        else r.C[z(c)] = cEst[z(c)];
        r.V[z(c)] /= 3.0;
    }
    r.w.assign(z(nI), 0.5);
    r.deltaCoeff.assign(z(nF), 0.0);
    r.corrVec.assign(z(nI), Vec3());
    r.skewVec.assign(z(nI), Vec3());
    r.wallDist.assign(z(nF), 0.0);
    for (label f = 0; f < nI; ++f) {
        const size_t F = z(f);
        const Vec3 n = r.Sf[F] / std::max(r.magSf[F], VSMALL);
        scalar dO = dot(n, r.Cf[F] - r.C[z(owner[F])]);
        scalar dN = dot(n, r.C[z(neighbour[F])] - r.Cf[F]);
        scalar den = dO + dN;
        r.w[F] = std::fabs(den) > VSMALL ? dN / den : 0.5;
        r.w[F] = std::min(std::max(r.w[F], 0.05), 0.95);
        Vec3 d = r.C[z(neighbour[F])] - r.C[z(owner[F])];
        scalar nd = std::max(dot(n, d), 0.05 * mag(d));
        r.deltaCoeff[F] = 1.0 / std::max(nd, VSMALL);
        r.corrVec[F] = n - d * r.deltaCoeff[F];
        const Vec3 k = r.Cf[F] - (r.C[z(owner[F])] + (1.0 - r.w[F]) * d);
        if (mag(k) > 1e-8 * mag(d)) r.skewVec[F] = k;
    }
    for (label f = nI; f < nF; ++f) {
        const size_t F = z(f);
        const Vec3 n = r.Sf[F] / std::max(r.magSf[F], VSMALL);
        Vec3 d = r.Cf[F] - r.C[z(owner[F])];
        scalar nd = std::max(dot(n, d), 0.05 * mag(d));
        r.wallDist[F] = std::max(nd, VSMALL);
        r.deltaCoeff[F] = 1.0 / r.wallDist[F];
    }
    r.cellFaces.assign(z(nCells), {});
    for (label f = 0; f < nF; ++f) r.cellFaces[z(owner[z(f)])].push_back(f);
    for (label f = 0; f < nI; ++f) r.cellFaces[z(neighbour[z(f)])].push_back(f);
    return r;
}

bool serialI1(const std::string& name, const Mesh& g) {
    const RefGeom r = refOldGeometry(g);
    const bool ok = sameVec(r.Cf, g.Cf) && sameVec(r.Sf, g.Sf) && sameVec(r.magSf, g.magSf) && sameVec(r.C, g.C) &&
                    sameVec(r.V, g.V) && sameVec(r.w, g.w) && sameVec(r.deltaCoeff, g.deltaCoeff) &&
                    sameVec(r.corrVec, g.corrVec) && sameVec(r.skewVec, g.skewVec) && sameVec(r.wallDist, g.wallDist) &&
                    r.cellFaces == g.cellFaces;
    check(ok, name + " seri geometri = İP-8g1 öncesi algoritma (bit aynı, I1)");
    return ok;
}

// ------------------------------------------------------------------ alt ağ <-> global bit karşılaştırması
struct BitStats {
    label cellC = 0, cellV = 0, faceCf = 0, faceSf = 0, faceMagSf = 0, intFace = 0, bndFace = 0, cellFaces = 0;
    label nFlip = 0, nCells = 0, nFaces = 0;
    label total() const { return cellC + cellV + faceCf + faceSf + faceMagSf + intFace + bndFace + cellFaces; }
};
label origBoundaryEnd(const SubMesh& s) {
    const Mesh& m = s.mesh;
    return s.nOrigPatches < int(m.patches.size()) ? m.patches[z(s.nOrigPatches)].start : m.nFaces();
}
void compareSubToGlobal(const Mesh& g, const SubMesh& s, BitStats& b) {
    const Mesh& m = s.mesh;
    for (label c = 0; c < m.nCells; ++c) {
        const size_t gc = z(s.cellMap[z(c)]);
        b.cellC += !same(m.C[z(c)], g.C[gc]);
        b.cellV += !same(m.V[z(c)], g.V[gc]);
        // kanonik sıra: alt ağ hücresinin yüzleri global numarayla = global hücrenin yüzleri (aynı sıra)
        const auto& lf = m.cellFaces[z(c)];
        const auto& gfv = g.cellFaces[gc];
        bool eq = lf.size() == gfv.size();
        for (size_t k = 0; eq && k < lf.size(); ++k) eq = s.faceMap[z(lf[k])] == gfv[k];
        b.cellFaces += !eq;
    }
    b.nCells += m.nCells;
    const label nI = m.nInternalFaces();
    for (label f = 0; f < m.nFaces(); ++f) {
        const size_t gf = z(s.faceMap[z(f)]);
        const bool flip = s.faceFlip[z(f)] < 0;
        b.nFlip += flip;
        b.faceCf += !same(m.Cf[z(f)], g.Cf[gf]);
        b.faceSf += !same(m.Sf[z(f)], flip ? -g.Sf[gf] : g.Sf[gf]);
        b.faceMagSf += !same(m.magSf[z(f)], g.magSf[gf]);
        if (f < nI) {
            b.intFace += !(same(m.w[z(f)], g.w[gf]) && same(m.deltaCoeff[z(f)], g.deltaCoeff[gf]) &&
                           same(m.corrVec[z(f)], g.corrVec[gf]) && same(m.skewVec[z(f)], g.skewVec[gf]));
        } else if (f < origBoundaryEnd(s)) {
            // özgün sınır yüzü (işlemci yamalarından önce)
            b.bndFace += !(same(m.wallDist[z(f)], g.wallDist[gf]) && same(m.deltaCoeff[z(f)], g.deltaCoeff[gf]));
        }
    }
    b.nFaces += m.nFaces();
}

// ------------------------------------------------------------------ SubMesh eşdeğerliği (tüm diziler)
std::string diffSub(const SubMesh& a, const SubMesh& b) {
    const Mesh &x = a.mesh, &y = b.mesh;
    if (a.rank != b.rank || a.nRanks != b.nRanks) return "rank/nRanks";
    if (!sameVec(x.points, y.points)) return "points";
    if (x.faceOffsets != y.faceOffsets) return "faceOffsets";
    if (x.faceConn != y.faceConn) return "faceConn";
    if (x.owner != y.owner) return "owner";
    if (x.neighbour != y.neighbour) return "neighbour";
    if (x.nCells != y.nCells) return "nCells";
    if (x.patches.size() != y.patches.size()) return "yama sayısı";
    for (size_t p = 0; p < x.patches.size(); ++p)
        if (x.patches[p].name != y.patches[p].name || x.patches[p].type != y.patches[p].type ||
            x.patches[p].start != y.patches[p].start || x.patches[p].size != y.patches[p].size)
            return "yama " + x.patches[p].name;
    if (x.faceGlobalId != y.faceGlobalId || x.faceGlobalFlip != y.faceGlobalFlip) return "faceGlobalId/Flip";
    if (a.cellMap != b.cellMap) return "cellMap";
    if (a.faceMap != b.faceMap) return "faceMap";
    if (a.faceFlip != b.faceFlip) return "faceFlip";
    if (a.pointMap != b.pointMap) return "pointMap";
    if (a.nOrigPatches != b.nOrigPatches) return "nOrigPatches";
    if (a.procPatches.size() != b.procPatches.size()) return "işlemci yama sayısı";
    for (size_t i = 0; i < a.procPatches.size(); ++i) {
        const ProcPatch &p = a.procPatches[i], &q = b.procPatches[i];
        if (p.patch != q.patch || p.nbrRank != q.nbrRank) return "procPatch patch/nbrRank";
        if (p.faceCells != q.faceCells) return "procPatch faceCells";
        if (p.nbrCells != q.nbrCells) return "procPatch nbrCells";
        if (p.globalFaces != q.globalFaces) return "procPatch globalFaces";
    }
    return "";
}
bool sameGeometry(const Mesh& x, const Mesh& y) {
    return sameVec(x.C, y.C) && sameVec(x.V, y.V) && sameVec(x.Cf, y.Cf) && sameVec(x.Sf, y.Sf) && sameVec(x.magSf, y.magSf) &&
           sameVec(x.w, y.w) && sameVec(x.deltaCoeff, y.deltaCoeff) && sameVec(x.wallDist, y.wallDist) &&
           sameVec(x.corrVec, y.corrVec) && sameVec(x.skewVec, y.skewVec) && x.cellFaces == y.cellFaces;
}

// okunan alt ağlarda nbrCells: tek halo değişimi (yerel hücre indisleri) — ParContext'teki adımın test eşleniği
void fillNbrCells(std::vector<SubMesh>& subs) {
    const int np = int(subs.size());
    ThreadWorld world(np, 60.0);
    world.run([&](Comm& c) {
        SubMesh& s = subs[z(c.rank())];
        Halo halo(s);
        std::vector<label> idx(z(s.mesh.nCells));
        std::iota(idx.begin(), idx.end(), label(0));
        std::vector<std::vector<label>> nb;
        halo.exchange(c, idx, nb, 7301);
        for (size_t i = 0; i < s.procPatches.size(); ++i) s.procPatches[i].nbrCells = nb[i];
    });
}

bool fileHas(const std::string& file, const std::string& what) {
    std::ifstream f(file, std::ios::binary);
    std::string h(65536, '\0');
    f.read(&h[0], std::streamsize(h.size()));
    h.resize(size_t(f.gcount()));
    return h.find(what) != std::string::npos;
}

// ------------------------------------------------------------------ ana sınama
void suite(const std::string& name, Mesh& g, const std::vector<int>& parts, const std::string& outDir, bool expectLegacyDiff) {
    double t0 = now();
    g.computeGeometry();
    g.check();
    std::printf("\n== %s: %lld hücre, %lld iç yüz, %lld yüz, %zu yama (geometri %.2f s)\n", name.c_str(), (long long)g.nCells,
                (long long)g.nInternalFaces(), (long long)g.nFaces(), g.patches.size(), now() - t0);
    {
        // OpenFOAM karşılaştırması için global ağın kendisi (ikili): <out>/<ağ>_global/constant/polyMesh
        const std::string ref = outDir + "/" + name + "_global/constant/polyMesh";
        std::filesystem::create_directories(ref);
        PolyMeshWriteOptions wo;
        wo.labelBits = 0;
        writePolyMesh(g, ref, wo);
    }
    const bool i1 = serialI1(name, g);
    std::printf("  A) seri I1 (yeni computeGeometry = eski algoritma, 11 dizi bit aynı): %s\n", i1 ? "EVET" : "HAYIR");
    std::printf("  %5s %8s %8s | %7s %7s %7s %7s %7s %7s %7s | %8s %8s | %9s %8s %7s %7s\n", "parça", "işlY", "tersY", "C", "V",
                "Cf", "Sf=±", "|Sf|", "iç w..", "hücYüz", "doğr(1s)", "doğr(th)", "yaz+oku_s", "okunan≡", "geom≡", "açılış");
    for (int np : parts) {
        if (label(np) > g.nCells) continue;
        PartOptions opt;
        const std::vector<int> part = partition(g, np, PartMethod::RCB, opt);
        std::vector<SubMesh> subs = decompose(g, part, np);
        BitStats bs;
        label nProc = 0;
        for (auto& s : subs) {
            s.mesh.computeGeometry();
            compareSubToGlobal(g, s, bs);
            nProc += s.nProcFaces();
        }
        const std::string tag = name + " np=" + std::to_string(np);
        check(bs.cellC == 0 && bs.cellV == 0, tag + " C/V global ile bit aynı");
        check(bs.faceCf == 0 && bs.faceMagSf == 0, tag + " Cf/|Sf| global ile bit aynı");
        check(bs.faceSf == 0, tag + " Sf = faceFlip * Sf_global (tam)");
        check(bs.intFace == 0 && bs.bndFace == 0, tag + " iç yüz w/deltaCoeff/corrVec/skewVec + sınır wallDist bit aynı");
        check(bs.cellFaces == 0, tag + " kanonik hücre yüz sırası = global cellFaces");
        check(bs.nFlip * 2 == nProc, tag + " ters yüz sayısı = işlemci yüzlerinin yarısı");
        DecompCheck dc = checkDecomposition(g, subs);
        for (auto& e : dc.errors) std::printf("  [ayrıştırma] %s\n", e.c_str());
        check(dc.ok && dc.maxProcCfErr == 0.0 && dc.maxProcSfErr == 0.0 && dc.maxCellVolRelErr == 0.0,
              tag + " checkDecomposition (ham arayüz Cf/Sf hatası 0, hücre hacmi hatası 0)");
        // doğrulama: tek süreç ve ThreadWorld
        label v1 = -1, v2 = 0;
        std::string err;
        try { v1 = syncProcFaceGeometry(subs); } catch (const std::exception& e) { err = e.what(); }
        check(v1 == nProc && err.empty(), tag + " syncProcFaceGeometry (tek süreç) doğrulaması 0 fark " + err);
        {
            ThreadWorld w(np, 60.0);
            std::atomic<long long> cnt{0};
            std::atomic<int> thrown{0};
            w.run([&](Comm& c) {
                try { cnt += syncProcFaceGeometry(subs[z(c.rank())], c); } catch (const Error&) { ++thrown; }
            });
            v2 = label(cnt.load());
            check(v2 == nProc && thrown.load() == 0, tag + " syncProcFaceGeometry (ThreadWorld) doğrulaması 0 fark");
        }
        // C) işlemci dizinleri
        const std::string caseDir = outDir + "/" + name + "_P" + std::to_string(np);
        double t1 = now();
        writeProcessorMeshes(subs, caseDir);
        std::vector<SubMesh> rd(z(np));
        for (int r = 0; r < np; ++r) rd[z(r)] = readProcessorMesh(caseDir, r, r == 0 ? -1 : np);
        fillNbrCells(rd);
        const double tIO = now() - t1;
        int nEq = 0, nGeo = 0;
        for (int r = 0; r < np; ++r) {
            const std::string d = diffSub(subs[z(r)], rd[z(r)]);
            if (!d.empty()) std::printf("  [fark] %s rank %d: %s\n", tag.c_str(), r, d.c_str());
            nEq += d.empty();
            rd[z(r)].mesh.computeGeometry();
            nGeo += sameGeometry(subs[z(r)].mesh, rd[z(r)].mesh);
        }
        check(nEq == np, tag + " okunan SubMesh = bellek içi decompose() (tüm diziler)");
        check(nGeo == np, tag + " okunan alt ağ geometrisi bellek içiyle bit aynı");
        int openOk = 0;
        {
            ThreadWorld w(np, 60.0);
            std::atomic<int> ok{0};
            w.run([&](Comm& c) {
                try { syncProcFaceGeometry(rd[z(c.rank())], c, 7302); ++ok; } catch (const Error&) {}
            });
            openOk = ok.load();
        }
        check(openOk == np, tag + " açılış doğrulaması (dosyadan okunan, ThreadWorld) 0 fark");
        const std::string pm0 = processorDir(caseDir, 0) + "/constant/polyMesh/";
        check(fileHas(pm0 + "owner", "label=32") && fileHas(pm0 + "faceProcAddressing", "label=32") &&
                  fileHas(pm0 + "points", "scalar=64") && fileHas(pm0 + "faces", "faceCompactList") &&
                  fileHas(pm0 + "boundary", "neighbProcNo"),
              tag + " dosya biçimi (ikili label=32, scalar=64, faceCompactList, boundary myProcNo/neighbProcNo)");
        std::printf("  %5d %8lld %8lld | %7lld %7lld %7lld %7lld %7lld %7lld %7lld | %8lld %8lld | %9.3f %5d/%-2d %4d/%-2d %4d/%-2d\n",
                    np, (long long)nProc, (long long)bs.nFlip, (long long)bs.cellC, (long long)bs.cellV, (long long)bs.faceCf,
                    (long long)bs.faceSf, (long long)bs.faceMagSf, (long long)(bs.intFace + bs.bndFace), (long long)bs.cellFaces,
                    (long long)v1, (long long)v2, tIO, nEq, np, nGeo, np, openOk, np);
        std::ostringstream js;
        js << "{\"mesh\":\"" << name << "\",\"parts\":" << np << ",\"cells\":" << g.nCells << ",\"procFaces\":" << nProc
           << ",\"flipped\":" << bs.nFlip << ",\"diffC\":" << bs.cellC << ",\"diffV\":" << bs.cellV << ",\"diffCf\":" << bs.faceCf
           << ",\"diffSf\":" << bs.faceSf << ",\"diffMagSf\":" << bs.faceMagSf << ",\"diffFaceCoeffs\":" << bs.intFace + bs.bndFace
           << ",\"diffCellFaces\":" << bs.cellFaces << ",\"verified1\":" << v1 << ",\"verifiedThread\":" << v2
           << ",\"readEqual\":" << nEq << ",\"readGeomEqual\":" << nGeo << ",\"openVerify\":" << openOk
           << ",\"io_s\":" << tIO << ",\"serialI1\":" << (i1 ? "true" : "false") << "}";
        jsonRow(js.str());

        // D) negatif yollar (ilk parça sayısında)
        if (np == parts.front()) {
            // 1) tek bit bozulması -> HATA
            SubMesh& s0 = subs[0];
            const ProcPatch& pp = s0.procPatches.front();
            const size_t f = z(s0.mesh.patches[z(pp.patch)].start);
            const Vec3 keep = s0.mesh.Cf[f];
            s0.mesh.Cf[f].x = std::nextafter(keep.x, 1e300);
            bool thrown = false;
            try { syncProcFaceGeometry(subs); } catch (const Error& e) {
                thrown = std::string(e.what()).find("doğrulaması BAŞARISIZ") != std::string::npos;
            }
            s0.mesh.Cf[f] = keep;
            check(thrown, tag + " tek Cf bitindeki fark doğrulamada HATA");
            // 2) eski (yön-duyarsız) geometri: global yüz bilgisi silinip yeniden hesaplanır
            std::vector<SubMesh> legacy = subs;
            for (auto& s : legacy) {
                s.mesh.faceGlobalId.clear();
                s.mesh.faceGlobalFlip.clear();
                s.mesh.computeGeometry();
            }
            BitStats lb;
            for (auto& s : legacy) compareSubToGlobal(g, s, lb);
            bool legacyThrown = false;
            try { syncProcFaceGeometry(legacy); } catch (const Error&) { legacyThrown = true; }
            std::printf("     eski (yön-duyarsız) yol: Cf farkı %lld yüz, C farkı %lld hücre, V farkı %lld hücre; doğrulama %s\n",
                        (long long)lb.faceCf, (long long)lb.cellC, (long long)lb.cellV, legacyThrown ? "HATA verdi" : "geçti");
            if (expectLegacyDiff) check(legacyThrown && lb.faceCf > 0, tag + " eski yön-duyarsız geometri doğrulamada yakalanır");
            jsonRow("{\"mesh\":\"" + name + "\",\"legacy\":true,\"parts\":" + std::to_string(np) + ",\"diffCf\":" +
                    std::to_string(lb.faceCf) + ",\"diffC\":" + std::to_string(lb.cellC) + ",\"diffV\":" + std::to_string(lb.cellV) +
                    ",\"verifyThrows\":" + (legacyThrown ? "true" : "false") + "}");
            // 3) okuma hata yolları
            bool e1 = false;
            try { readProcessorMesh(caseDir, np, np); } catch (const Error&) { e1 = true; }
            bool e2 = false;
            try { readProcessorMesh(caseDir + "_yok", 0); } catch (const Error&) { e2 = true; }
            check(e1 && e2, tag + " readProcessorMesh geçersiz rank / olmayan dizin -> Error");
        }
    }
}

}  // namespace

int main(int argc, char** argv) {
    std::string catal, poly, outDir, jsonOut;
    std::vector<int> parts = {2, 3, 4, 8};
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--catal" && i + 1 < argc) catal = argv[++i];
        else if (a == "--poly" && i + 1 < argc) poly = argv[++i];
        else if (a == "--out" && i + 1 < argc) outDir = argv[++i];
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--json" && i + 1 < argc) jsonOut = argv[++i];
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (outDir.empty()) { std::fprintf(stderr, "--out <dizin> gerekli\n"); return 2; }
    try {
        {
            Mesh box = makeBoxMesh(Json::parse(
                R"({"n":[40,30,20],"min":[0,0,0],"max":[2,1.5,1],"grading":[3,1,0.5],)"
                R"("faces":{"xmin":"inlet","xmax":"outlet"},"types":{"ymin":"wall","ymax":"wall"}})"));
            suite("kutu", box, parts, outDir, false);
        }
        {
            Mesh zz = makeBoxMesh(Json::parse(
                R"({"n":[200,40,1],"min":[0,0,0],"max":[1.0,0.1,0.01],"zigzag":25,)"
                R"("faces":{"xmin":"inlet","xmax":"outlet","ymin":"walls","ymax":"walls","zmin":"frontBack","zmax":"frontBack"},)"
                R"("types":{"walls":"wall","frontBack":"empty"}})"));
            suite("zigzag", zz, parts, outDir, false);
        }
        if (!catal.empty()) {
            Mesh m = readPolyMesh(catal);
            suite("catal", m, parts, outDir, true);
        }
        if (!poly.empty()) {
            Mesh m = readPolyMesh(poly);
            suite("poli", m, parts, outDir, false);
        }
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        ++gFail;
    }
    std::printf("\nSONUÇ: %d geçti, %d başarısız\n", gPass, gFail);
    if (!jsonOut.empty()) {
        std::ofstream f(jsonOut);
        f << "{\"pass\":" << gPass << ",\"fail\":" << gFail << ",\"rows\":[" << gJson.str() << "\n]}\n";
    }
    return gFail == 0 ? 0 : 1;
}
