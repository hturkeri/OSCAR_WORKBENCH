// OSCAR Private — global sıralı paralel G/Ç (bkz. GlobalIo.hpp).
#include "io/output/GlobalIo.hpp"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <numeric>

#include "parallel/context/parctx.hpp"
#ifdef OSCAR_WITH_MPI
#include "parallel/communication/comm_mpi.hpp"
#endif

namespace oscar {

// ------------------------------------------------------------------------------------------------ yerleşim
IoLayout IoLayout::serialLayout(const Mesh& m) {
    IoLayout L;
    L.nCells = m.nCells;
    L.nFaces = m.nFaces();
    L.nInternal = m.nInternalFaces();
    L.nPoints = std::int64_t(m.points.size());
    L.nLocalCells = m.nCells;
    L.nLocalInternal = m.nInternalFaces();
    L.nLocalPhys = m.nFaces();
    L.nLocalFaces = m.nFaces();
    L.nLocalPoints = label(m.points.size());
    L.ownedFaces.resize(static_cast<size_t>(m.nFaces()));
    std::iota(L.ownedFaces.begin(), L.ownedFaces.end(), label(0));
    return L;
}

IoLayout IoLayout::parallelLayout(const ParContext& X) {
    IoLayout L;
    const SubMesh& s = X.sub();
    const Mesh& m = X.mesh();
    L.comm = &X.comm();
    L.rank = X.rank();
    L.nRanks = X.nRanks();
    L.nLocalCells = m.nCells;
    L.nLocalInternal = m.nInternalFaces();
    L.nLocalPhys = X.nPhysFaces();
    L.nLocalFaces = m.nFaces();
    L.nLocalPoints = label(m.points.size());
    L.cellGid.assign(s.cellMap.begin(), s.cellMap.end());
    L.faceGid.assign(s.faceMap.begin(), s.faceMap.end());
    L.pointGid.assign(s.pointMap.begin(), s.pointMap.end());
    L.faceFlip.assign(static_cast<size_t>(m.nFaces()), 1);
    if (!s.faceFlip.empty()) L.faceFlip.assign(s.faceFlip.begin(), s.faceFlip.end());
    long long nOwnedProc = 0;
    for (label f = 0; f < L.nLocalFaces; ++f) {
        if (f < L.nLocalPhys || L.faceFlip[size_t(f)] > 0) L.ownedFaces.push_back(f);
        if (f >= L.nLocalPhys && L.faceFlip[size_t(f)] > 0) ++nOwnedProc;
    }
    {   // işlemci yüzlerinin karşı hücre global numaraları (TOPLU halo; global numaralar < 2^53, double'da tam)
        std::vector<scalar> gidD(L.cellGid.begin(), L.cellGid.end()), nbr;
        X.haloCells(gidD, nbr, partag::kHdf5);
        L.procNbrCell.assign(nbr.begin(), nbr.end());
    }
    std::int64_t maxPoint = -1;
    for (auto g : L.pointGid) maxPoint = std::max(maxPoint, g);
    std::vector<double> v = {double(m.nCells), double(L.nLocalInternal + nOwnedProc), double(L.nLocalPhys - L.nLocalInternal),
                             double(maxPoint)};
    X.comm().allreduce(v, std::vector<ReduceOp>{ReduceOp::Sum, ReduceOp::Sum, ReduceOp::Sum, ReduceOp::Max});
    L.nCells = std::int64_t(v[0]);
    L.nInternal = std::int64_t(v[1]);
    L.nFaces = std::int64_t(v[1]) + std::int64_t(v[2]);
    L.nPoints = std::int64_t(v[3]) + 1;
    return L;
}

std::int64_t IoLayout::globalOwner(const Mesh& m, label f) const {
    if (f < nLocalPhys || flip(f) > 0) return cell(m.owner[size_t(f)]);
    return procNbrCell[size_t(f - nLocalPhys)];   // ters yönlü işlemci yüzü: global sahip karşı rank'ta
}

std::int64_t IoLayout::globalNeighbour(const Mesh& m, label f) const {
    if (f < nLocalInternal) return cell(m.neighbour[size_t(f)]);
    if (f < nLocalPhys) return -1;
    return flip(f) > 0 ? procNbrCell[size_t(f - nLocalPhys)] : cell(m.owner[size_t(f)]);
}

// ------------------------------------------------------------------------------------------------ sağlama
namespace {
inline std::uint64_t mix64(std::uint64_t z) {   // splitmix64 sonlandırıcısı
    z += 0x9E3779B97F4A7C15ull;
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}
}  // namespace

std::uint64_t rowHash(std::int64_t gid, const void* row, std::size_t bytes) {
    std::uint64_t h = 1469598103934665603ull;   // FNV-1a 64
    const unsigned char* p = static_cast<const unsigned char*>(row);
    for (std::size_t i = 0; i < bytes; ++i) {
        h ^= p[i];
        h *= 1099511628211ull;
    }
    return mix64(h ^ mix64(std::uint64_t(gid)));
}

std::vector<std::uint64_t> reduceHashes(Comm* comm, const std::vector<std::uint64_t>& partial) {
    if (!comm || comm->size() == 1) return partial;
    // 16 bitlik dört basamak ayrı ayrı toplanır (double'da tam: P < 2^37), sonra mod 2^64 birleştirilir
    std::vector<double> v(4 * partial.size());
    for (size_t i = 0; i < partial.size(); ++i)
        for (int k = 0; k < 4; ++k) v[4 * i + size_t(k)] = double((partial[i] >> (16 * k)) & 0xFFFFull);
    comm->allreduce(v, ReduceOp::Sum);
    std::vector<std::uint64_t> r(partial.size(), 0);
    for (size_t i = 0; i < partial.size(); ++i)
        for (int k = 0; k < 4; ++k) r[i] += std::uint64_t(v[4 * i + size_t(k)]) << (16 * k);
    return r;
}

std::uint64_t reduceHash(Comm* comm, std::uint64_t partial) { return reduceHashes(comm, {partial})[0]; }

std::uint64_t partialHash(const std::vector<std::int64_t>& gids, const void* rows, std::size_t rowBytes) {
    std::uint64_t h = 0;
    const char* p = static_cast<const char*>(rows);
    for (size_t i = 0; i < gids.size(); ++i) h += rowHash(gids[i], p + i * rowBytes, rowBytes);
    return h;
}

std::string hashHex(std::uint64_t h) {
    char b[24];
    std::snprintf(b, sizeof b, "%016llx", static_cast<unsigned long long>(h));
    return b;
}

// ------------------------------------------------------------------------------------------------ yazıcı
namespace {
constexpr int kTagIo = partag::kHdf5;
}

GlobalWriter::GlobalWriter(const std::string& path, const IoLayout& L, const WriterOptions& o) : path_(path), L_(L), o_(o) {
    if (L_.serial()) {
        K_ = 1;
        f_ = h5::File::create(path_);
        return;
    }
    const int P = L_.nRanks;
    void* mpiHandle = nullptr;
#ifdef OSCAR_WITH_MPI
    if (h5::File::parallelAvailable()) {
        const char* env = std::getenv("OSCAR_HDF5_MPIO");
        if (auto* mc = dynamic_cast<MpiComm*>(L_.comm))
            if (!(env && std::string(env) == "0")) mpiHandle = mc->nativeHandle();
    }
#endif
    mpio_ = mpiHandle != nullptr;
    K_ = o_.aggregators > 0 ? std::min(o_.aggregators, P) : std::min(P, mpio_ ? 64 : 8);
    // dosya oluşturma hatası tüm rank'larda aynı Error olmalı (toplu karar)
    std::string err;
    if (mpio_) {
        try {
            f_ = h5::File::createParallel(path_, mpiHandle);   // TOPLU
        } catch (const std::exception& e) {
            err = e.what();
        }
    } else if (L_.rank == 0) {
        try {
            h5::File f = h5::File::create(path_);
            f.close();
        } catch (const std::exception& e) {
            err = e.what();
        }
    }
    std::vector<double> bad = {err.empty() ? 0.0 : 1.0};
    L_.comm->allreduce(bad, ReduceOp::Max);
    if (bad[0] > 0.5) {
        std::vector<char> msg(err.begin(), err.end());
        L_.comm->broadcastVec(msg, 0);
        throw Error(std::string(msg.begin(), msg.end()));
    }
}

GlobalWriter::~GlobalWriter() {
    // close() çağrılmadıysa (istisna yolu) yalnız seride açık dosyayı bırak; toplu iletişim yapılmaz
    try {
        if (f_.isOpen()) f_.close();
    } catch (...) {
    }
}

std::string GlobalWriter::modeName() const {
    if (L_.serial()) return "seri";
    return mpio_ ? "MPI-IO toplu, " + std::to_string(K_) + " birleştirici" : std::to_string(K_) + " birleştirici sırayla";
}

int GlobalWriter::aggRank(int b) const { return int((long long)b * L_.nRanks / K_); }

int GlobalWriter::blockOf(std::int64_t n, std::int64_t gid) const {
    // blok b: [n b / K, n (b+1) / K)
    int b = int((gid * K_) / std::max<std::int64_t>(n, 1));
    while (b > 0 && gid < blockLo(n, b)) --b;
    while (b + 1 < K_ && gid >= blockLo(n, b + 1)) ++b;
    return b;
}

template <class Fn>
void GlobalWriter::inTurn(const Fn& fn) {
    if (L_.serial() || mpio_) {   // MPI-IO: fn TOPLU yazımlar yapar (birleştirici olmayan rank boş seçimle katılır)
        fn(f_);
        return;
    }
    // bir birleştiricinin yazma hatası diğerlerini engelde bekletmesin: hata saklanır, tur bitince toplu karar
    std::string err;
    for (int b = 0; b < K_; ++b) {
        if (L_.rank == aggRank(b) && err.empty()) {
            try {
                h5::File f = h5::File::openReadWrite(path_);
                fn(f);
                f.close();
            } catch (const std::exception& e) {
                err = e.what();
            }
        }
        L_.comm->barrier();
    }
    const int P = L_.nRanks;
    const long long first = L_.comm->allreduceMin(err.empty() ? (long long)P : (long long)L_.rank);
    if (first < P) {
        std::vector<char> msg(err.begin(), err.end());
        L_.comm->broadcastVec(msg, int(first));
        throw Error(std::string(msg.begin(), msg.end()));
    }
}

void GlobalWriter::createDatasets(const std::vector<std::pair<std::string, std::int64_t>>& dsets, h5::DType t, int ncomp) {
    if (L_.serial() || mpio_) {   // MPI-IO: tüm rank'lar aynı argümanlarla (TOPLU üstveri)
        for (const auto& d : dsets) f_.createDataset(d.first, t, d.second, ncomp, o_.compression);
        return;
    }
    std::string err;
    if (L_.rank == 0) {
        try {
            h5::File f = h5::File::openReadWrite(path_);
            for (const auto& d : dsets) f.createDataset(d.first, t, d.second, ncomp, o_.compression);
            f.close();
        } catch (const std::exception& e) {
            err = e.what();
        }
    }
    std::vector<double> bad = {err.empty() ? 0.0 : 1.0};
    L_.comm->allreduce(bad, ReduceOp::Max);
    if (bad[0] > 0.5) {
        std::vector<char> msg(err.begin(), err.end());
        L_.comm->broadcastVec(msg, 0);
        throw Error(std::string(msg.begin(), msg.end()));
    }
}

std::vector<char> GlobalWriter::redistribute(std::int64_t nGlobal, std::size_t rowBytes, const std::vector<std::int64_t>& gids,
                                             const char* data, bool allowDuplicates, int& myBlock) {
    const size_t rec = 8 + rowBytes;
    std::vector<std::vector<char>> out(static_cast<size_t>(K_));
    for (size_t i = 0; i < gids.size(); ++i) {
        const std::int64_t g = gids[i];
        if (g < 0 || g >= nGlobal) throw Error("GlobalWriter: global numara " + std::to_string(g) + " aralık dışı [0, " + std::to_string(nGlobal) + ")");
        std::vector<char>& o = out[size_t(blockOf(nGlobal, g))];
        const size_t pos = o.size();
        o.resize(pos + rec);
        std::memcpy(o.data() + pos, &g, 8);
        if (rowBytes) std::memcpy(o.data() + pos + 8, data + i * rowBytes, rowBytes);
    }
    myBlock = -1;
    std::vector<std::vector<char>> got;
    if (L_.serial()) {
        myBlock = 0;
        got.push_back(std::move(out[0]));
    } else {
        for (int b = 0; b < K_; ++b)
            if (aggRank(b) != L_.rank) L_.comm->send(aggRank(b), kTagIo, out[size_t(b)].data(), out[size_t(b)].size());
            else myBlock = b;
        if (myBlock >= 0)
            for (int r = 0; r < L_.nRanks; ++r) got.push_back(r == L_.rank ? std::move(out[size_t(myBlock)]) : L_.comm->recv(r, kTagIo));
    }
    if (myBlock < 0) return {};
    const std::int64_t lo = blockLo(nGlobal, myBlock), hi = blockLo(nGlobal, myBlock + 1);
    std::vector<char> blk(static_cast<size_t>(hi - lo) * rowBytes);
    std::vector<char> seen(static_cast<size_t>(hi - lo), 0);
    std::int64_t nSeen = 0;
    for (const auto& g : got) {
        if (g.size() % rec) throw Error("GlobalWriter: bozuk dağıtım iletisi");
        for (size_t p = 0; p < g.size(); p += rec) {
            std::int64_t gid;
            std::memcpy(&gid, g.data() + p, 8);
            const size_t k = size_t(gid - lo);
            if (gid < lo || gid >= hi) throw Error("GlobalWriter: blok dışı satır");
            if (seen[k]) {
                if (!allowDuplicates || std::memcmp(blk.data() + k * rowBytes, g.data() + p + 8, rowBytes) != 0)
                    throw Error("GlobalWriter: global satır " + std::to_string(gid) + " birden çok rank'tan farklı değerle geldi (yerleşim hatası)");
                continue;
            }
            seen[k] = 1;
            ++nSeen;
            if (rowBytes) std::memcpy(blk.data() + k * rowBytes, g.data() + p + 8, rowBytes);
        }
    }
    if (nSeen != hi - lo)
        throw Error("GlobalWriter: blok [" + std::to_string(lo) + ", " + std::to_string(hi) + ") içinde " +
                    std::to_string(hi - lo - nSeen) + " satır hiçbir rank'tan gelmedi (yerleşim hatası)");
    return blk;
}

std::uint64_t GlobalWriter::writeRows(const std::string& dset, h5::DType t, std::int64_t nGlobal, int ncomp,
                                      const std::vector<std::int64_t>& gids, const void* data, bool allowDuplicates) {
    const size_t rowBytes = h5::dtypeBytes(t) * size_t(std::max(1, ncomp));
    int myBlock = -1;
    std::string err;
    std::vector<char> blk;
    try {
        blk = redistribute(nGlobal, rowBytes, gids, static_cast<const char*>(data), allowDuplicates, myBlock);
    } catch (const std::exception& e) {
        err = e.what();
    }
    std::uint64_t h = 0;
    if (myBlock >= 0 && err.empty()) {
        const std::int64_t lo = blockLo(nGlobal, myBlock), hi = blockLo(nGlobal, myBlock + 1);
        for (std::int64_t g = lo; g < hi; ++g) h += rowHash(g, blk.data() + size_t(g - lo) * rowBytes, rowBytes);
    }
    if (!L_.serial()) {   // yerleşim hatası toplu karar: hiçbir rank yarıda kalmaz
        std::vector<double> bad = {err.empty() ? 0.0 : 1.0};
        L_.comm->allreduce(bad, ReduceOp::Max);
        if (bad[0] > 0.5) throw Error(err.empty() ? "GlobalWriter: başka bir rank'ta yerleşim hatası (" + dset + ")" : err);
    } else if (!err.empty()) {
        throw Error(err);
    }
    h = reduceHash(L_.comm, h);
    // veri kümesini rank 0 oluşturur (MPI-IO: hepsi), birleştiriciler sırayla (MPI-IO: birlikte) bloklarını yazar
    createDatasets({{dset, nGlobal}}, t, ncomp);
    inTurn([&](h5::File& f) {
        const std::int64_t lo = myBlock >= 0 ? blockLo(nGlobal, myBlock) : 0;
        const std::int64_t n = myBlock >= 0 ? blockLo(nGlobal, myBlock + 1) - lo : 0;
        if (mpio_) f.writeRowsCollective(dset, t, lo, n, ncomp, blk.data());
        else f.writeRows(dset, t, lo, n, ncomp, blk.data());
    });
    attr(dset, "oscar_checksum", hashHex(h));
    return h;
}

std::uint64_t GlobalWriter::writeVarRows(const std::string& dset, std::int64_t nGlobal, const std::vector<std::int64_t>& gids,
                                         const std::vector<std::int64_t>& off, const std::vector<std::int64_t>& vals) {
    // 1) satır uzunlukları sabit uzunluklu satır olarak dağıtılır; 2) değerler [gid][uzunluk][değerler] kayıtlarıyla
    const size_t n = gids.size();
    std::vector<std::vector<char>> out(static_cast<size_t>(K_));
    for (size_t i = 0; i < n; ++i) {
        const std::int64_t g = gids[i], len = off[i + 1] - off[i];
        if (g < 0 || g >= nGlobal) throw Error("GlobalWriter: global numara aralık dışı (" + dset + ")");
        std::vector<char>& o = out[size_t(blockOf(nGlobal, g))];
        const size_t pos = o.size();
        o.resize(pos + 16 + size_t(len) * 8);
        std::memcpy(o.data() + pos, &g, 8);
        std::memcpy(o.data() + pos + 8, &len, 8);
        if (len) std::memcpy(o.data() + pos + 16, vals.data() + off[i], size_t(len) * 8);
    }
    int myBlock = -1;
    std::vector<std::vector<char>> got;
    if (L_.serial()) {
        myBlock = 0;
        got.push_back(std::move(out[0]));
    } else {
        for (int b = 0; b < K_; ++b)
            if (aggRank(b) != L_.rank) L_.comm->send(aggRank(b), kTagIo, out[size_t(b)].data(), out[size_t(b)].size());
            else myBlock = b;
        if (myBlock >= 0)
            for (int r = 0; r < L_.nRanks; ++r) got.push_back(r == L_.rank ? std::move(out[size_t(myBlock)]) : L_.comm->recv(r, kTagIo));
    }
    std::vector<std::int64_t> bOff, bVals;   // blok ofsetleri (blok başına göreli) ve değerler
    std::uint64_t h = 0;
    std::int64_t lo = 0, hi = 0;
    std::string err;
    if (myBlock >= 0) {
        lo = blockLo(nGlobal, myBlock);
        hi = blockLo(nGlobal, myBlock + 1);
        std::vector<const char*> rowp(static_cast<size_t>(hi - lo), nullptr);
        std::vector<std::int64_t> rowLen(static_cast<size_t>(hi - lo), -1);
        for (const auto& g : got) {
            size_t p = 0;
            while (p + 16 <= g.size()) {
                std::int64_t gid, len;
                std::memcpy(&gid, g.data() + p, 8);
                std::memcpy(&len, g.data() + p + 8, 8);
                if (gid < lo || gid >= hi || len < 0 || p + 16 + size_t(len) * 8 > g.size()) {
                    err = "GlobalWriter: bozuk değişken satır iletisi (" + dset + ")";
                    break;
                }
                const size_t k = size_t(gid - lo);
                if (rowLen[k] >= 0) {
                    if (rowLen[k] != len || std::memcmp(rowp[k], g.data() + p + 16, size_t(len) * 8) != 0)
                        err = "GlobalWriter: değişken satır " + std::to_string(gid) + " birden çok rank'tan farklı geldi (" + dset + ")";
                } else {
                    rowLen[k] = len;
                    rowp[k] = g.data() + p + 16;
                }
                p += 16 + size_t(len) * 8;
            }
        }
        bOff.assign(static_cast<size_t>(hi - lo) + 1, 0);
        for (std::int64_t k = 0; k < hi - lo && err.empty(); ++k) {
            if (rowLen[size_t(k)] < 0) {
                err = "GlobalWriter: değişken satır " + std::to_string(lo + k) + " hiçbir rank'tan gelmedi (" + dset + ")";
                break;
            }
            bOff[size_t(k) + 1] = bOff[size_t(k)] + rowLen[size_t(k)];
        }
        if (err.empty()) {
            bVals.resize(static_cast<size_t>(bOff.back()));
            for (std::int64_t k = 0; k < hi - lo; ++k) {
                const size_t len = size_t(rowLen[size_t(k)]);
                if (len) std::memcpy(bVals.data() + bOff[size_t(k)], rowp[size_t(k)], len * 8);
                h += rowHash(lo + k, rowp[size_t(k)], len * 8);
            }
        }
    }
    // blok uzunlukları -> global taban (toplu); hata da aynı vektörde
    std::vector<double> lens(static_cast<size_t>(K_) + 1, 0.0);
    if (myBlock >= 0 && err.empty()) lens[size_t(myBlock)] = double(bVals.size());
    lens[size_t(K_)] = err.empty() ? 0.0 : 1.0;
    if (!L_.serial()) L_.comm->allreduce(lens, ReduceOp::Sum);
    if (lens[size_t(K_)] > 0.5) throw Error(err.empty() ? "GlobalWriter: başka bir rank'ta yerleşim hatası (" + dset + ")" : err);
    std::int64_t total = 0, base = 0;
    for (int b = 0; b < K_; ++b) {
        if (b == myBlock) base = total;
        total += std::int64_t(lens[size_t(b)]);
    }
    h = reduceHash(L_.comm, h);
    const std::string offName = dset + "_offsets";
    createDatasets({{offName, nGlobal + 1}, {dset, total}}, h5::DType::I64, 1);
    inTurn([&](h5::File& f) {
        std::vector<std::int64_t> go(bOff.size());
        for (size_t k = 0; k < bOff.size(); ++k) go[k] = bOff[k] + base;
        // son blok N. satırı (toplam) da yazar; diğerleri yalnız [lo, hi)
        const std::int64_t nw = myBlock < 0 ? 0 : ((hi == nGlobal) ? (hi - lo + 1) : (hi - lo));
        const std::int64_t nv = myBlock < 0 ? 0 : std::int64_t(bVals.size());
        if (mpio_) {
            f.writeRowsCollective(offName, h5::DType::I64, lo, nw, 1, go.data());
            f.writeRowsCollective(dset, h5::DType::I64, base, nv, 1, bVals.data());
        } else {
            f.writeRows(offName, h5::DType::I64, lo, nw, 1, go.data());
            f.writeRows(dset, h5::DType::I64, base, nv, 1, bVals.data());
        }
    });
    attr(dset, "oscar_checksum", hashHex(h));
    return h;
}

void GlobalWriter::attr(const std::string& obj, const std::string& name, const std::string& v) {
    if (L_.rank != 0) return;
    Pending p;
    p.kind = 0;
    p.obj = obj;
    p.name = name;
    p.s = v;
    pending_.push_back(std::move(p));
}
void GlobalWriter::attr(const std::string& obj, const std::string& name, std::int64_t v) {
    if (L_.rank != 0) return;
    Pending p;
    p.kind = 1;
    p.obj = obj;
    p.name = name;
    p.s = "";
    p.i = v;
    pending_.push_back(std::move(p));
}
void GlobalWriter::attr(const std::string& obj, const std::string& name, double v) {
    if (L_.rank != 0) return;
    Pending p;
    p.kind = 2;
    p.obj = obj;
    p.name = name;
    p.s = "";
    p.d = v;
    pending_.push_back(std::move(p));
}
void GlobalWriter::strings(const std::string& dset, const std::vector<std::string>& v) {
    if (L_.rank != 0) return;
    Pending p;
    p.kind = 3;
    p.obj = "";
    p.name = dset;
    p.s = "";
    p.list = v;
    pending_.push_back(std::move(p));
}

void GlobalWriter::close() {
    if (closed_) return;
    closed_ = true;
    std::string err;
    if (mpio_) {   // MPI-IO dosyası TOPLU kapatılır; üstveri ve dizgeler (değişken uzunluk) sonra rank 0'dan seri yazılır
        try {
            f_.close();
        } catch (const std::exception& e) {
            err = e.what();
        }
        std::vector<double> bad = {err.empty() ? 0.0 : 1.0};
        L_.comm->allreduce(bad, ReduceOp::Max);
        if (bad[0] > 0.5) throw Error(err.empty() ? "HDF5: başka bir rank'ta dosya kapatma hatası (" + path_ + ")" : err);
    }
    if (L_.rank == 0) {
        try {
            h5::File f;
            h5::File& use = L_.serial() ? f_ : (f = h5::File::openReadWrite(path_));
            for (const Pending& p : pending_) {
                if (p.kind == 3) {
                    use.writeStrings(p.name, p.list, o_.compression);
                    continue;
                }
                const size_t slash = p.obj.rfind('/');
                if (!use.exists(p.obj.empty() ? "/" : p.obj)) use.ensureGroup(p.obj);
                (void)slash;
                if (p.kind == 0) use.setAttr(p.obj, p.name, p.s);
                else if (p.kind == 1) use.setAttr(p.obj, p.name, p.i);
                else use.setAttr(p.obj, p.name, p.d);
            }
            use.close();
        } catch (const std::exception& e) {
            err = e.what();
        }
    }
    pending_.clear();
    if (!L_.serial()) {
        std::vector<double> bad = {err.empty() ? 0.0 : 1.0};
        L_.comm->allreduce(bad, ReduceOp::Max);
        if (bad[0] > 0.5) {
            std::vector<char> msg(err.begin(), err.end());
            L_.comm->broadcastVec(msg, 0);
            throw Error(std::string(msg.begin(), msg.end()));
        }
    } else if (!err.empty()) {
        throw Error(err);
    }
}

// ------------------------------------------------------------------------------------------------ okuyucu
GlobalReader::GlobalReader(const std::string& path, const IoLayout& L) : f_(h5::File::openReadOnly(path)), L_(L) {}

void GlobalReader::readRows(const std::string& dset, h5::DType t, int ncomp, const std::vector<std::int64_t>& gids,
                            void* out) const {
    const size_t rowBytes = h5::dtypeBytes(t) * size_t(std::max(1, ncomp));
    if (gids.empty()) return;
    const std::int64_t nRows = f_.rows(dset);
    if (f_.ncomp(dset) != std::max(1, ncomp))
        throw Error("HDF5: '" + f_.path() + ":" + dset + "' bileşen sayısı " + std::to_string(f_.ncomp(dset)) + ", beklenen " + std::to_string(ncomp));
    std::vector<size_t> ord(gids.size());
    std::iota(ord.begin(), ord.end(), size_t(0));
    std::sort(ord.begin(), ord.end(), [&](size_t a, size_t b) { return gids[a] < gids[b]; });
    if (gids[ord.front()] < 0 || gids[ord.back()] >= nRows)
        throw Error("HDF5: '" + f_.path() + ":" + dset + "' satır sayısı (" + std::to_string(nRows) + ") ağla uyuşmuyor");
    char* o = static_cast<char*>(out);
    // bitişik koşular: [a, b) sıralı gids dizisinde
    constexpr std::int64_t kMaxSpan = std::int64_t(1) << 20;
    std::vector<char> buf;
    size_t i = 0;
    while (i < ord.size()) {
        // pencere: ilk satırdan en çok kMaxSpan uzaklığa kadar
        const std::int64_t g0 = gids[ord[i]];
        size_t j = i;
        std::int64_t needed = 0, prev = -1;
        while (j < ord.size() && gids[ord[j]] - g0 < kMaxSpan) {
            if (gids[ord[j]] != prev) ++needed;
            prev = gids[ord[j]];
            ++j;
        }
        const std::int64_t g1 = gids[ord[j - 1]] + 1, span = g1 - g0;
        if (needed * 4 >= span) {   // yoğun: tek bitişik okuma
            buf.resize(static_cast<size_t>(span) * rowBytes);
            f_.readRows(dset, t, g0, span, ncomp, buf.data());
            for (size_t k = i; k < j; ++k)
                std::memcpy(o + ord[k] * rowBytes, buf.data() + size_t(gids[ord[k]] - g0) * rowBytes, rowBytes);
        } else {   // seyrek: koşu başına okuma
            size_t a = i;
            while (a < j) {
                size_t b = a + 1;
                while (b < j && gids[ord[b]] <= gids[ord[b - 1]] + 1) ++b;
                const std::int64_t r0 = gids[ord[a]], rn = gids[ord[b - 1]] - r0 + 1;
                buf.resize(static_cast<size_t>(rn) * rowBytes);
                f_.readRows(dset, t, r0, rn, ncomp, buf.data());
                for (size_t k = a; k < b; ++k)
                    std::memcpy(o + ord[k] * rowBytes, buf.data() + size_t(gids[ord[k]] - r0) * rowBytes, rowBytes);
                a = b;
            }
        }
        i = j;
    }
}

std::string GlobalReader::expectedHash(const std::string& dset) const {
    return f_.hasAttr(dset, "oscar_checksum") ? f_.attrString(dset, "oscar_checksum") : "";
}

}  // namespace oscar
