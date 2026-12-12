// OSCAR Private — İP-8b1: ParContext gerçekleştirmesi (bkz. parctx.hpp).
#include "parallel/context/parctx.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <numeric>
#include <utility>

namespace oscar {

namespace {
inline std::size_t z(label i) { return static_cast<std::size_t>(i); }
inline bool sameBits(scalar a, scalar b) { return std::memcmp(&a, &b, sizeof(scalar)) == 0; }
}  // namespace

// ------------------------------------------------------------------ özet / denetim yardımcıları
std::uint64_t fnv1a(const void* data, std::size_t bytes, std::uint64_t h) {
    const unsigned char* p = static_cast<const unsigned char*>(data);
    for (std::size_t i = 0; i < bytes; ++i) {
        h ^= static_cast<std::uint64_t>(p[i]);
        h *= 1099511628211ull;
    }
    return h;
}

bool parCheckEnabled() {
    static const bool on = [] {
        const char* e = std::getenv("OSCAR_PAR_CHECK");
        return e != nullptr && std::string(e) == "1";
    }();
    return on;
}

void parCheckPrint(const std::string& name, std::uint64_t hash) {
    std::printf("PARCHECK %s %016llx\n", name.c_str(), static_cast<unsigned long long>(hash));
    std::fflush(stdout);
}

std::uint64_t serialFieldHash(const std::vector<scalar>& v) { return fnv1a(v.data(), v.size() * sizeof(scalar)); }
std::uint64_t serialFieldHash(const std::vector<Vec3>& v) { return fnv1a(v.data(), v.size() * sizeof(Vec3)); }

// ------------------------------------------------------------------ kurulum
ParContext::ParContext(Comm& comm, SubMesh&& sub) : comm_(&comm), sub_(std::move(sub)) {
    Mesh& m = sub_.mesh;
    if (sub_.rank != comm.rank() || sub_.nRanks != comm.size())
        throw Error("ParContext: alt ağ rank/boyut (" + std::to_string(sub_.rank) + "/" + std::to_string(sub_.nRanks) +
                    ") iletişimciyle (" + std::to_string(comm.rank()) + "/" + std::to_string(comm.size()) + ") uyuşmuyor");
    if (comm.size() > 1 && !m.hasGlobalFaceInfo())
        throw Error("ParContext: alt ağda global yüz bilgisi (faceGlobalId/faceGlobalFlip) yok");
    const label nF = m.nFaces(), nI = m.nInternalFaces();

    // fiziksel / işlemci yüz sınırı; işlemci yamaları bitişik ve sonda olmalı
    nPhys_ = sub_.procPatches.empty() ? nF : m.patches[z(sub_.procPatches.front().patch)].start;
    label pf0 = 0;
    patchPf0_.clear();
    for (const ProcPatch& pp : sub_.procPatches) {
        const Patch& pt = m.patches[z(pp.patch)];
        if (pt.start != nPhys_ + pf0 || pt.size != label(pp.faceCells.size()))
            throw Error("ParContext: işlemci yaması " + pt.name + " bitişik değil ya da boyutu uyuşmuyor");
        patchPf0_.push_back(pf0);
        pf0 += pt.size;
    }
    if (nPhys_ + pf0 != nF || nPhys_ < nI) throw Error("ParContext: işlemci yüzleri ağın sonunda değil");
    for (int ip = 0; ip < sub_.nOrigPatches; ++ip)
        if (m.patches[z(ip)].start + m.patches[z(ip)].size > nPhys_)
            throw Error("ParContext: özgün yama işlemci yüz bölgesine taşıyor");

    if (label(m.C.size()) != m.nCells || label(m.Cf.size()) != nF || label(m.cellFaces.size()) != m.nCells) m.computeGeometry();
    halo_ = Halo(sub_);

    // nbrCells: tek halo değişimi (yerel hücre indisleri). Doluysa (bellek içi decompose) doğrulanır.
    {
        std::vector<label> idx(z(m.nCells));
        std::iota(idx.begin(), idx.end(), label(0));
        std::vector<std::vector<label>> nb;
        halo_.exchange(comm, idx, nb, partag::kInit);
        for (std::size_t i = 0; i < sub_.procPatches.size(); ++i) {
            ProcPatch& pp = sub_.procPatches[i];
            if (pp.nbrCells.empty()) pp.nbrCells = nb[i];
            else if (pp.nbrCells != nb[i])
                throw Error("ParContext: procPatch nbrCells halo değişimiyle uyuşmuyor (rank " + std::to_string(comm.rank()) +
                            " <-> " + std::to_string(pp.nbrRank) + ")");
        }
    }
    const label nP = nF - nPhys_;
    pfCell_.assign(z(nP), 0);
    pfNbr_.assign(z(nP), 0);
    pfRank_.assign(z(nP), -1);
    for (std::size_t i = 0; i < sub_.procPatches.size(); ++i) {
        const ProcPatch& pp = sub_.procPatches[i];
        for (std::size_t k = 0; k < pp.faceCells.size(); ++k) {
            const std::size_t pf = z(patchPf0_[i]) + k;
            pfCell_[pf] = pp.faceCells[k];
            pfNbr_[pf] = pp.nbrCells[k];
            pfRank_[pf] = pp.nbrRank;
            if (m.owner[z(nPhys_) + pf] != pp.faceCells[k]) throw Error("ParContext: işlemci yüzü sahibi faceCells ile uyuşmuyor");
        }
    }

    // komşu hücre merkezi ve hacmi (alt ağ C/V global ile bit aynı -> iki taraf aynı bitleri görür)
    HaloPack(*this, partag::kInit).add(m.C, nbrC_).add(m.V, nbrV_).exchange();

    // işlemci yüzü geometrisi: Mesh::computeGeometry iç yüz formülünün GLOBAL yönde aynısı (kanonik çekirdek)
    pg_.assign(z(nP), ProcFaceGeom());
    for (label pf = 0; pf < nP; ++pf) {
        const label f = nPhys_ + pf;
        ProcFaceGeom& g = pg_[z(pf)];
        g.sign = m.globalFlip(f) < 0 ? -1 : 1;
        const Vec3& Cl = m.C[z(pfCell_[z(pf)])];
        const Vec3& Ch = nbrC_[z(pf)];
        const Vec3& Co = g.sign > 0 ? Cl : Ch;
        const Vec3& Cn = g.sign > 0 ? Ch : Cl;
        const Vec3& Cf = m.Cf[z(f)];
        g.Sf = g.sign > 0 ? m.Sf[z(f)] : -m.Sf[z(f)];
        g.magSf = m.magSf[z(f)];
        const Vec3 n = g.Sf / std::max(g.magSf, VSMALL);
        scalar dO = dot(n, Cf - Co);
        scalar dN = dot(n, Cn - Cf);
        scalar den = dO + dN;
        scalar w = std::fabs(den) > VSMALL ? dN / den : 0.5;
        w = std::min(std::max(w, 0.05), 0.95);
        g.w = w;
        Vec3 d = Cn - Co;
        scalar nd = std::max(dot(n, d), 0.05 * mag(d));
        g.deltaCoeff = 1.0 / std::max(nd, VSMALL);
        g.corrVec = n - d * g.deltaCoeff;
        const Vec3 k = Cf - (Co + (1.0 - w) * d);
        if (mag(k) > 1e-8 * mag(d)) g.skewVec = k;
    }

    // açılış doğrulaması: işlemci yüzü Cf/Sf iki tarafta bit aynı (değilse Error)
    syncProcFaceGeometry(sub_, comm, partag::kGeoSync);

    // kanonik CSR: global yüz artan (iç < sınır), işaret = global rol
    cfStart_.assign(z(m.nCells) + 1, 0);
    for (label c = 0; c < m.nCells; ++c) cfStart_[z(c) + 1] = cfStart_[z(c)] + label(m.cellFaces[z(c)].size());
    cfIdx_.assign(z(cfStart_.back()), 0);
    cfSign_.assign(z(cfStart_.back()), 1);
    std::vector<std::pair<std::pair<int, label>, label>> tmp;
    for (label c = 0; c < m.nCells; ++c) {
        const auto& cf = m.cellFaces[z(c)];
        tmp.clear();
        for (label f : cf) {
            const int physBoundary = (f >= nI && f < nPhys_) ? 1 : 0;
            tmp.push_back({{physBoundary, m.globalFace(f)}, f});
        }
        std::sort(tmp.begin(), tmp.end());
        label pos = cfStart_[z(c)];
        for (const auto& t : tmp) {
            const label f = t.second;
            cfIdx_[z(pos)] = f;
            const int role = (m.owner[z(f)] == c ? 1 : -1) * (m.globalFlip(f) < 0 ? -1 : 1);
            cfSign_[z(pos)] = static_cast<signed char>(role);
            ++pos;
        }
    }
    nGlobalCells_ = comm.allreduceSum(static_cast<long long>(m.nCells));
}

std::unique_ptr<ParContext> ParContext::fromProcessorDir(Comm& comm, const std::string& caseDir, const PolyMeshReadOptions& opt) {
    SubMesh s = readProcessorMesh(caseDir, comm.rank(), comm.size(), opt);
    return std::unique_ptr<ParContext>(new ParContext(comm, std::move(s)));
}

std::unique_ptr<ParContext> ParContext::fromDecompose(Comm& comm, const Mesh& global, const std::vector<int>& cellRank) {
    SubMesh s = decomposeRank(global, cellRank, comm.size(), comm.rank());
    return std::unique_ptr<ParContext>(new ParContext(comm, std::move(s)));
}

// ------------------------------------------------------------------ iletişim
void ParContext::exchangeBytes(const std::vector<std::vector<char>>& snd, std::vector<std::vector<char>>& rcv, int tag) const {
    const std::size_t nP = sub_.procPatches.size();
    for (std::size_t i = 0; i < nP; ++i) comm_->send(sub_.procPatches[i].nbrRank, tag, snd[i].data(), snd[i].size());
    rcv.resize(nP);
    for (std::size_t i = 0; i < nP; ++i) rcv[i] = comm_->recv(sub_.procPatches[i].nbrRank, tag);
}

void HaloPack::exchange() {
    const ParContext& c = *ctx_;
    const auto& pps = c.sub_.procPatches;
    const std::size_t nP = pps.size();
    const std::size_t nPf = z(c.nProcFaces());
    std::size_t rowBytes = 0;
    for (const Entry& e : entries_) {
        if (e.srcSize(e.src) != z(c.nCells())) throw Error("HaloPack: alan boyutu hücre sayısından farklı");
        rowBytes += e.esz;
    }
    std::vector<std::vector<char>> snd(nP), rcv;
    for (std::size_t i = 0; i < nP; ++i) {
        const auto& fc = pps[i].faceCells;
        std::vector<char>& b = snd[i];
        b.resize(fc.size() * rowBytes);
        char* q = b.data();
        for (const Entry& e : entries_) {
            const char* s = e.srcData(e.src);
            for (std::size_t k = 0; k < fc.size(); ++k, q += e.esz) std::memcpy(q, s + z(fc[k]) * e.esz, e.esz);
        }
    }
    c.exchangeBytes(snd, rcv, tag_);
    std::vector<char*> dst(entries_.size());
    for (std::size_t j = 0; j < entries_.size(); ++j) dst[j] = entries_[j].dstPrep(entries_[j].dst, nPf);
    for (std::size_t i = 0; i < nP; ++i) {
        const std::size_t n = pps[i].faceCells.size();
        if (rcv[i].size() != n * rowBytes)
            throw Error("HaloPack: rank " + std::to_string(c.rank()) + " <- " + std::to_string(pps[i].nbrRank) +
                        " paket boyutu uyuşmuyor (alan sayısı/türü iki tarafta aynı olmalı)");
        const char* q = rcv[i].data();
        for (std::size_t j = 0; j < entries_.size(); ++j) {
            const std::size_t es = entries_[j].esz;
            if (n) std::memcpy(dst[j] + z(c.patchPf0_[i]) * es, q, n * es);
            q += n * es;
        }
    }
}

// ------------------------------------------------------------------ denetimler
template <class T>
std::uint64_t ParContext::globalHashT(const std::vector<T>& cellVals) const {
    if (label(cellVals.size()) != nCells()) throw Error("globalHash: alan boyutu hücre sayısından farklı");
    std::uint64_t h = 0;
    if (!parallel()) {
        // P=1: cellMap birim (yerel sıra = global sıra) olmalı
        h = fnv1a(cellVals.data(), cellVals.size() * sizeof(T));
    } else {
        const std::vector<std::vector<label>> ids = comm_->gatherVec(sub_.cellMap, 0);
        const std::vector<std::vector<T>> vals = comm_->gatherVec(cellVals, 0);
        if (master()) {
            const std::size_t N = static_cast<std::size_t>(nGlobalCells_);
            std::vector<T> g(N);
            std::vector<char> seen(N, 0);
            for (std::size_t r = 0; r < ids.size(); ++r) {
                if (ids[r].size() != vals[r].size()) throw Error("globalHash: rank " + std::to_string(r) + " boyut uyuşmuyor");
                for (std::size_t k = 0; k < ids[r].size(); ++k) {
                    const label gc = ids[r][k];
                    if (gc < 0 || z(gc) >= N || seen[z(gc)]) throw Error("globalHash: global hücre numarası geçersiz/yinelenmiş");
                    seen[z(gc)] = 1;
                    g[z(gc)] = vals[r][k];
                }
            }
            h = fnv1a(g.data(), N * sizeof(T));
        }
        comm_->broadcast(&h, sizeof h, 0);
    }
    return h;
}

std::uint64_t ParContext::globalHash(const std::vector<scalar>& v) const { return globalHashT(v); }
std::uint64_t ParContext::globalHash(const std::vector<Vec3>& v) const { return globalHashT(v); }

void ParContext::parCheck(const std::string& name, const std::vector<scalar>& v) const {
    if (!parCheckEnabled()) return;
    const std::uint64_t h = globalHash(v);
    if (master()) parCheckPrint(name, h);
}
void ParContext::parCheck(const std::string& name, const std::vector<Vec3>& v) const {
    if (!parCheckEnabled()) return;
    const std::uint64_t h = globalHash(v);
    if (master()) parCheckPrint(name, h);
}

ProcAntisymReport ParContext::checkProcAntisymmetry(const std::vector<scalar>& faceField, int tag) const {
    if (label(faceField.size()) < mesh().nFaces()) throw Error("checkProcAntisymmetry: alan boyutu yüz sayısından küçük");
    const label nP = nProcFaces();
    std::vector<scalar> mine(faceField.begin() + nPhys_, faceField.begin() + nPhys_ + nP), theirs;
    haloFaces(mine, theirs, tag);
    long long bad = 0;
    scalar mx = 0;
    for (label pf = 0; pf < nP; ++pf) {
        const scalar a = mine[z(pf)], b = theirs[z(pf)];
        const bool ok = sameBits(a, -b) || (a == 0.0 && b == 0.0);
        if (!ok) ++bad;
        mx = std::max(mx, std::fabs(a + b));
    }
    ProcAntisymReport r;
    std::vector<long long> cnt = {static_cast<long long>(nP), bad};
    comm_->allreduce(cnt, ReduceOp::Sum);
    r.nFaces = cnt[0];
    r.nBitMismatch = cnt[1];
    r.maxAbs = comm_->allreduceMax(mx);
    return r;
}

}  // namespace oscar
