// OSCAR Private — İP-8p: alan ayrıştırma. Ayrıntı: decomp.hpp
#include "decomp.hpp"

#include <algorithm>
#include <cmath>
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
void applyAuthoritative(SubMesh& s, size_t pi, const std::vector<Vec3>& nbrCfSf) {
    Mesh& m = s.mesh;
    const ProcPatch& pp = s.procPatches[pi];
    const Patch& lp = m.patches[z(pp.patch)];
    if (nbrCfSf.size() != 2 * pp.faceCells.size()) throw Error("syncProcFaceGeometry: boyut uyuşmuyor");
    for (size_t i = 0; i < pp.faceCells.size(); ++i) {
        const label f = lp.start + label(i);
        if (s.faceFlip[z(f)] > 0) continue;   // yetkili taraf bu rank
        m.Cf[z(f)] = nbrCfSf[2 * i];
        m.Sf[z(f)] = -nbrCfSf[2 * i + 1];
        m.magSf[z(f)] = mag(m.Sf[z(f)]);
        // computeGeometry'deki sınır yüzü formülleriyle aynı
        const Vec3 n = m.Sf[z(f)] / std::max(m.magSf[z(f)], VSMALL);
        const Vec3 d = m.Cf[z(f)] - m.C[z(m.owner[z(f)])];
        const scalar nd = std::max(dot(n, d), 0.05 * mag(d));
        if (z(f) < m.wallDist.size()) m.wallDist[z(f)] = std::max(nd, VSMALL);
        if (z(f) < m.deltaCoeff.size()) m.deltaCoeff[z(f)] = 1.0 / std::max(nd, VSMALL);
    }
}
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
}  // namespace

void syncProcFaceGeometry(SubMesh& s, Comm& comm, int tag) {
    if (s.mesh.Cf.size() != size_t(s.mesh.nFaces())) throw Error("syncProcFaceGeometry: geometri hesaplanmamış");
    for (size_t i = 0; i < s.procPatches.size(); ++i) comm.sendVec(s.procPatches[i].nbrRank, tag, packCfSf(s, i));
    for (size_t i = 0; i < s.procPatches.size(); ++i)
        applyAuthoritative(s, i, comm.recvVec<Vec3>(s.procPatches[i].nbrRank, tag));
}

void syncProcFaceGeometry(std::vector<SubMesh>& subs) {
    // önce tüm paketler (yetkili değerler değişmeden okunur), sonra uygula
    std::vector<std::vector<std::vector<Vec3>>> packs(subs.size());
    for (size_t r = 0; r < subs.size(); ++r)
        for (size_t i = 0; i < subs[r].procPatches.size(); ++i) packs[r].push_back(packCfSf(subs[r], i));
    for (size_t r = 0; r < subs.size(); ++r)
        for (size_t i = 0; i < subs[r].procPatches.size(); ++i) {
            const int nb = subs[r].procPatches[i].nbrRank;
            size_t j = 0;
            while (subs[z(nb)].procPatches[j].nbrRank != int(r)) ++j;
            applyAuthoritative(subs[r], i, packs[z(nb)][j]);
        }
}

Halo::Halo(const SubMesh& s) {
    for (const ProcPatch& pp : s.procPatches) {
        nbr_.push_back(pp.nbrRank);
        patch_.push_back(pp.patch);
        faceCells_.push_back(pp.faceCells);
    }
}

}  // namespace oscar
