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
//
// İP-8a2 — 400–500 rank ölçeklemesi (varsayılanlarla P < 251'de sonuç bit düzeyinde değişmez):
//  * Toplama eşiği: max(4000, 16·P) global hücre (OSCAR_AMG_GATHER verilirse o sürer, alt sınır 120). Toplama
//    Comm::gatherVec (binomial ağaç), düzeltmenin geri dağıtımı aynı ağaçla dilimli saçma (scatter): her düğüm
//    yalnız alt ağacının dilimini alır ve çocuklarına iletir (rank 0'dan P-1 ayrı gönderim yerine log2 P derinlik).
//  * GamgOptions::quadAggregation (numerics.amg_aggregation: "quad"): her seviyede ikili eşleme iki kez uygulanır
//    (ikinci eşleme ilk eşlemenin Galerkin kaba matrisinin bağ güçleriyle; küme ≈ 4 hücre). Seviye sayısı ~yarıya,
//    operatör karmaşıklığı ~1.33. Varsayılan "pair" (eski davranış, bit uyumlu).
//  * GamgOptions::coarseScaling = false (numerics.amg_coarse_scaling: false): YALNIZ paralelde, seviye 0 dışındaki
//    ve global boyutu rank başına ortalama kScaleCutPerRank (1000; OSCAR_AMG_SCALE_CUT) hücrenin altında kalan
//    dağıtık seviyelerde düzeltme ölçeklemesi kapatılır (α = 1): o seviyede 1 allreduce + 1 halo (A·e) kalkar.
//  * Seçenekler: setOptions() ile açıkça; verilmemişse süreç varsayılanları (setProcessDefaults — CaseSpec::load
//    vaka anahtarlarından ayarlar). Seçenekler tüm rank'larda aynı olmalıdır (vaka dosyası ortak).
//  * OSCAR_AMG_PROFILE=1: rank 0 seviye başına global hücre sayısı, dışlayıcı süre ve iletişim (halo + indirgeme)
//    süresini, toplama/rank 0 kuyruk/saçma sürelerini Gamg yok edilirken stderr'e yazar (=2: her çözümden sonra da).
//    Süreler rank 0'ın duvar saatidir (iletişim süresi = bekleme dahil).
#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

#include "linearAlgebra/linsolve.hpp"

namespace oscar {

// İP-8a2: GAMG seçenekleri (vaka: numerics.amg_aggregation, numerics.amg_coarse_scaling)
struct GamgOptions {
    bool quadAggregation = false;   // false: ikili (pair, varsayılan) | true: dörtlü (iki kez ikili eşleme)
    bool coarseScaling = true;      // false: paralelde kaba seviyelerde düzeltme ölçeklemesi yok (α = 1)
    // İP-8t: false: Gauss-Seidel doğal sırada (varsayılan; iş parçacıklı sürümü dalga cepheli, bit aynı) |
    // true: çok renkli Gauss-Seidel (açgözlü boyama; aynı renkteki satırlar bağımsız -> iş parçacığıyla iyi ölçeklenir;
    // sonuç iş parçacığı sayısından bağımsızdır ama doğal sıralı GS'den farklıdır)
    bool multicolor = false;
};

class Gamg {
public:
    // açık seçenekler (süreç varsayılanlarını geçersiz kılar); kümeleme kipi değişirse sonraki çözüm yeniden kurar
    void setOptions(const GamgOptions& o);
    // süreç varsayılanları (setOptions çağrılmamış tüm Gamg nesneleri; iş parçacığı güvenli)
    static void setProcessDefaults(const GamgOptions& o);
    static GamgOptions processDefaults();
    // paralel toplama eşiği: OSCAR_AMG_GATHER (>= 120) ya da max(kGatherMaxDefault, kGatherPerRank·P)
    static label gatherThreshold(int nRanks);
    static constexpr label kGatherPerRank = 16;
    static constexpr label kScaleCutPerRank = 1000;
    // yerel hiyerarşi istatistikleri (bu rank; rank 0'da seri alt hiyerarşi dahil değil / dahil)
    // operatör karmaşıklığı: Σ_l (n_l + nnz_l) / (n_0 + nnz_0), dağıtık seviyeler, yerel
    double operatorComplexity() const;
    // GAMG'nin bu rank'taki yaklaşık bellek kullanımı [bayt] (seviyeler + arayüzler + çalışma dizileri + rank 0 kuyruğu)
    std::size_t memoryBytes() const;
    // seviye l'nin global hücre sayısı (paralelde kurulumda indirgenir; seride yerel)
    label levelGlobalSize(size_t l) const { return l < gN_.size() ? gN_[l] : 0; }
    // bu kurulumda düzeltme ölçeklemesi kapatılan seviye sayısı (paralel, coarseScaling=false)
    int nUnscaledLevels() const;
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
        std::vector<label> start;
        std::vector<std::int32_t> col;   // sütun indisi 32 bit: düzleştirici/çarpımda bellek trafiği ~%25 az (n < 2^31)
        std::vector<scalar> val, diag;
        void mul(const std::vector<scalar>& x, std::vector<scalar>& y, ThreadPool* pool = nullptr) const;
    };
    // İP-8t: Gauss-Seidel taramasının dalga cephesi (seviye) çizelgesi. Satır i, taramada kendinden önce güncellenen
    // komşularının (ileri: j < i, geri: j > i) en büyük dalgasından bir sonraki dalgadadır. Aynı dalgadaki satırlar
    // birbirine bağlı olmadığından paralel güncellenir ve her satır seri taramadaki AYNI değerleri görür -> sonuç seri
    // Gauss-Seidel ile bit düzeyinde aynıdır (iş parçacığı sayısından bağımsız).
    struct Waves {
        bool built = false;
        bool parallel = false;          // dalgalar ortalama yeterince genişse paralel taranır
        std::vector<label> start;       // dalga w -> order[start[w] .. start[w+1])
        std::vector<label> order;       // dalga sırasına dizilmiş satırlar (dalga içinde artan)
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
        Waves waves[2];                // [0] ileri, [1] geri tarama (İP-8t; havuz varken tembel kurulur)
        std::vector<label> childStart, child;   // kaba hücre -> ince hücreler (artan; İP-8t kısıtlama toplaması)
        Waves colors;                  // çok renkli GS: renk -> satırlar (opts_.multicolor; tembel kurulur)
    };
    void buildColors(const Csr& A, Waves& w) const;
    void buildWaves(const Csr& A, bool forward, Waves& w) const;
    void buildChildren(Level& L, label nCoarse) const;
    void sweep(const Level& L, const std::vector<scalar>& b, std::vector<scalar>& x, bool forward);
    void build(const LduMatrix& A);
    SolveStats solveCycles(const LduMatrix& A, std::vector<scalar>& x, const std::vector<scalar>& b,
                           const SolverControls& c);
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
    bool scaleLevel(size_t l) const;   // seviye l'de düzeltme ölçeklemesi yapılır mı
    struct Profile;                    // OSCAR_AMG_PROFILE (yalnız rank 0 / seri)
    struct ProfileDeleter { void operator()(Profile* p) const; };

    std::vector<Level> levels_;
    std::vector<label> posUpper_, posLower_;   // LDU yüz -> seviye-0 CSR girdisi
    size_t nFacesBuilt_ = 0;
    label nBuilt_ = -1;
    std::vector<size_t> ifSizesBuilt_;
    Comm* comm_ = nullptr;
    Comm* commBuilt_ = nullptr;
    ThreadPool* pool_ = nullptr;   // İP-8t: solve() başında A.pool()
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
    // İP-8a2
    GamgOptions opts_;              // etkin seçenekler (solve başında belirlenir)
    bool optsExplicit_ = false;
    bool quadBuilt_ = false;        // kurulan hiyerarşinin kümeleme kipi
    std::vector<label> gN_;         // seviye -> global hücre sayısı
    label scaleCut_ = 0;            // global boyut bu değerin altındaysa (l >= 1) ölçekleme yok; 0: hep ölçekle
    std::unique_ptr<Profile, ProfileDeleter> prof_;
};

}  // namespace oscar
