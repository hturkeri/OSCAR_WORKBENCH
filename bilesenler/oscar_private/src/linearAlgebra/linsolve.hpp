// OSCAR Private — LDU (alt-köşegen-üst) seyrek matris ve Krylov çözücüler (özgün uygulama).
// Matris: A x = b ; köşegen diag[c]; iç yüz f için upper[f] = A(owner, neighbour), lower[f] = A(neighbour, owner).
//
// İP-8a — dağıtık lineer cebir (alan ayrıştırma):
//  * Seri kullanım DEĞİŞMEZ: setComm() çağrılmamış (comm()==nullptr) bir matris eskisiyle bit düzeyinde aynı
//    sonucu verir (yerel aritmetik aynı sırada yapılır; yalnız indirgemelerin ardına allreduce eklenir).
//  * Paralel kullanım: her rank kendi alt ağının LduMatrix'ini kurar, işlemci yamaları için 'interfaces'
//    doldurur ve setComm(&comm) çağırır. Bundan sonra Amul/residual/normFactor/solve TOPLU işlemlerdir
//    (tüm rank'lar aynı sırada çağırmalı). Global indirgemeler Comm::allreduceSum ile (binomial ağaç, İP-8k1;
//    deterministik) yapılır; sonuç rank sayısı ve thread zamanlamasından bağımsız olarak tekrarlanabilir.
//  * Arayüz katsayısı sözleşmesi: interfaces[i].coeffs[k] = A(faceCells[k], karşı hücre) — MATRİS GİRDİSİ
//    (iç yüzlerdeki upper/lower ile aynı işaret; Laplace için negatif). Amul: y[c] += coeffs[k] * x_komşu.
//  * Önkoşullama: rank içinde DIC/DILU/GS, rank'lar arası blok-Jacobi (arayüz terimleri önkoşulda yok sayılır;
//    GS/GAMG düzleştiricisinde arayüz değerleri tarama başında halo ile alınır, tarama boyunca sabit).
#pragma once

#include <string>
#include <vector>

#include "core/core.hpp"

namespace oscar {

class Comm;
class ThreadPool;
struct ProcPatch;

struct LduAddr {
    const std::vector<label>* lo = nullptr;   // owner (iç yüzler)
    const std::vector<label>* up = nullptr;   // neighbour
    label nCells = 0;
};

struct SolverControls {
    std::string method = "auto";      // PCG | PBiCGStab | GaussSeidel | auto
    scalar tolerance = 1e-8;
    scalar relTol = 0.05;
    int maxIter = 1000;
};

struct SolveStats {
    scalar initialResidual = 0, finalResidual = 0;
    int iterations = 0;
};

// İşlemci (rank'lar arası) arayüzü: bir komşu rank ile paylaşılan yüzler.
// Yüz sırası iki tarafta AYNI olmalıdır (İP-8p ProcPatch sözleşmesi: global yüz numarası artan).
// Aynı komşuya birden çok arayüz varsa iki taraftaki sıraları da aynı olmalıdır.
struct LduInterface {
    int nbrRank = -1;
    std::vector<label> faceCells;   // arayüz yüzü k -> yerel hücre
    std::vector<scalar> coeffs;     // arayüz yüzü k -> A(faceCells[k], komşu rank'taki karşı hücre)
};

// İP-8p ProcPatch listesinden arayüz iskeleti (katsayılar 0; çağıran doldurur)
std::vector<LduInterface> makeInterfaces(const std::vector<ProcPatch>& procPatches);

class LduMatrix {
public:
    explicit LduMatrix(const LduAddr& a);
    std::vector<scalar> diag, upper, lower;
    bool symmetric = false;   // lower == upper (çözücü seçimi için) — paralelde TÜM rank'larda aynı olmalı
    std::vector<LduInterface> interfaces;   // yalnız paralel (setComm sonrası) kullanılır
    const LduAddr& addr() const { return a_; }
    label n() const { return a_.nCells; }

    // Paralel kip: comm != nullptr. nullptr -> seri (varsayılan). tag: halo iletileri için (>= 0).
    static constexpr int kDefaultHaloTag = 7201;
    void setComm(Comm* comm, int haloTag = kDefaultHaloTag) { comm_ = comm; haloTag_ = haloTag; }
    Comm* comm() const { return comm_; }
    bool parallel() const { return comm_ != nullptr; }
    int haloTag() const { return haloTag_; }

    // İP-8t: iş parçacığı havuzu (nullptr / tek iş parçacığı: seri). Sonuç havuzdan bağımsız BİT AYNIDIR: Amul hücre başına
    // yüzleri artan sırada toplar (seri yüz döngüsünün her hücredeki toplama sırasının aynısı).
    void setPool(ThreadPool* pool) { pool_ = pool; }
    ThreadPool* pool() const { return pool_; }

    void zero();   // arayüz katsayılarını da sıfırlar
    // y = A x (paralelde arayüz terimleri dahil; toplu)
    void Amul(const std::vector<scalar>& x, std::vector<scalar>& y) const;
    // r = b - A x
    void residual(const std::vector<scalar>& x, const std::vector<scalar>& b, std::vector<scalar>& r) const;
    // OpenFOAM tarzı normalleştirilmiş kalıntı için normalleştirme çarpanı (paralelde global)
    scalar normFactor(const std::vector<scalar>& x, const std::vector<scalar>& b) const;
    // Komşu katsayıları toplamı (H operatörü için): out[c] = Σ_N a_cN x_N — YALNIZ yerel iç yüzler
    void offDiagMul(const std::vector<scalar>& x, std::vector<scalar>& out) const;
    // Arayüz katkısı: y[c] += Σ_k coeffs[k] * x_komşu (halo değişimi içerir; toplu). Seride işlem yapmaz.
    void interfaceMul(const std::vector<scalar>& x, std::vector<scalar>& y) const;
    // Komşu değerlerini al: nbr[i][k] = komşu rank'taki karşı hücrenin x değeri (toplu)
    void exchangeInterfaces(const std::vector<scalar>& x, std::vector<std::vector<scalar>>& nbr) const;

    // global indirgemeler (seride yerel değer; paralelde binomial ağaç allreduce, İP-8k1)
    scalar gSum(scalar localValue) const;
    void gSum(std::vector<scalar>& localValues) const;

    SolveStats solve(std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c) const;

private:
    SolveStats pcg(std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c) const;
    SolveStats bicgstab(std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c) const;
    SolveStats gaussSeidel(std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c) const;
    void dicFactor(std::vector<scalar>& rD) const;
    void dicPrecond(const std::vector<scalar>& rD, const std::vector<scalar>& r, std::vector<scalar>& w) const;
    void diluFactor(std::vector<scalar>& rD) const;
    void diluPrecond(const std::vector<scalar>& rD, const std::vector<scalar>& r, std::vector<scalar>& w) const;
    // normFactor + residual + ilk kalıntı normu birleşik (Krylov/GS başlangıcı; bkz. linsolve.cpp)
    scalar startResidual(const std::vector<scalar>& x, const std::vector<scalar>& b, std::vector<scalar>& r,
                         scalar& res0) const;
    void sendInterfaces(const std::vector<scalar>& x) const;
    void recvAddInterfaces(std::vector<scalar>& y) const;
    const std::vector<label>& gatherAddr() const;   // hücre -> (yüz<<1 | komşu mu) CSR, yüz artan (tembel kurulur)
    LduAddr a_;
    Comm* comm_ = nullptr;
    ThreadPool* pool_ = nullptr;
    mutable std::vector<label> gStart_, gFace_;    // gatherAddr önbelleği
    mutable const std::vector<label>* gFor_ = nullptr;
    mutable size_t gForN_ = 0;
    int haloTag_ = kDefaultHaloTag;
    mutable std::vector<scalar> sendBuf_;   // halo gönderim tamponu (yeniden kullanılır)
    mutable std::vector<scalar> recvBuf_;   // halo alım tamponu (yeniden kullanılır)
    mutable std::vector<scalar> redBuf_;    // birleşik indirgeme tamponu (<= 3 skaler; yeniden kullanılır)
};

}  // namespace oscar
