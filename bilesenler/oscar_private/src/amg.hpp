// OSCAR Private — basınç denklemi için cebirsel çok-ağlı (GAMG) önkoşullu esnek eşlenik gradyan.
// İkili (pairwise) kümeleme, Galerkin kaba matrisler, simetrik Gauss–Seidel düzleştirici, düzeltme ölçekleme.
// Kümeleme deseni ilk çözümde kurulur, sonraki çözümlerde yalnız katsayılar güncellenir.
//
// İP-8a — paralel GAMG (A.parallel() ise; seri kullanım bit düzeyinde değişmez):
//  * Kümeleme rank içinde kalır (arayüzü aşmaz). İşlemci arayüzleri her seviyede kabalaşır: ince arayüz yüzü
//    (yerel küme, komşu küme) çiftine eşlenir; çiftler iki tarafta aynı kanonik sırada (düşük rank'ın kümesi
//    önce) dizilir; kaba arayüz katsayısı = ince katsayıların toplamı (Galerkin).
//  * Seviye sayısı tüm rank'larda aynıdır (durma ölçütü global hücre sayısıyla).
//  * Düzleştirici: rank içinde simetrik GS, rank'lar arası Jacobi (arayüz değerleri tarama başında halo ile).
//  * İşlemci kümelemesi: global hücre sayısı kGatherMax'ı (varsayılan 4000; OSCAR_AMG_GATHER ile değişir) geçmeyen
//    ilk seviyede (ya da kabalaşma durursa son dağıtık seviyede) matris rank 0'da toplanır. Rank 0 bu seviyeden
//    aşağısı için seri bir GAMG hiyerarşisi kurar (kümeleme artık rank sınırı tanımaz) ve en kaba seviyeyi
//    (<= 120 hücre) yoğun LU ile çözer. V-döngüsünde: kalıntı rank 0'a toplanır, seri alt V-döngüsü koşulur,
//    düzeltme dilimleri rank'lara geri dağıtılır. Böylece kaba seviyelerde rank'lar arası Jacobi bağlaşımı ve
//    gecikme baskın iletişim ortadan kalkar.
//  * Dış yineleme (esnek CG) global indirgemelerle; tüm indirgemeler Comm::allreduceSum (deterministik).
//  * Etiketler: 7211 (V-döngüsü halo), 7212 (kurulum), 7213 (en kaba seviye dağıtımı).
#pragma once

#include <memory>
#include <vector>

#include "linsolve.hpp"

namespace oscar {

class Gamg {
public:
    SolveStats solve(const LduMatrix& A, std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c);
    int nLevels() const { return int(levels_.size()); }
    // son dağıtık seviyenin global boyutu (paralelde rank 0'a toplanan seviye; seride en kaba seviye)
    label coarsestSize() const { return nCoarsestGlobal_; }
    // rank 0'daki seri alt hiyerarşinin seviye sayısı (yalnız rank 0'da anlamlı; seride 0)
    int nTailLevels() const { return tail_ ? tail_->nLevels() : 0; }
    static constexpr label kGatherMaxDefault = 4000;

    static constexpr int kTagHalo = 7211, kTagSetup = 7212, kTagCoarse = 7213;

private:
    struct Csr {
        label n = 0;
        std::vector<label> start, col;
        std::vector<scalar> val, diag;
        void mul(const std::vector<scalar>& x, std::vector<scalar>& y) const;
    };
    struct Iface {                      // bir seviyede bir komşu rank ile arayüz
        int nbr = -1;
        std::vector<label> faceCells;   // yüz k -> bu seviyedeki yerel hücre
        std::vector<label> nbrCells;    // yüz k -> komşu rank'taki karşı hücre (o seviyede)
        std::vector<scalar> coeffs;     // A(faceCells[k], karşı hücre)
        std::vector<label> coarseFace;  // yüz k -> sonraki seviyedeki arayüz yüzü
    };
    struct Level {
        Csr A;
        std::vector<label> agg;        // ince hücre -> kaba hücre (sonraki seviye)
        std::vector<label> coarseIdx;  // ince CSR girdisi -> kaba CSR girdisi (-1: kaba köşegen)
        std::vector<Iface> ifs;        // yalnız paralel
    };
    void build(const LduMatrix& A);
    void updateValues(const LduMatrix& A);
    void galerkin(size_t l);
    // b: paralel düzleştirici arayüz hücrelerinde b'yi geçici olarak değiştirir, çıkışta bit düzeyinde geri yükler
    void vcycle(size_t l, std::vector<scalar>& b, std::vector<scalar>& x);
    void smooth(size_t l, std::vector<scalar>& b, std::vector<scalar>& x, bool forward, int sweeps,
                bool xIsZero);
    void factorCoarsest();
    void solveCoarsest(const std::vector<scalar>& b, std::vector<scalar>& x);
    // paralel yardımcılar
    label globalCount(label n) const;
    void haloSend(size_t l, const std::vector<scalar>& x) const;
    void haloRecv(size_t l, std::vector<std::vector<scalar>>& nb) const;
    void mulFull(size_t l, const std::vector<scalar>& x, std::vector<scalar>& y) const;   // CSR + arayüz
    void buildCoarseIfaces(size_t l);
    void setupGather();
    void gatherValues();
    void gatherSolve(const std::vector<scalar>& b, std::vector<scalar>& x);
    bool distributed() const;

    std::vector<Level> levels_;
    std::vector<label> posUpper_, posLower_;   // LDU yüz -> seviye-0 CSR girdisi
    size_t nFacesBuilt_ = 0;
    label nBuilt_ = -1;
    std::vector<size_t> ifSizesBuilt_;
    Comm* comm_ = nullptr;
    Comm* commBuilt_ = nullptr;
    std::vector<scalar> lu_;    // en kaba seviyede yoğun LU (yalnız seri / alt hiyerarşi)
    std::vector<label> piv_;
    label nCoarsestGlobal_ = 0;
    // işlemci kümelemesi (paralel): son dağıtık seviye rank 0'da LDU matrise toplanır
    std::vector<label> gatherOffsets_;   // rank r'nin ilk global satırı (size+1; tüm rank'larda)
    std::vector<label> packKind_;        // paket girdisi -> 0 köşegen, 1 üst, 2 alt (yalnız rank 0)
    std::vector<label> packIdx_;         // paket girdisi -> hücre / yüz indisi (yalnız rank 0)
    std::vector<label> tailLo_, tailUp_;
    LduAddr tailAddr_;
    std::unique_ptr<LduMatrix> tailA_;
    std::unique_ptr<Gamg> tail_;
    bool tailNeedsBuild_ = false;
    // çalışma dizileri
    std::vector<std::vector<scalar>> r_, e_, bc_, xc_, Ae_;
    std::vector<scalar> saved_;
    mutable std::vector<std::vector<scalar>> nb_;
};

}  // namespace oscar
