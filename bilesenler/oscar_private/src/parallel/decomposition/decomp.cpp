// OSCAR Private — İP-8p: alan ayrıştırma. Ayrıntı: decomp.hpp
#include "parallel/decomposition/decomp.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <tuple>

namespace oscar {

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }

// her hücrenin kendi rank'ındaki yerel indisi (global numara sırasıyla)
std::vector<label> localIndexInOwnRank(const std::vector<int>& cellRank, int nRanks) {
    std::vector<label> cnt(z(nRanks), 0), loc(cellRank.size());
    for (size_t c = 0; c < cellRank.size(); ++c) loc[c] = cnt[z(cellRank[c])]++;
    return loc;
}

struct ProcFace {
    label gFace;
    signed char flip;
    label cell;      // yerel sahip
    label nbrCell;   // komşu rank'taki yerel hücre
};

SubMesh buildRank(const Mesh& g, const std::vector<int>& cellRank, int nRanks, int r, const std::vector<label>& loc) {
    SubMesh s;
    s.rank = r;
    s.nRanks = nRanks;
    for (label c = 0; c < g.nCells; ++c)
        if (cellRank[z(c)] == r) s.cellMap.push_back(c);
    if (s.cellMap.empty()) throw Error("ayrıştırma: rank " + std::to_string(r) + " hücresiz");
    const label nI = g.nInternalFaces();

    struct IntFace { label o, n, f; };
    std::vector<IntFace> internal;
    std::map<int, std::vector<ProcFace>> proc;
    for (label f = 0; f < nI; ++f) {
        const label o = g.owner[z(f)], n = g.neighbour[z(f)];
        const int ro = cellRank[z(o)], rn = cellRank[z(n)];
        if (ro == r && rn == r) internal.push_back({loc[z(o)], loc[z(n)], f});
        else if (ro == r) proc[rn].push_back({f, 1, loc[z(o)], loc[z(n)]});
        else if (rn == r) proc[ro].push_back({f, -1, loc[z(n)], loc[z(o)]});
    }
    std::sort(internal.begin(), internal.end(),
              [](const IntFace& a, const IntFace& b) { return std::tie(a.o, a.n) < std::tie(b.o, b.n); });

    Mesh& m = s.mesh;
    m.nCells = label(s.cellMap.size());
    m.faceOffsets.push_back(0);
    std::vector<label> gPts;   // geçici: global nokta indisleri (sonra yerelleştirilir)
    auto addFace = [&](label gf, signed char flip, label own) {
        const label* fp = g.facePoints(gf);
        const label n = g.faceSize(gf);
        if (flip > 0) {
            for (label k = 0; k < n; ++k) gPts.push_back(fp[k]);
        } else {   // ters yön: ilk nokta korunur, kalanlar ters
            gPts.push_back(fp[0]);
            for (label k = n - 1; k >= 1; --k) gPts.push_back(fp[k]);
        }
        m.faceOffsets.push_back(label(gPts.size()));
        m.owner.push_back(own);
        s.faceMap.push_back(gf);
        s.faceFlip.push_back(flip);
    };
    for (const IntFace& f : internal) {
        addFace(f.f, 1, f.o);
        m.neighbour.push_back(f.n);
    }
    // özgün yamalar (tamamı, aynı sırada)
    for (const Patch& gp : g.patches) {
        Patch p;
        p.name = gp.name;
        p.type = gp.type;
        p.start = label(m.owner.size());
        for (label f = gp.start; f < gp.start + gp.size; ++f)
            if (cellRank[z(g.owner[z(f)])] == r) addFace(f, 1, loc[z(g.owner[z(f)])]);
        p.size = label(m.owner.size()) - p.start;
        m.patches.push_back(p);
    }
    s.nOrigPatches = int(m.patches.size());
    // işlemci yamaları (komşu rank artan; yüzler global yüz artan — map ve f döngüsü bunu sağlar)
    for (auto& kv : proc) {
        Patch p;
        p.name = procPatchName(r, kv.first);
        p.type = "processor";
        p.start = label(m.owner.size());
        ProcPatch pp;
        pp.patch = int(m.patches.size());
        pp.nbrRank = kv.first;
        for (const ProcFace& pf : kv.second) {
            addFace(pf.gFace, pf.flip, pf.cell);
            pp.faceCells.push_back(pf.cell);
            pp.nbrCells.push_back(pf.nbrCell);
            pp.globalFaces.push_back(pf.gFace);
        }
        p.size = label(m.owner.size()) - p.start;
        m.patches.push_back(p);
        s.procPatches.push_back(std::move(pp));
    }
    // noktalar
    s.pointMap = gPts;
    std::sort(s.pointMap.begin(), s.pointMap.end());
    s.pointMap.erase(std::unique(s.pointMap.begin(), s.pointMap.end()), s.pointMap.end());
    m.points.resize(s.pointMap.size());
    for (size_t i = 0; i < s.pointMap.size(); ++i) m.points[i] = g.points[z(s.pointMap[i])];
    m.faceConn.resize(gPts.size());
    for (size_t i = 0; i < gPts.size(); ++i)
        m.faceConn[i] = label(std::lower_bound(s.pointMap.begin(), s.pointMap.end(), gPts[i]) - s.pointMap.begin());
    // İP-8g1: yön-duyarlı geometri ve kanonik hücre yüz sırası için global yüz bilgisi
    m.faceGlobalId = s.faceMap;
    m.faceGlobalFlip = s.faceFlip;
    return s;
}

void validateInput(const Mesh& g, const std::vector<int>& cellRank, int nRanks) {
    if (nRanks < 1) throw Error("ayrıştırma: rank sayısı >= 1 olmalı");
    if (label(cellRank.size()) != g.nCells) throw Error("ayrıştırma: hücre->rank dizisi boyutu hücre sayısından farklı");
    for (int r : cellRank)
        if (r < 0 || r >= nRanks) throw Error("ayrıştırma: geçersiz rank numarası " + std::to_string(r));
}

}  // namespace

label SubMesh::nProcFaces() const {
    label n = 0;
    for (auto& p : procPatches) n += label(p.faceCells.size());
    return n;
}

std::string procPatchName(int myRank, int nbrRank) {
    return "procBoundary" + std::to_string(myRank) + "to" + std::to_string(nbrRank);
}

std::vector<SubMesh> decompose(const Mesh& global, const std::vector<int>& cellRank, int nRanks) {
    validateInput(global, cellRank, nRanks);
    const std::vector<label> loc = localIndexInOwnRank(cellRank, nRanks);
    std::vector<SubMesh> out;
    out.reserve(z(nRanks));
    for (int r = 0; r < nRanks; ++r) out.push_back(buildRank(global, cellRank, nRanks, r, loc));
    return out;
}

SubMesh decomposeRank(const Mesh& global, const std::vector<int>& cellRank, int nRanks, int rank) {
    validateInput(global, cellRank, nRanks);
    if (rank < 0 || rank >= nRanks) throw Error("ayrıştırma: geçersiz rank");
    return buildRank(global, cellRank, nRanks, rank, localIndexInOwnRank(cellRank, nRanks));
}

DecompCheck checkDecomposition(const Mesh& g, const std::vector<SubMesh>& subs, double tol) {
    DecompCheck r;
    auto fail = [&](const std::string& m) {
        r.ok = false;
        if (r.errors.size() < 50) r.errors.push_back(m);
    };
    const int P = int(subs.size());
    const label nI = g.nInternalFaces();
    if (label(g.V.size()) != g.nCells) throw Error("checkDecomposition: global geometri hesaplanmamış");
    std::vector<int> cellSeen(z(g.nCells), 0), faceSeen(z(g.nFaces()), 0);
    double vSum = 0;
    std::vector<double> pa(g.patches.size(), 0.0);
    for (int k = 0; k < P; ++k) {
        const SubMesh& s = subs[z(k)];
        const Mesh& m = s.mesh;
        const std::string tag = "rank " + std::to_string(k) + ": ";
        if (s.rank != k) fail(tag + "rank numarası sırası");
        try {
            m.check();
        } catch (const std::exception& e) {
            fail(tag + "Mesh::check: " + e.what());
        }
        if (label(m.V.size()) != m.nCells) throw Error("checkDecomposition: alt ağ geometrisi hesaplanmamış");
        if (s.nOrigPatches != int(g.patches.size())) fail(tag + "özgün yama sayısı farklı");
        for (int p = 0; p < s.nOrigPatches && p < int(g.patches.size()); ++p)
            if (m.patches[z(p)].name != g.patches[z(p)].name || m.patches[z(p)].type != g.patches[z(p)].type)
                fail(tag + "yama sırası/adı/tipi farklı: " + m.patches[z(p)].name);
        for (label c = 0; c < m.nCells; ++c) {
            label gc = s.cellMap[z(c)];
            ++cellSeen[z(gc)];
            vSum += m.V[z(c)];
            r.maxCellVolRelErr = std::max(r.maxCellVolRelErr, std::fabs(m.V[z(c)] - g.V[z(gc)]) / std::fabs(g.V[z(gc)]));
            if (c > 0 && s.cellMap[z(c)] <= s.cellMap[z(c - 1)]) fail(tag + "cellMap artan değil");
        }
        for (label f = 0; f < m.nFaces(); ++f) {
            const label gf = s.faceMap[z(f)];
            ++faceSeen[z(gf)];
            // sahip/komşu eşlemesi
            const signed char fl = s.faceFlip[z(f)];
            const label gOwnSide = fl > 0 ? g.owner[z(gf)] : g.neighbour[z(gf)];
            if (s.cellMap[z(m.owner[z(f)])] != gOwnSide) fail(tag + "yüz sahibi eşlemesi hatalı");
            if (f < m.nInternalFaces()) {
                if (fl != 1 || gf >= nI || s.cellMap[z(m.neighbour[z(f)])] != g.neighbour[z(gf)])
                    fail(tag + "iç yüz komşu eşlemesi hatalı");
            }
            // geometri: yön işaretiyle global yüzle aynı
            const double sm = std::max(g.magSf[z(gf)], VSMALL);
            double eS = mag(m.Sf[z(f)] - double(fl) * g.Sf[z(gf)]) / sm;
            double eC = mag(m.Cf[z(f)] - g.Cf[z(gf)]) / std::sqrt(sm);
            if (eS > 1e-10 || eC > 1e-10) fail(tag + "yüz geometrisi global yüzle uyuşmuyor");
        }
        for (int p = 0; p < s.nOrigPatches && p < int(g.patches.size()); ++p) {
            const Patch& lp = m.patches[z(p)];
            for (label f = lp.start; f < lp.start + lp.size; ++f) pa[z(p)] += m.magSf[z(f)];
        }
        // işlemci yamaları
        int prevNbr = -1;
        for (const ProcPatch& pp : s.procPatches) {
            const Patch& lp = m.patches[z(pp.patch)];
            if (lp.type != "processor" || lp.name != procPatchName(k, pp.nbrRank)) fail(tag + "işlemci yama adı/tipi");
            if (pp.nbrRank <= prevNbr || pp.nbrRank == k || pp.nbrRank >= P) fail(tag + "komşu rank sırası");
            prevNbr = pp.nbrRank;
            if (label(pp.faceCells.size()) != lp.size) fail(tag + "işlemci yama boyutu");
            r.nProcFacesTotal += lp.size;
            const SubMesh& o = subs[z(pp.nbrRank)];
            const ProcPatch* op = nullptr;
            for (const ProcPatch& q : o.procPatches)
                if (q.nbrRank == k) op = &q;
            if (!op) { fail(tag + "karşı tarafta yama yok"); continue; }
            if (op->globalFaces != pp.globalFaces) { fail(tag + "arayüz yüz sırası iki tarafta farklı"); continue; }
            const Patch& olp = o.mesh.patches[z(op->patch)];
            for (size_t i = 0; i < pp.faceCells.size(); ++i) {
                if (i > 0 && pp.globalFaces[i] <= pp.globalFaces[i - 1]) fail(tag + "arayüz yüzleri artan değil");
                if (op->faceCells[i] != pp.nbrCells[i] || op->nbrCells[i] != pp.faceCells[i])
                    fail(tag + "karşı hücre eşlemesi hatalı");
                const label fa = lp.start + label(i), fb = olp.start + label(i);
                if (m.owner[z(fa)] != pp.faceCells[i]) fail(tag + "faceCells sahip değil");
                const double sm = std::max(m.magSf[z(fa)], VSMALL);
                r.maxProcSfErr = std::max(r.maxProcSfErr, mag(m.Sf[z(fa)] + o.mesh.Sf[z(fb)]) / sm);
                r.maxProcCfErr = std::max(r.maxProcCfErr, mag(m.Cf[z(fa)] - o.mesh.Cf[z(fb)]) / std::sqrt(sm));
                // komşunun hücresi doğru global hücre mi
                const label gf = pp.globalFaces[i];
                const label gOther = o.cellMap[z(pp.nbrCells[i])];
                const label gMine = s.cellMap[z(pp.faceCells[i])];
                if (!((g.owner[z(gf)] == gMine && g.neighbour[z(gf)] == gOther) ||
                      (g.neighbour[z(gf)] == gMine && g.owner[z(gf)] == gOther)))
                    fail(tag + "arayüz yüzü global sahip/komşu ile uyuşmuyor");
            }
        }
    }
    for (label c = 0; c < g.nCells; ++c)
        if (cellSeen[z(c)] != 1) { fail("hücre " + std::to_string(c) + " " + std::to_string(cellSeen[z(c)]) + " kez"); break; }
    for (label f = 0; f < g.nFaces(); ++f) {
        int expect = 1;
        if (f < nI) {
            bool cut = false;
            // kesik yüz iki rank'ta görülür; hangi rank'ların sahip olduğu cellSeen'den bilinmez -> faceSeen 1 ya da 2
            cut = faceSeen[z(f)] == 2;
            if (cut) ++r.nInterfaceFaces;
            expect = cut ? 2 : 1;
        }
        if (faceSeen[z(f)] != expect) { fail("yüz " + std::to_string(f) + " " + std::to_string(faceSeen[z(f)]) + " kez"); break; }
    }
    if (r.nProcFacesTotal != 2 * r.nInterfaceFaces) fail("işlemci yüz sayısı != 2 x arayüz yüzü");
    double vg = 0;
    for (label c = 0; c < g.nCells; ++c) vg += g.V[z(c)];
    r.volumeRelErr = std::fabs(vSum - vg) / std::fabs(vg);
    if (r.volumeRelErr > tol) fail("toplam hacim bağıl hata " + std::to_string(r.volumeRelErr));
    r.patchAreaRelErr.assign(g.patches.size(), 0.0);
    for (size_t p = 0; p < g.patches.size(); ++p) {
        double ag = 0;
        for (label f = g.patches[p].start; f < g.patches[p].start + g.patches[p].size; ++f) ag += g.magSf[z(f)];
        r.patchAreaRelErr[p] = ag > 0 ? std::fabs(pa[p] - ag) / ag : std::fabs(pa[p]);
        if (r.patchAreaRelErr[p] > tol) fail("yama '" + g.patches[p].name + "' alan bağıl hata");
    }
    if (r.maxProcSfErr > tol) fail("arayüz Sf eşleşme hatası " + std::to_string(r.maxProcSfErr));
    if (r.maxProcCfErr > tol) fail("arayüz Cf eşleşme hatası " + std::to_string(r.maxProcCfErr));
    return r;
}

namespace {
bool sameBits(const Vec3& a, const Vec3& b) { return std::memcmp(&a, &b, sizeof(Vec3)) == 0; }

std::vector<Vec3> packCfSf(const SubMesh& s, size_t pi) {
    const ProcPatch& pp = s.procPatches[pi];
    const Patch& lp = s.mesh.patches[z(pp.patch)];
    std::vector<Vec3> b(2 * pp.faceCells.size());
    for (size_t i = 0; i < pp.faceCells.size(); ++i) {
        b[2 * i] = s.mesh.Cf[z(lp.start) + i];
        b[2 * i + 1] = s.mesh.Sf[z(lp.start) + i];
    }
    return b;
}

// komşudan gelen (Cf, Sf) ile kendi (Cf, -Sf) bitlerini karşılaştırır; farklı yüz sayısını döndürür
label countMismatch(const SubMesh& s, size_t pi, const std::vector<Vec3>& nbrCfSf) {
    const Mesh& m = s.mesh;
    const ProcPatch& pp = s.procPatches[pi];
    const Patch& lp = m.patches[z(pp.patch)];
    if (nbrCfSf.size() != 2 * pp.faceCells.size())
        throw Error("syncProcFaceGeometry: rank " + std::to_string(s.rank) + " <- " + std::to_string(pp.nbrRank) +
                    " işlemci yaması boyutu uyuşmuyor");
    label bad = 0;
    for (size_t i = 0; i < pp.faceCells.size(); ++i) {
        const size_t f = z(lp.start) + i;
        if (!sameBits(m.Cf[f], nbrCfSf[2 * i]) || !sameBits(m.Sf[f], -nbrCfSf[2 * i + 1])) ++bad;
    }
    return bad;
}

void throwIfMismatch(const SubMesh& s, const std::vector<label>& bad) {
    std::string msg;
    for (size_t i = 0; i < bad.size(); ++i)
        if (bad[i])
            msg += " " + std::to_string(s.rank) + "<->" + std::to_string(s.procPatches[i].nbrRank) + ": " +
                   std::to_string(bad[i]) + "/" + std::to_string(s.procPatches[i].faceCells.size()) + " yüz;";
    if (!msg.empty())
        throw Error("işlemci yüzü geometri doğrulaması BAŞARISIZ (Cf/Sf bitleri iki tarafta tutarsız; yön-duyarlı "
                    "geometri kullanılmamış ya da noktalar kayıplı):" + msg);
}
}  // namespace

label syncProcFaceGeometry(SubMesh& s, Comm& comm, int tag) {
    if (s.mesh.Cf.size() != size_t(s.mesh.nFaces())) throw Error("syncProcFaceGeometry: geometri hesaplanmamış");
    for (size_t i = 0; i < s.procPatches.size(); ++i) comm.sendVec(s.procPatches[i].nbrRank, tag, packCfSf(s, i));
    // önce tüm alımlar (hata olsa da iletiler tüketilir), sonra karar
    std::vector<label> bad(s.procPatches.size(), 0);
    label n = 0;
    for (size_t i = 0; i < s.procPatches.size(); ++i) {
        bad[i] = countMismatch(s, i, comm.recvVec<Vec3>(s.procPatches[i].nbrRank, tag));
        n += label(s.procPatches[i].faceCells.size());
    }
    throwIfMismatch(s, bad);
    return n;
}

label syncProcFaceGeometry(std::vector<SubMesh>& subs) {
    label n = 0;
    for (size_t r = 0; r < subs.size(); ++r) {
        if (subs[r].mesh.Cf.size() != size_t(subs[r].mesh.nFaces())) throw Error("syncProcFaceGeometry: geometri hesaplanmamış");
        std::vector<label> bad(subs[r].procPatches.size(), 0);
        for (size_t i = 0; i < subs[r].procPatches.size(); ++i) {
            const int nb = subs[r].procPatches[i].nbrRank;
            size_t j = 0;
            while (j < subs[z(nb)].procPatches.size() && subs[z(nb)].procPatches[j].nbrRank != int(r)) ++j;
            if (j == subs[z(nb)].procPatches.size()) throw Error("syncProcFaceGeometry: karşı tarafta işlemci yaması yok");
            bad[i] = countMismatch(subs[r], i, packCfSf(subs[z(nb)], j));
            n += label(subs[r].procPatches[i].faceCells.size());
        }
        throwIfMismatch(subs[r], bad);
    }
    return n;
}

// ------------------------------------------------------------------------------------ işlemci dizinleri
namespace {
namespace fs = std::filesystem;

const char* const kProcPrefix = "procBoundary";

// "procBoundary<a>to<b>" -> (a, b); biçim dışıysa false
bool parseProcPatchName(const std::string& n, int& a, int& b) {
    const std::string pre = kProcPrefix;
    if (n.compare(0, pre.size(), pre) != 0) return false;
    size_t i = pre.size();
    auto num = [&](int& v) {
        const size_t s0 = i;
        long long x = 0;
        while (i < n.size() && n[i] >= '0' && n[i] <= '9' && i - s0 < 9) x = x * 10 + (n[i++] - '0');
        v = int(x);
        return i > s0;
    };
    if (!num(a)) return false;
    if (n.compare(i, 2, "to") != 0) return false;
    i += 2;
    return num(b) && i == n.size();
}

std::string boundaryText(const SubMesh& s) {
    const Mesh& m = s.mesh;
    std::string t =
        "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       polyBoundaryMesh;\n"
        "    location    \"constant/polyMesh\";\n    object      boundary;\n}\n\n";
    t += std::to_string(m.patches.size()) + "\n(\n";
    size_t pi = 0;
    for (size_t p = 0; p < m.patches.size(); ++p) {
        const Patch& pt = m.patches[p];
        t += "    " + pt.name + "\n    {\n        type            " + pt.type + ";\n";
        if (int(p) >= s.nOrigPatches) t += "        inGroups        List<word> 1(processor);\n";
        t += "        nFaces          " + std::to_string(pt.size) + ";\n        startFace       " + std::to_string(pt.start) + ";\n";
        if (int(p) >= s.nOrigPatches) {
            const ProcPatch& pp = s.procPatches[pi++];
            t += "        matchTolerance  0.0001;\n        transform       unknown;\n        myProcNo        " +
                 std::to_string(s.rank) + ";\n        neighbProcNo    " + std::to_string(pp.nbrRank) + ";\n";
        }
        t += "    }\n";
    }
    t += ")\n";
    return t;
}

void writeTextAtomic(const std::string& file, const std::string& text) {
    const std::string tmp = file + ".tmp";
    {
        std::ofstream o(tmp, std::ios::binary | std::ios::trunc);
        if (!o) throw Error("yazılamadı: " + tmp);
        o.write(text.data(), std::streamsize(text.size()));
        o.close();
        if (!o) throw Error("yazma hatası: " + tmp);
    }
    std::error_code ec;
    fs::rename(tmp, file, ec);
    if (ec) throw Error("yeniden adlandırılamadı: " + tmp + " -> " + file + " (" + ec.message() + ")");
}

void validateSubMesh(const SubMesh& s) {
    const Mesh& m = s.mesh;
    if (label(s.cellMap.size()) != m.nCells || s.pointMap.size() != m.points.size() ||
        label(s.faceMap.size()) != m.nFaces() || label(s.faceFlip.size()) != m.nFaces())
        throw Error("writeProcessorMesh: rank " + std::to_string(s.rank) + " adresleme dizileri ağ boyutlarıyla uyuşmuyor");
    if (s.nOrigPatches < 0 || size_t(s.nOrigPatches) + s.procPatches.size() != m.patches.size())
        throw Error("writeProcessorMesh: yama sayısı (özgün + işlemci) tutarsız");
    for (size_t i = 0; i < s.procPatches.size(); ++i)
        if (s.procPatches[i].patch != s.nOrigPatches + int(i) || m.patches[z(s.procPatches[i].patch)].type != "processor")
            throw Error("writeProcessorMesh: işlemci yamaları özgün yamalardan sonra sırayla gelmeli");
}
}  // namespace

std::string processorDir(const std::string& caseDir, int rank) { return caseDir + "/processor" + std::to_string(rank); }

void writeProcessorMesh(const SubMesh& s, const std::string& procDir, const ProcessorMeshWriteOptions& opt) {
    validateSubMesh(s);
    const Mesh& m = s.mesh;
    const std::string pm = procDir + "/constant/polyMesh";
    std::error_code ec;
    fs::create_directories(pm, ec);
    if (ec) throw Error("dizin oluşturulamadı: " + pm + " (" + ec.message() + ")");
    int bits = opt.labelBits;
    if (!opt.binary) bits = 64;
    if (bits == 0) {
        // tek label genişliği: yerel boyutlar + global numaralar (faceProcAddressing 1 tabanlı)
        label mx = std::max<label>({label(m.points.size()), m.nCells, m.nFaces(), label(m.faceConn.size()),
                                    label(m.faceOffsets.size()), label(m.patches.size())});
        for (label v : s.cellMap) mx = std::max(mx, v);
        for (label v : s.pointMap) mx = std::max(mx, v);
        for (label v : s.faceMap) mx = std::max(mx, v + 1);
        bits = mx <= label(0x7fffffff) ? 32 : 64;
    }
    if (bits != 32 && bits != 64) throw Error("writeProcessorMesh: labelBits 0, 32 ya da 64 olmalı");
    PolyMeshWriteOptions po;
    po.binary = opt.binary;
    po.labelBits = bits;
    po.location = "constant/polyMesh";
    writePolyMesh(m, pm, po);
    writeTextAtomic(pm + "/boundary", boundaryText(s));   // işlemci yamalarının myProcNo/neighbProcNo girdileri
    LabelListOptions lo;
    lo.binary = opt.binary;
    lo.labelBits = bits;
    lo.location = "constant/polyMesh";
    writeLabelList(pm + "/cellProcAddressing", s.cellMap, lo);
    writeLabelList(pm + "/pointProcAddressing", s.pointMap, lo);
    {
        std::vector<label> fpa(s.faceMap.size());
        for (size_t f = 0; f < fpa.size(); ++f) fpa[f] = encodeFaceProc(s.faceMap[f], s.faceFlip[f] < 0);
        writeLabelList(pm + "/faceProcAddressing", fpa, lo);
    }
    {
        std::vector<label> bpa(m.patches.size(), -1);
        for (int p = 0; p < s.nOrigPatches; ++p) bpa[z(p)] = p;
        writeLabelList(pm + "/boundaryProcAddressing", bpa, lo);
    }
}

void writeProcessorMeshes(const std::vector<SubMesh>& subs, const std::string& caseDir, const ProcessorMeshWriteOptions& opt) {
    for (size_t r = 0; r < subs.size(); ++r) {
        if (subs[r].rank != int(r)) throw Error("writeProcessorMeshes: alt ağlar rank sırasında olmalı");
        writeProcessorMesh(subs[r], processorDir(caseDir, int(r)), opt);
    }
}

SubMesh readProcessorMesh(const std::string& caseDir, int rank, int nRanks, const PolyMeshReadOptions& opt) {
    if (nRanks < 0) {
        nRanks = 0;
        std::error_code ec;
        while (fs::is_directory(processorDir(caseDir, nRanks), ec)) ++nRanks;
    }
    if (rank < 0 || rank >= nRanks)
        throw Error("readProcessorMesh: rank " + std::to_string(rank) + " geçersiz (" + std::to_string(nRanks) + " rank; " +
                    caseDir + "/processor* var mı?)");
    const std::string pm = processorDir(caseDir, rank) + "/constant/polyMesh";
    const std::string tag = "readProcessorMesh(" + pm + "): ";
    SubMesh s;
    s.rank = rank;
    s.nRanks = nRanks;
    s.mesh = readPolyMesh(pm, opt);
    Mesh& m = s.mesh;
    s.cellMap = readLabelList(pm + "/cellProcAddressing", opt);
    s.pointMap = readLabelList(pm + "/pointProcAddressing", opt);
    const std::vector<label> fpa = readLabelList(pm + "/faceProcAddressing", opt);
    const std::vector<label> bpa = readLabelList(pm + "/boundaryProcAddressing", opt);
    if (label(s.cellMap.size()) != m.nCells) throw Error(tag + "cellProcAddressing boyutu hücre sayısından farklı");
    if (s.pointMap.size() != m.points.size()) throw Error(tag + "pointProcAddressing boyutu nokta sayısından farklı");
    if (label(fpa.size()) != m.nFaces()) throw Error(tag + "faceProcAddressing boyutu yüz sayısından farklı");
    if (bpa.size() != m.patches.size()) throw Error(tag + "boundaryProcAddressing boyutu yama sayısından farklı");
    for (size_t c = 1; c < s.cellMap.size(); ++c)
        if (s.cellMap[c] <= s.cellMap[c - 1]) throw Error(tag + "cellProcAddressing artan değil (sözleşme)");
    s.faceMap.resize(fpa.size());
    s.faceFlip.resize(fpa.size());
    for (size_t f = 0; f < fpa.size(); ++f) {
        if (fpa[f] == 0) throw Error(tag + "faceProcAddressing'de 0 (1 tabanlı olmalı)");
        bool flipped = false;
        decodeFaceProc(fpa[f], s.faceMap[f], flipped);
        s.faceFlip[f] = flipped ? -1 : 1;
    }
    // yamalar: önce özgün (boundaryProcAddressing = kendi indisi), sonra işlemci (komşu rank artan)
    int p = 0;
    while (p < int(m.patches.size()) && m.patches[z(p)].type != "processor") {
        if (bpa[z(p)] != p) throw Error(tag + "boundaryProcAddressing özgün yama sırasıyla uyuşmuyor (yama " + m.patches[z(p)].name + ")");
        ++p;
    }
    s.nOrigPatches = p;
    int prevNbr = -1;
    for (; p < int(m.patches.size()); ++p) {
        const Patch& lp = m.patches[z(p)];
        int a = -1, b = -1;
        if (lp.type != "processor" || !parseProcPatchName(lp.name, a, b))
            throw Error(tag + "özgün yama işlemci yamalarından sonra geliyor ya da ad biçimi hatalı: " + lp.name);
        if (a != rank || b == rank || b < 0 || b >= nRanks || b <= prevNbr)
            throw Error(tag + "işlemci yaması " + lp.name + " rank/komşu sırası hatalı");
        if (bpa[z(p)] != -1) throw Error(tag + "işlemci yaması için boundaryProcAddressing -1 olmalı");
        prevNbr = b;
        ProcPatch pp;
        pp.patch = p;
        pp.nbrRank = b;
        pp.faceCells.assign(m.owner.begin() + lp.start, m.owner.begin() + lp.start + lp.size);
        pp.globalFaces.assign(s.faceMap.begin() + lp.start, s.faceMap.begin() + lp.start + lp.size);
        for (size_t i = 1; i < pp.globalFaces.size(); ++i)
            if (pp.globalFaces[i] <= pp.globalFaces[i - 1]) throw Error(tag + lp.name + " yüzleri global yüz artan değil (sözleşme)");
        s.procPatches.push_back(std::move(pp));   // nbrCells: halo değişimiyle doldurulur
    }
    m.faceGlobalId = s.faceMap;
    m.faceGlobalFlip = s.faceFlip;
    return s;
}

Halo::Halo(const SubMesh& s) {
    for (const ProcPatch& pp : s.procPatches) {
        nbr_.push_back(pp.nbrRank);
        patch_.push_back(pp.patch);
        faceCells_.push_back(pp.faceCells);
    }
}

}  // namespace oscar
