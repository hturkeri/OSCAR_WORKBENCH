// OSCAR Private — basınç tabanlı, eş-konumlu (collocated) SIMPLE çözücü: sıkıştırılamaz, sürekli rejim, laminer
// akış + enerji denklemi (ya da yalnız ısı iletimi). Rhie–Chow uyumlu basınç–hız eşlemesi, aşırı gevşetilmiş
// non-ortogonal düzeltme, ertelenmiş düzeltmeli ikinci mertebe taşınım.
#pragma once

#include <chrono>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "amg.hpp"
#include "case.hpp"
#include "linsolve.hpp"
#include "mesh.hpp"

namespace oscar {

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

class Solver {
public:
    Solver(const Mesh& mesh, CaseSpec& cs);
    // döner: 0 yakınsadı, 1 iterasyon sınırı, 2 durduruldu
    int run(const std::function<bool()>& stopRequested);
    // İP-F2: her tamamlanan iterasyonun sonunda (sınır değerleri güncel) çağrılır; boşsa davranış değişmez
    std::function<void(int)> onIteration;

    std::vector<PatchReport> reports() const;
    const Residuals& lastResiduals() const { return res_; }
    int iterationsDone() const { return iter_; }
    bool converged() const { return converged_; }
    const std::vector<std::string>& history() const { return history_; }

    // alanlar (çıktı yazıcıları için)
    const Mesh& mesh() const { return m_; }
    std::vector<Vec3> U;
    std::vector<scalar> p, T;
    std::vector<Vec3> Ub;          // sınır yüz değerleri (f - nInternal)
    std::vector<scalar> pb, Tb, qWall;   // qWall: sınır yüzünden akışkana ısı akısı [W/m²]
    std::vector<scalar> phi;       // kütle akısı [kg/s] (tüm yüzler)
    std::vector<scalar> divPhiCell() const;
    // türbülans (k-ω SST): hücre ve sınır yüz değerleri; mut = ρ ν_t
    std::vector<scalar> k, omega, mut, yWall;
    std::vector<scalar> kb, omegab, mutb, yPlusb;
    bool turbulent() const { return cs_.turb.on(); }

private:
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
    // türbülans (turbulence.cpp)
    void initTurbulence();
    void computeWallDistance();
    void updateTurbulenceBoundary();
    void turbulenceCorrect();
    void solveTurbScalar(std::vector<scalar>& x, const std::vector<scalar>& xb, const std::vector<scalar>& gamma,
                         std::vector<scalar>& su, std::vector<scalar>& sp, const std::vector<char>& fixedCell,
                         const std::vector<scalar>& fixedVal, const std::vector<scalar>& inletVal,
                         const std::vector<scalar>& backVal, scalar& residual);
    scalar mutFace(label f) const {
        return turbulent() ? m_.w[f] * mut[m_.owner[f]] + (1 - m_.w[f]) * mut[m_.neighbour[f]] : 0.0;
    }
    scalar continuityError() const;

    const Mesh& m_;
    CaseSpec& cs_;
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
    bool wfSpalding_ = true, omegaMenter_ = false, omegaWallDirichlet_ = false;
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
    bool hasPressureBc_ = false;
    label pRefCell_ = 0;
    scalar inflowMass_ = 0;
    std::vector<std::string> history_;
};

}  // namespace oscar
