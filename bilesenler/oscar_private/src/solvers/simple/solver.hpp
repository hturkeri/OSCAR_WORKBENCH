// OSCAR Private — basınç tabanlı, eş-konumlu (collocated) SIMPLE çözücü: sıkıştırılamaz, sürekli rejim, laminer
// akış + enerji denklemi (ya da yalnız ısı iletimi). Rhie–Chow uyumlu basınç–hız eşlemesi, aşırı gevşetilmiş
// non-ortogonal düzeltme, ertelenmiş düzeltmeli ikinci mertebe taşınım.
#pragma once

#include <chrono>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "linearAlgebra/amg.hpp"
#include "io/case/case.hpp"
#include "discretisation/fields/CellField.hpp"
#include "linearAlgebra/linsolve.hpp"
#include "mesh/mesh.hpp"
#include "mesh/CellFaceAddressing.hpp"
#include "models/turbulence/TurbulenceModel.hpp"

namespace oscar {

class ParContext;   // parctx.hpp (İP-8b1): paralel bağlam; nullptr = seri
class ThreadPool;   // core/ThreadPool.hpp (İP-8t): hücre/yüz döngüleri ve doğrusal çözücüler için iş parçacığı havuzu

struct Residuals {
    scalar U[3] = {0, 0, 0}, p = 0, T = 0, cont = 0, k = 0, omega = 0;
    int pIters = 0;
};

struct PatchReport {
    std::string name, type;
    label nFaces = 0;
    scalar area = 0, massFlow = 0, pAvg = 0, TAvgArea = 0, TAvgMass = 0, heatRate = 0;
    Vec3 force, Uavg;
    Vec3 forcePressure, forceViscous;   // force'un basınç ve viskoz parçaları (İP-F2 kuvvet raporu)
    scalar yPlusAvg = 0, yPlusMax = 0;
};

// İP-8b1: GatheredTag kurucusu ve adoptState için tüm çözüm alanlarının taşıyıcısı (global hücre/yüz sırasıyla)
struct SolverState {
    std::vector<Vec3> U, Ub;
    std::vector<scalar> p, T, pb, Tb, qWall, phi;
    std::vector<scalar> k, omega, mut, yWall, kb, omegab, mutb, yPlusb;
    Residuals res;
    int iterations = 0;
    bool converged = false;
    std::vector<std::string> history;
};

class Solver {
public:
    // par == nullptr: seri (davranış İP-8b1 öncesiyle bit aynı). par != nullptr: mesh, par->mesh() (yerel alt ağ)
    // OLMALIDIR; fiziksel sınır döngüleri [nI, nPhys_) aralığındadır, işlemci yüzleri [nPhys_, nF) ayrı ele alınır.
    // Paralel kurucu TOPLUDUR (tüm rank'lar aynı sırada çağırır).
    Solver(const Mesh& mesh, CaseSpec& cs, ParContext* par = nullptr);
    // Masaüstü --np kipi: rank 0'da GLOBAL ağ üzerinde, çözmeyen "birleştirilmiş" çözücü (yalnız çıktı/rapor için).
    // Kurulum seri kurucu ile aynıdır ama türbülans duvar mesafesi hesaplanmaz; alanlar adoptState ile gelir.
    struct GatheredTag {};
    Solver(const Mesh& globalMesh, CaseSpec& cs, GatheredTag);
    // Birleştirilmiş (global sıralı) alanları devralır; boyutlar global ağla uyuşmalıdır (Error).
    void adoptState(SolverState&& st);
    bool gathered() const { return gathered_; }
    ParContext* parContext() const { return par_; }
    // İP-8t: iş parçacığı havuzu (sahibi çağıran; çözücüden uzun yaşamalı). nullptr: seri. Sonuçlar havuzun iş parçacığı
    // sayısından bağımsız olarak bit düzeyinde aynıdır (forRange sözleşmesi + dalga cepheli Gauss-Seidel).
    void setThreadPool(ThreadPool* pool);
    void resolveNonOrthCorrectors();   // numerics.non_orth_correctors = auto -> 0 / 1 (kurulumda)
    // döner: 0 yakınsadı, 1 iterasyon sınırı, 2 durduruldu
    int run(const std::function<bool()>& stopRequested);
    // İP-F2: her tamamlanan iterasyonun sonunda (sınır değerleri güncel) çağrılır; boşsa davranış değişmez
    std::function<void(int)> onIteration;

    // reports(): YEREL-KISMİ (rank'ın kendi yüzleri; bkz. solver_reports.cpp); globalReports(): TOPLU, global değerler
    std::vector<PatchReport> reports() const;
    std::vector<PatchReport> globalReports() const;
    const Residuals& lastResiduals() const { return res_; }
    int iterationsDone() const { return iter_; }
    bool converged() const { return converged_; }
    const std::vector<std::string>& history() const { return history_; }

    // alanlar (çıktı yazıcıları için)
    const Mesh& mesh() const { return m_; }
    // hız alanı (hücre + sınır değerleri + adla seçilen sınır koşulları); U ve Ub geçiş takma adları
    CellField<Vec3> UField{"U"};
    std::vector<Vec3>& U = UField.internal();
    // basınç alanı (gösterge basıncı [Pa]); p ve pb geçiş takma adları
    CellField<scalar> PField{"p"};
    std::vector<scalar>& p = PField.internal();
    // Faz 0 madde 8 (strangler): sıcaklık ilk CellField'dir (hücre + sınır değerleri + adla seçilen sınır koşulları).
    // T ve Tb, eski kodun değişmeden çalışması için TField'in dizilerine geçiş takma adlarıdır.
    CellField<scalar> TField{"T"};
    std::vector<scalar>& T = TField.internal();
    std::vector<Vec3>& Ub = UField.boundary();   // sınır yüz değerleri (f - nInternal)
    std::vector<scalar>& pb = PField.boundary();
    std::vector<scalar>& Tb = TField.boundary();
    std::vector<scalar>& qWall = TField.boundaryFlux();   // sınır yüzünden akışkana ısı akısı [W/m²]
    std::vector<scalar> phi;       // kütle akısı [kg/s] (tüm yüzler)
    std::vector<scalar> divPhiCell() const;
    // türbülans (k-ω SST): hücre ve sınır yüz değerleri; mut = ρ ν_t
    // k ve ω alanları (değerler + adla seçilen sınır koşulları); k, omega, kb, omegab geçiş takma adları
    CellField<scalar> KField{"k"}, OmegaField{"omega"};
    std::vector<scalar>& k = KField.internal();
    std::vector<scalar>& omega = OmegaField.internal();
    std::vector<scalar> mut, yWall;
    std::vector<scalar>& kb = KField.boundary();
    std::vector<scalar>& omegab = OmegaField.boundary();
    std::vector<scalar> mutb, yPlusb;
    bool turbulent() const { return cs_.turb.on(); }
    // İP-8b4 test kancaları (yalnız test sürücüleri). turbulenceStepForTest: mut halo önbelleğini tazeler ve
    // turbulenceCorrect'i bir kez koşar (paralelde TOPLU). onParCheck: türbülans PARCHECK noktalarında (ad, hücre alanı)
    // ile çağrılır (tüm rank'larda aynı sırada; boşsa çağrılmaz). testCorruptProcKernel != 0: işlemci yüzü enterpolasyonu
    // ve akı yönü kanonik olmayan (yerel) yönde alınır — yalnız bozma testi içindir.
    void turbulenceStepForTest();
    std::function<void(const std::string&, const std::vector<scalar>&)> onParCheck;
    static int testCorruptProcKernel;

    // ---- Model API. Bu bölümden sonrası çözücünün iç durumu ve altyapısıdır; modeller (turbulence/<model>/ ve sınır
    // koşulları) bunlara erişir. Strangler geçişi boyunca açık bırakılır; alanlar ve altyapı ayrı sınıflara taşındıkça
    // daraltılacaktır. Model dışı kod bu bölümü kullanmamalıdır.
    void initFields();
    void updateBoundaryValues();
    void computeInletFluxes();
    // gradyanlar
    void buildLsq();
    void gradScalar(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const;
    void gradGauss(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const;
    void limit(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const;
    // denklemler
    void momentumPredictor();
    void pressureCorrector();
    std::vector<Vec3> skewCorrection() const;   // İP-3z2: sınırlı (HbyA)_f çarpıklık düzeltmesi (iç yüzler)
    void energyEquation();
    TransportBcContext<scalar> temperatureBcContext() const;   // sıcaklık sınır koşullarının okuduğu bağlam
    TransportBcContext<Vec3> velocityBcContext() const;        // hız sınır koşullarının okuduğu bağlam
    TransportBcContext<scalar> pressureBcContext() const;      // basınç sınır koşullarının okuduğu bağlam
    // sınır yüzü bf'nin basıncı sabit mi (yamasının basınç sınır koşulu fixesValue)
    bool pressureFixed(size_t bf) const { return PField.boundaryCondition(size_t(faceBc_[bf])).fixesValue(); }
    // türbülans (turbulence.cpp)
    void initTurbulence();
    void computeWallDistance();
    void updateTurbulenceBoundary();
    void turbulenceCorrect();
    std::unique_ptr<TurbulenceModel> turbModel_;   // adla seçilen model (physics.turbulence); laminerde boş
    // k / ω bağlamı: field = KField ya da OmegaField, gamma = yüz yayınım katsayısı, giriş / geri akış değerleri
    TransportBcContext<scalar> turbulenceBcContext(const CellField<scalar>& field, const std::vector<scalar>* gamma,
                                                   const std::vector<scalar>& inletVal,
                                                   const std::vector<scalar>& backVal) const;
    // Skaler türbülans denklemi (k, ω, ε, ...): taşınım + yayınım (gamma) + kaynak (su açık, sp örtük batak), sabit hücreler
    // (fixedCell/fixedVal), giriş / geri akış değerleri, gevşetme. halo: alanın işlemci yüzü değerleri (paralelde çağrıdan
    // ÖNCE güncel olmalı; seride kullanılmaz).
    void solveTurbScalar(CellField<scalar>& field, const std::vector<scalar>& gamma,
                         std::vector<scalar>& su, std::vector<scalar>& sp, const std::vector<char>& fixedCell,
                         const std::vector<scalar>& fixedVal, const std::vector<scalar>& inletVal,
                         const std::vector<scalar>& backVal, scalar& residual, const std::vector<scalar>& halo);
    scalar mutFace(label f) const {
        return turbulent() ? m_.w[f] * mut[m_.owner[f]] + (1 - m_.w[f]) * mut[m_.neighbour[f]] : 0.0;
    }
    scalar continuityError() const;
    // İP-8b1: kurucular arası ortak kurulum (faceBc_, hasPressureBc_, skipDir_, çarpıklık vektörleri)
    void setupCommon();
    // İP-8b1: TEK NOKTADAN basınç çözümü (GAMG | PCG/... ; ileride gpu). pressureCorrector bunu çağırır.
    SolveStats solvePressure(LduMatrix& M, std::vector<scalar>& x, const std::vector<scalar>& b);
    // İP-8b1: global indirgemeler (seride kimlik)
    scalar gSum(scalar x) const;
    scalar gMax(scalar x) const;
    void gSum(std::vector<scalar>& v) const;
    bool master() const;

    const Mesh& m_;
    CaseSpec& cs_;
    ParContext* par_ = nullptr;           // İP-8b1: nullptr = seri
    ThreadPool* pool_ = nullptr;          // İP-8t: forRange ve LduMatrix/Gamg bu havuzu kullanır (nullptr: seri)
    // OSCAR_PROFILE=1: aşama süreleri (s; rank başına, sonunda rank'lar arası en büyük ve rank 0 basılır). Sonucu değiştirmez.
    struct PhaseTimes {
        double mom = 0, momSolve = 0, press = 0, pSolve = 0, bnd = 0, cont = 0, turb = 0, energy = 0, total = 0;
    };
    bool profOn_ = false;
    PhaseTimes prof_;
    void printPhaseTimes();
    bool gathered_ = false;               // GatheredTag kurucusu (çözmez)
    label nPhys_ = 0;                     // fiziksel yüz sonu: [nI, nPhys_) fiziksel sınır, [nPhys_, nF) işlemci yüzleri
    int nOrigPatches_ = 0;                // cs_.boundaries ile eşleşen (özgün) yama sayısı
    // İP-8b1: halo önbellekleri (işlemci yüzü indisi pf = f - nPhys_; ParContext::HaloPack ile doldurulur, sonraki paketler)
    std::vector<Vec3> haloU_, haloHbyA_, haloGradP_;
    std::vector<Vec3> haloGradU_[3];
    std::vector<scalar> haloP_, haloT_, haloRAUV_, haloK_, haloOmega_, haloMut_;
    std::vector<Vec3> haloGradT_, haloGradTL_;   // İP-8b5: enerji (∇T ve sınırlı ∇T'nin işlemci yüzü halosu; H17)
    std::vector<int> bcOfPatch_;          // yama -> boundaries indisi
    std::vector<int> faceBc_;             // sınır yüzü (f - nI) -> yama
    std::vector<label> lduLo_;            // iç yüzlerin sahipleri (LDU alt adresleme)
    LduAddr addr_;
    std::unique_ptr<LduMatrix> MU_, MP_, MT_;
    Gamg gamg_, gamgT_;
    std::vector<scalar> kIn_, omegaIn_, kBack_, omegaBack_;   // sınır yüzü giriş / geri akış değerleri
    // duvar işlemi (turbulence.cpp): sabitler vakadan (turbulence.E, kappa); y+_lam = ln(E y+_lam)/κ
    scalar wfE_ = 9.8, wfKappa_ = 0.41, yPlusLam_ = 11.53;
    scalar yPlusTherm_ = 0, jayP_ = 0;   // Jayatilleke ısıl alt tabaka sınırı ve P-fonksiyonu
    bool wfSpalding_ = true, omegaMenter_ = false;
    // sınır yüzü efektif ısıl iletkenliği [W/m/K]: laminer/adyabatik için akışkan k; türbülanslı duvarda Jayatilleke
    // ısıl duvar fonksiyonundan k_eff = k Pr y*/T+ (duvar ile duvar hücresi merkezi arasındaki ısıl direnç)
    std::vector<scalar> kWall_;
    scalar wallFunctionUplus(scalar yStar, scalar* dudy = nullptr) const;   // duvar fonksiyonu u+(y*)
    scalar jayatillekeTplus(scalar yStar, scalar Pr) const;                  // Jayatilleke T+(y*)
    std::vector<Sym3> lsInv_;
    std::vector<char> lsOk_;
    int skipDir_ = -1;                    // 2B: çözülmeyen hız bileşeni
    // momentum ara sonuçları
    std::vector<scalar> rAUV_;            // V / a_P (relaks sonrası)
    std::vector<Vec3> HbyA_;
    std::vector<Vec3> gradP_;
    std::vector<Vec3> gradU_[3];
    // İP-3z2: kırpılmış çarpıklık vektörleri (|k| <= limit·|d|); skewFaces_: k ≠ 0 olan iç yüzler
    std::vector<Vec3> skewK_;
    std::vector<label> skewFaces_;
    label nSkewClipped_ = 0;
    Residuals res_;
    int iter_ = 0;
    bool converged_ = false;
    // Kayıt/restart (io/output/OscarH5): iterStart_ = kayıttaki son iterasyon (numaralandırma oradan sürer; control.iterations
    // EK iterasyon sayısıdır). restarted_: alanlar (gradP_ dahil) kayıttan geldi -> run() başındaki sınır değeri / ∇p
    // yeniden hesabı atlanır, kesintisiz koşunun iterasyon sınırındaki durumu aynen sürer. Restart yoksa ikisi de etkisiz.
    int iterStart_ = 0;
    bool restarted_ = false;
    bool hasPressureBc_ = false;
    label pRefCell_ = 0;
    // İP-8b3 (solver_pressure.cpp): dağıtık basınç düzeltmesi. pRefCell_ GLOBAL hücre numarasıdır; paralelde yalnız
    // onun sahibi rank (pRefLocal_ >= 0) referansı uygular. skewKProc_/skewProcFaces_: işlemci yüzü (pf) kırpılmış
    // çarpıklık vektörleri (GLOBAL yön) ve k ≠ 0 olan pf'ler; skewProcAny_: herhangi bir rank'ta çarpık işlemci yüzü var
    // (global; toplu halo kararları buna bağlı). pCheckLog_: OSCAR_PAR_CHECK=1 iken basılan (ad, özet) çiftleri (test).
    friend struct SolverTestAccess;   // yalnız test sürücüleri (tests/par_p_main.cpp)
    void setupPressurePar();
    void pressureCorrectorPar();
    bool pParReady_ = false, skewAny_ = false, skewProcAny_ = false;   // skewAny_: global, iç ya da işlemci yüzünde k ≠ 0
    label pRefLocal_ = -1;
    std::vector<Vec3> skewKProc_;
    std::vector<label> skewProcFaces_;
    std::vector<std::pair<std::string, std::uint64_t>> pCheckLog_;
    scalar inflowMass_ = 0;
    std::vector<std::string> history_;
    std::vector<PatchReport> reportsImpl(bool global) const;
    friend struct EnergyTestAccess;   // İP-8b5: tests/par_energy_main.cpp
    // İP-8b4 (turbulence.cpp): kesin duvar uzaklığı, türbülans PARCHECK yardımcısı, F1 halosu
    void computeWallDistanceExact();       // turbulence.wall_distance = exact (varsayılan)
    void turbParCheck(const std::string& name, const std::vector<scalar>& v) const;
    std::vector<scalar> haloF1_;           // F1 halosu (H12)

    // ---- İP-8b2 (dağıtık momentum + gradyanlar) eklemeleri
    // Halo'yu açıkça alan gradyan biçimleri: phiH[pf] = işlemci yüzü pf'nin karşı (komşu rank) hücresindeki değer
    // (boyut >= nProcFaces; seride boş). Üç argümanlı biçimler paralelde phiC'yi kendileri halo'lar (TOPLU, partag::kHalo).
    void gradScalar(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, const std::vector<scalar>& phiH,
                    std::vector<Vec3>& g) const;
    void gradGauss(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, const std::vector<scalar>& phiH,
                   std::vector<Vec3>& g) const;
    void limit(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, const std::vector<scalar>& phiH,
               std::vector<Vec3>& g) const;
    // Hücre-topla CSR görünümü: paralelde ParContext kanonik CSR'ı, seride serialCellFaces_ (hücre başına yerel yüz f artan;
    // iç yüzler sınırdan önce; işaret sahip ? +1 : -1). start[c]..start[c+1] aralığı.
    struct GatherCsr {
        const label* start = nullptr;
        const label* idx = nullptr;
        const signed char* sign = nullptr;
    };
    GatherCsr gatherCsr() const;
    void buildSerialGatherCsr();
    CellFaceAddressing serialCellFaces_;   // seri hücre->yüz CSR'ı (mesh/CellFaceAddressing.hpp)
    // test kancası (tests/par_mom_main.cpp): 1 = H1 (U) halo'sunun, 2 = H2 (∇U) halo'sunun, 3 = H3 (çözülmüş U) halo'sunun
    // ilk işlemci yüzü değerini "atla" (sıfır bırak). 0 = kapalı (üretim).
    int parTestSkipHalo_ = 0;
    // (friend struct SolverTestAccess: yukarıda İP-8b3 bloğunda; tests/par_mom_main.cpp de kullanır)
};

}  // namespace oscar
