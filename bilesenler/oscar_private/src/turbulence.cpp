// OSCAR Private — k-ω SST türbülans modeli (Menter 2003 sürümü) ve duvar fonksiyonları.
// Duvar uzaklığı: en yakın duvar yüzü yayılımı (mesh wave türü).
// Duvar işlemi: ω için viskoz/log bileşenlerinin ikinci dereceden harmanı, k için sıfır gradyan, duvar ν_t için
// Spalding tek-formül duvar yasası (varsayılan; tüm y+'da sürekli) ya da iki katmanlı log-yasası (y+ > y+_lam);
// isteğe bağlı duvara kadar çözümlü ağlar için Menter ω duvar koşulu; ısıl duvarlarda Jayatilleke duvar fonksiyonu.
// Tüm uygulama özgündür (denklemlerden yazılmıştır).
#include <algorithm>
#include <cmath>
#include <cstdio>

#include "solver.hpp"

namespace oscar {

namespace {
constexpr scalar kAlphaK1 = 0.85, kAlphaK2 = 1.0, kAlphaW1 = 0.5, kAlphaW2 = 0.856;
constexpr scalar kBeta1 = 0.075, kBeta2 = 0.0828, kBetaStar = 0.09, kGamma1 = 5.0 / 9.0, kGamma2 = 0.44;
constexpr scalar kA1 = 0.31, kB1 = 1.0, kC1 = 10.0;
constexpr scalar kKMin = 1e-15, kOmegaMin = 1e-15;

// y+_lam: viskoz alt tabaka (u+ = y+) ile log-yasasının (u+ = ln(E y+)/κ) kesişimi
scalar yPlusLam(scalar E, scalar kappa) {
    scalar y = 11.0;
    for (int i = 0; i < 10; ++i) y = std::log(std::max(E * y, 1.0)) / kappa;
    return y;
}
const scalar kCmu25 = std::pow(kBetaStar, 0.25);

inline scalar blend(scalar F1, scalar a, scalar b) { return F1 * (a - b) + b; }
}  // namespace

// ------------------------------------------------------------------------------------------- duvar yasaları
// u+(y*): 'standard' iki katmanlı (y* <= y+_lam: u+ = y*, üstü: ln(E y*)/κ); 'spalding' (varsayılan) Spalding (1961)
// tek-formül duvar yasası y+ = u+ + (1/E)[e^{κu+} - 1 - κu+ - (κu+)²/2 - (κu+)³/6] — viskoz alt tabaka, tampon bölge ve
// log bölgesini sürekli kapsar (büyük y+'da aynı E, κ ile log-yasasına yaklaşır). Gerekçe: ω duvar hücresinde
// √(ω_vis² + ω_log²) ile harmanlanır (tampon bölgede ν_t'yi log değerinin altına indirir); iki katmanlı τ_w ise tampon
// bölgede log-yasasını (u+'yı ~%5-20 büyük) kullanır. İkisi birlikte y+ 10-40'ta Cf'yi y+'a bağlı olarak düşürüyordu
// (y+25'te -%7.9). Harmanlanmış ω, tampon bölgede sürekli bir u+(y+) ile tutarlıdır (Menter otomatik duvar işlemi).
// Duvar hücresi üretimi G ve S düzeltmesi log biçiminde kalır (Spalding türeviyle denendi: tampon bölgede k aşırı
// üretilip Cf +%10-12 çıktı). dudy != nullptr ise du+/dy+ döner. Ters çözüm: Newton (f dışbükey, artan; [0, y*]).
scalar Solver::wallFunctionUplus(scalar yStar, scalar* dudy) const {
    const scalar E = wfE_, ka = wfKappa_;
    if (!wfSpalding_) {
        if (yStar <= yPlusLam_) { if (dudy) *dudy = 1.0; return yStar; }
        if (dudy) *dudy = 1.0 / (ka * yStar);
        return std::log(E * yStar) / ka;
    }
    if (yStar <= 0) { if (dudy) *dudy = 1.0; return 0.0; }
    auto g = [&](scalar u, scalar& fp) {   // f(u) = y(u) - y*, fp = dy/du
        const scalar x = std::min(ka * u, 700.0), ex = std::exp(x);
        fp = 1.0 + ka * (ex - 1.0 - x - 0.5 * x * x) / E;
        return u + (ex - 1.0 - x - 0.5 * x * x - x * x * x / 6.0) / E - yStar;
    };
    scalar u = yStar > yPlusLam_ ? std::min(yStar, std::log(E * yStar) / ka) : yStar, fp = 1.0;
    for (int it = 0; it < 100; ++it) {
        const scalar f = g(u, fp);
        scalar un = u - f / fp;
        if (un <= 0) un = 0.5 * u;
        if (un > yStar) un = yStar;
        const bool done = std::fabs(un - u) <= 1e-13 * (1.0 + u);
        u = un;
        if (done) break;
    }
    g(u, fp);
    if (dudy) *dudy = 1.0 / fp;
    return u;
}

// Jayatilleke (1969) ısıl duvar yasası: y* > y+_T: T+ = Pr_t (ln(E y*)/κ + P), altında T+ = Pr y*;
// P = 9.24 [(Pr/Pr_t)^{3/4} - 1] [1 + 0.28 exp(-0.007 Pr/Pr_t)]; y+_T iki dalın kesişimi (initTurbulence).
// T+ = (T_w - T_P) ρ c_p u* / q_w, u* = C_μ^¼ √k.
scalar Solver::jayatillekeTplus(scalar yStar, scalar Pr) const {
    if (yStar <= yPlusTherm_) return Pr * yStar;
    return cs_.turb.prt * (std::log(wfE_ * yStar) / wfKappa_ + jayP_);
}

// ------------------------------------------------------------------------------------------- duvar uzaklığı
// En yakın duvar yüzü yayılımı ("mesh wave" türü): her hücre, komşularının bildiği duvar yüzlerinden kendi merkezine
// en yakın olanı devralır; değişiklik kalmayana dek ileri/geri taramalar yapılır. Uzaklık, hücre merkezinden en yakın
// duvar yüzü merkezine olan uzaklıktır; duvara bitişik hücrelerde yüze dik geometrik uzaklık kullanılır.
// (Önceki Poisson yaklaşımı çekirdek bölgede uzaklığı %10-20 küçük veriyordu; F1/F2 harmanlarını bozuyordu.)
void Solver::computeWallDistance() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    yWall.assign(static_cast<size_t>(nC), 1e10);
    std::vector<label> near(static_cast<size_t>(nC), -1);
    std::vector<scalar> d2(static_cast<size_t>(nC), 1e300);
    bool anyWall = false;
    for (label f = nI; f < nF; ++f) {
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow != FlowBc::Wall) continue;
        anyWall = true;
        const label c = m_.owner[f];
        const scalar dd = magSqr(m_.C[c] - m_.Cf[f]);
        if (dd < d2[c]) { d2[c] = dd; near[c] = f; }
    }
    if (!anyWall) return;
    auto relax = [&](label from, label to) {
        const label wf = near[from];
        if (wf < 0 || near[to] == wf) return false;
        const scalar dd = magSqr(m_.C[to] - m_.Cf[wf]);
        if (dd < d2[to] * (1.0 - 1e-12)) { d2[to] = dd; near[to] = wf; return true; }
        return false;
    };
    for (label sweep = 0; sweep < 2 * nC + 2; ++sweep) {
        bool changed = false;
        if (sweep % 2 == 0) {
            for (label f = 0; f < nI; ++f) {
                changed = relax(m_.owner[f], m_.neighbour[f]) || changed;
                changed = relax(m_.neighbour[f], m_.owner[f]) || changed;
            }
        } else {
            for (label f = nI - 1; f >= 0; --f) {
                changed = relax(m_.owner[f], m_.neighbour[f]) || changed;
                changed = relax(m_.neighbour[f], m_.owner[f]) || changed;
            }
        }
        if (!changed) break;
    }
    for (label c = 0; c < nC; ++c) yWall[c] = std::max(std::sqrt(d2[c]), 1e-12);
    // duvara bitişik hücrelerde geometrik normal uzaklık
    for (label f = nI; f < nF; ++f)
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Wall)
            yWall[m_.owner[f]] = std::min(yWall[m_.owner[f]], m_.wallDist[f]);
}

// ------------------------------------------------------------------------------------------- başlangıç
void Solver::initTurbulence() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces(), nB = nF - nI;
    k.assign(static_cast<size_t>(nC), 0.0);
    omega.assign(static_cast<size_t>(nC), 1.0);
    mut.assign(static_cast<size_t>(nC), 0.0);
    kb.assign(static_cast<size_t>(nB), 0.0);
    omegab.assign(static_cast<size_t>(nB), 1.0);
    mutb.assign(static_cast<size_t>(nB), 0.0);
    yPlusb.assign(static_cast<size_t>(nB), 0.0);
    kIn_.assign(static_cast<size_t>(nB), 0.0);
    omegaIn_.assign(static_cast<size_t>(nB), 1.0);
    kBack_.assign(static_cast<size_t>(nB), 0.0);
    omegaBack_.assign(static_cast<size_t>(nB), 1.0);
    kWall_.assign(static_cast<size_t>(nB), cs_.fluid.k);
    if (!turbulent()) return;
    wfE_ = cs_.turb.E;
    wfKappa_ = cs_.turb.kappa;
    yPlusLam_ = yPlusLam(wfE_, wfKappa_);
    wfSpalding_ = cs_.turb.wallFunction != "standard";
    omegaMenter_ = cs_.turb.omegaWall == "menter";
    {   // Jayatilleke P-fonksiyonu ve ısıl alt tabaka sınırı y+_T: Pr y = Pr_t (ln(E y)/κ + P)
        const scalar Pr = cs_.fluid.mu * cs_.fluid.cp / cs_.fluid.k, prt = cs_.turb.prt, r = Pr / prt;
        jayP_ = 9.24 * (std::pow(r, 0.75) - 1.0) * (1.0 + 0.28 * std::exp(-0.007 * r));
        scalar lo = 1e-3, hi = 1e6;   // h(y) = Pr y - Pr_t (ln(E y)/κ + P): ikiye bölme (h artan, y > Pr_t/(Pr κ))
        const scalar yMin = prt / (Pr * wfKappa_);
        lo = std::max(lo, yMin);
        auto h = [&](scalar y) { return Pr * y - prt * (std::log(wfE_ * y) / wfKappa_ + jayP_); };
        if (h(lo) >= 0) yPlusTherm_ = lo;
        else {
            for (int i = 0; i < 200; ++i) {
                const scalar mid = std::sqrt(lo * hi);
                (h(mid) < 0 ? lo : hi) = mid;
            }
            yPlusTherm_ = std::sqrt(lo * hi);
        }
    }
    computeWallDistance();
    const Turbulence& t = cs_.turb;
    auto kOf = [](scalar I, scalar Umag) { return std::max(1.5 * (I * Umag) * (I * Umag), 1e-10); };
    auto wOf = [](scalar kk, scalar L) { return std::sqrt(kk) / (kCmu25 * std::max(L, 1e-12)); };
    // İP-F2: türbülans viskozite oranı r = ν_t/ν -> ω = k / (ν r)   (ν = μ/ρ)
    const scalar nuLam = cs_.fluid.mu / cs_.fluid.rho;
    auto wOfRatio = [nuLam](scalar kk, scalar r) { return kk / (nuLam * std::max(r, 1e-6)); };
    // giriş değerleri; referans (ilk girişin alan ortalaması) başlangıç ve geri akış için
    scalar kRef = -1, wRef = -1, aRef = 0, kSum = 0, wSum = 0;
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& b = cs_.boundaries[size_t(faceBc_[bf])];
        scalar I = b.turbIntensity >= 0 ? b.turbIntensity : t.intensity;
        scalar L = b.turbLength > 0 ? b.turbLength : t.lengthScale;
        if (b.flow == FlowBc::VelocityInlet || b.flow == FlowBc::MassFlowInlet) {
            kIn_[bf] = b.kValue > 0 ? b.kValue : kOf(I, mag(Ub[bf]));
            omegaIn_[bf] = b.omegaValue > 0 ? b.omegaValue
                           : b.viscosityRatio > 0 ? wOfRatio(kIn_[bf], b.viscosityRatio) : wOf(kIn_[bf], L);
            kSum += kIn_[bf] * m_.magSf[f];
            wSum += omegaIn_[bf] * m_.magSf[f];
            aRef += m_.magSf[f];
        }
    }
    if (aRef > 0) { kRef = kSum / aRef; wRef = wSum / aRef; }
    else {
        kRef = kOf(t.intensity, std::max(mag(cs_.U0), 1e-3));
        wRef = wOf(kRef, t.lengthScale);
    }
    scalar k0 = cs_.k0 > 0 ? cs_.k0 : kRef;
    scalar w0 = cs_.omega0 > 0 ? cs_.omega0 : wRef;
    std::fill(k.begin(), k.end(), k0);
    std::fill(omega.begin(), omega.end(), w0);
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& b = cs_.boundaries[size_t(faceBc_[bf])];
        if (b.flow == FlowBc::Pressure) {
            scalar I = b.turbIntensity >= 0 ? b.turbIntensity : -1;
            scalar L = b.turbLength > 0 ? b.turbLength : t.lengthScale;
            kBack_[bf] = b.kValue > 0 ? b.kValue
                         : I >= 0 ? kOf(I, std::sqrt(kRef / 1.5) / std::max(t.intensity, 1e-6)) : kRef;
            omegaBack_[bf] = b.omegaValue > 0       ? b.omegaValue
                             : b.viscosityRatio > 0 ? wOfRatio(kBack_[bf], b.viscosityRatio)
                             : b.turbLength > 0     ? wOf(kBack_[bf], L)
                                                    : wRef;
        }
    }
    const scalar rho = cs_.fluid.rho;
    for (label c = 0; c < nC; ++c) mut[c] = rho * k[c] / std::max(omega[c], kOmegaMin);
    updateTurbulenceBoundary();
}

// sınır yüz değerleri ve duvar ν_t (log-yasası duvar fonksiyonu)
void Solver::updateTurbulenceBoundary() {
    const label nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar rho = cs_.fluid.rho, nu = cs_.fluid.mu / rho;
    const scalar Pr = cs_.fluid.mu * cs_.fluid.cp / cs_.fluid.k;
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& b = cs_.boundaries[size_t(faceBc_[bf])];
        const label c = m_.owner[f];
        yPlusb[bf] = 0;
        kWall_[bf] = cs_.fluid.k;
        switch (b.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet:
                kb[bf] = kIn_[bf]; omegab[bf] = omegaIn_[bf]; mutb[bf] = mut[c];
                break;
            case FlowBc::Pressure:
                kb[bf] = phi[f] < 0 ? kBack_[bf] : k[c];
                omegab[bf] = phi[f] < 0 ? omegaBack_[bf] : omega[c];
                mutb[bf] = mut[c];
                break;
            case FlowBc::Wall: {
                const scalar y = m_.wallDist[f];
                const scalar yp = kCmu25 * y * std::sqrt(std::max(k[c], 0.0)) / nu;
                yPlusb[bf] = yp;
                kb[bf] = k[c];
                if (omegaMenter_) {
                    // duvara kadar çözümlü (y1+ < ~1): Menter (1994) ω_w = 10 · 6ν/(β1 y1²) yüz değeri (Dirichlet),
                    // duvar ν_t = 0 (τ_w = μ U_P / y)
                    omegab[bf] = 60.0 * nu / (kBeta1 * y * y);
                    mutb[bf] = 0.0;
                } else {
                    omegab[bf] = omega[c];
                    // τ_w = ρ u* U_P / u+(y*)  <=>  ν_t,w = ν (y*/u+ - 1)
                    if (wfSpalding_) {
                        const scalar up = wallFunctionUplus(yp);
                        mutb[bf] = up > 0 ? rho * nu * std::max(yp / up - 1.0, 0.0) : 0.0;
                    } else {
                        mutb[bf] = yp > yPlusLam_ ? rho * nu * (yp * wfKappa_ / std::log(wfE_ * yp) - 1.0) : 0.0;
                    }
                }
                // Jayatilleke ısıl duvar fonksiyonu: q_w = k_eff (T_w - T_P)/y, k_eff = k Pr y*/T+ (y* <= y+_T: k)
                if (cs_.energy && b.thermal != ThermalBc::Adiabatic && !omegaMenter_) {
                    const scalar tp = jayatillekeTplus(yp, Pr);
                    if (tp > 0 && yp > yPlusTherm_) kWall_[bf] = cs_.fluid.k * Pr * yp / tp;
                }
                break;
            }
            default:
                kb[bf] = k[c]; omegab[bf] = omega[c]; mutb[bf] = mut[c];
                break;
        }
    }
}

// ------------------------------------------------------------------------------------------- skaler taşınım
// Γ: yüz difüzyon katsayıları (iç + sınır), su: açık kaynak [birim·kg/s], sp: örtük batak (köşegene eklenir, ≥0)
void Solver::solveTurbScalar(std::vector<scalar>& x, const std::vector<scalar>& xb, const std::vector<scalar>& gamma,
                             std::vector<scalar>& su, std::vector<scalar>& sp, const std::vector<char>& fixedCell,
                             const std::vector<scalar>& fixedVal, const std::vector<scalar>& inletVal,
                             const std::vector<scalar>& backVal, scalar& residual) {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    LduMatrix& M = *MT_;
    M.zero();
    M.symmetric = false;
    std::vector<scalar> b(su);
    std::vector<Vec3> g;
    if (cs_.num.nonOrthCorrectors > 0) gradScalar(x, xb, g);
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        const scalar F = phi[f], D = gamma[f] * m_.magSf[f] * m_.deltaCoeff[f];
        M.upper[f] = -D + std::min(F, 0.0);
        M.lower[f] = -D - std::max(F, 0.0);
        M.diag[o] += D + std::max(F, 0.0);
        M.diag[n] += D - std::min(F, 0.0);
        if (!g.empty()) {
            scalar corr = gamma[f] * m_.magSf[f] * dot(m_.corrVec[f], m_.w[f] * g[o] + (1 - m_.w[f]) * g[n]);
            b[o] += corr;
            b[n] -= corr;
        }
    }
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        const label c = m_.owner[f];
        const scalar F = phi[f], D = gamma[f] * m_.magSf[f] * m_.deltaCoeff[f];
        switch (bs.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet:
                M.diag[c] += D + std::max(F, 0.0);
                b[c] += (D - std::min(F, 0.0)) * inletVal[bf];
                break;
            case FlowBc::Pressure:
                if (F >= 0) M.diag[c] += F;
                else b[c] -= F * backVal[bf];
                break;
            case FlowBc::Wall:   // Menter ω: yüz değeri Dirichlet; aksi halde sıfır gradyan
                if (omegaWallDirichlet_) {
                    M.diag[c] += D;
                    b[c] += D * xb[bf];
                }
                break;
            default: break;   // simetri: sıfır gradyan
        }
    }
    for (label c = 0; c < nC; ++c) M.diag[c] += sp[c];
    // gevşetme
    std::vector<scalar> sumOff(static_cast<size_t>(nC), 0.0);
    for (label f = 0; f < nI; ++f) {
        sumOff[m_.owner[f]] += std::fabs(M.upper[f]);
        sumOff[m_.neighbour[f]] += std::fabs(M.lower[f]);
    }
    const scalar a = cs_.num.relaxTurb;
    for (label c = 0; c < nC; ++c) {
        scalar d0 = M.diag[c];
        scalar d1 = std::max(std::fabs(d0), sumOff[c]) / a;
        b[c] += (d1 - d0) * x[c];
        M.diag[c] = d1;
    }
    // sabitlenmiş hücreler (duvar fonksiyonu ω): satırı ayır, komşulara değeri taşı
    if (!fixedCell.empty()) {
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            const bool fo = fixedCell[o] != 0, fn = fixedCell[n] != 0;
            if (fo && !fn) b[n] -= M.lower[f] * fixedVal[o];
            if (fn && !fo) b[o] -= M.upper[f] * fixedVal[n];
            if (fo || fn) { M.upper[f] = 0; M.lower[f] = 0; }
        }
        for (label c = 0; c < nC; ++c)
            if (fixedCell[c]) { b[c] = M.diag[c] * fixedVal[c]; x[c] = fixedVal[c]; }
    }
    SolveStats st = M.solve(x, b, cs_.num.solT);
    residual = st.initialResidual;
}

// ------------------------------------------------------------------------------------------- SST düzeltme
void Solver::turbulenceCorrect() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar rho = cs_.fluid.rho, nu = cs_.fluid.mu / rho;
    // güncel hız gradyanı
    std::vector<scalar> uc(static_cast<size_t>(nC)), ubc(Ub.size());
    std::vector<Vec3> gU[3];
    for (int i = 0; i < 3; ++i) {
        for (label c = 0; c < nC; ++c) uc[c] = U[c][i];
        for (size_t f = 0; f < Ub.size(); ++f) ubc[f] = Ub[f][i];
        gradGauss(uc, ubc, gU[i]);
    }
    // Duvar fonksiyonu hücreleri (y* > y+_lam): hücre içinde hız profili doğrusal değil, log-yasasıdır. Ayrık gradyan
    // (U_üst_yüz - U_duvar)/Δy, merkezdeki log-yasası türevinin (u_τ/(κ y)) ~3 katıdır ve S üzerinden ν_t'yi
    // (a1 k / max(a1 ω, F2 S)) yapay biçimde ~3 kat düşürür. Duvar hücresinde G zaten log-yasası türeviyle
    // hesaplandığından (omegaWallFunction), S'e giren duvar-normal teğetsel türev de aynı log-yasası değeriyle
    // değiştirilir: ∂U_t/∂n_iç = C_μ^¼ √k / (κ y). Bu durumda ν_t = k/ω_log = κ u_τ y (log-yasası) elde edilir.
    if (cs_.turb.wallStrainCorrection && !omegaMenter_) {
        std::vector<scalar> nW(static_cast<size_t>(nC), 0.0);
        for (label f = nI; f < nF; ++f)
            if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Wall) nW[m_.owner[f]] += 1;
        for (label f = nI; f < nF; ++f) {
            const size_t bf = size_t(f - nI);
            if (cs_.boundaries[size_t(faceBc_[bf])].flow != FlowBc::Wall) continue;
            const label c = m_.owner[f];
            const scalar y = m_.wallDist[f], kk = std::max(k[c], 0.0);
            if (kCmu25 * y * std::sqrt(kk) / nu <= yPlusLam_) continue;
            const Vec3 nIn = -m_.Sf[f] / std::max(m_.magSf[f], VSMALL);
            Vec3 du = U[c] - Ub[bf];
            du -= dot(du, nIn) * nIn;
            const scalar mdu = mag(du);
            if (mdu <= VSMALL) continue;
            const Vec3 t = du / mdu;
            scalar dUtdn = 0;   // t · (∇U) · n_iç
            for (int i = 0; i < 3; ++i) dUtdn += t[i] * dot(gU[i][c], nIn);
            const scalar corr = (kCmu25 * std::sqrt(kk) / (wfKappa_ * y) - dUtdn) / nW[c];
            for (int i = 0; i < 3; ++i) gU[i][c] += (corr * t[i]) * nIn;
        }
    }
    std::vector<scalar> S2(static_cast<size_t>(nC)), GbyNu(static_cast<size_t>(nC));
    for (label c = 0; c < nC; ++c) {
        scalar s2 = 0, gg = 0, tr = 0;
        for (int i = 0; i < 3; ++i) {
            tr += gU[i][c][i];
            for (int j = 0; j < 3; ++j) {
                scalar sij = 0.5 * (gU[i][c][j] + gU[j][c][i]);
                s2 += sij * sij;
                gg += 2.0 * sij * gU[i][c][j];
            }
        }
        S2[c] = 2.0 * s2;
        GbyNu[c] = std::max(gg - (2.0 / 3.0) * tr * tr, 0.0);
    }
    std::vector<Vec3> gk, gw;
    gradScalar(k, kb, gk);
    gradScalar(omega, omegab, gw);
    std::vector<scalar> F1(static_cast<size_t>(nC)), F2(static_cast<size_t>(nC)), CD(static_cast<size_t>(nC)), G(static_cast<size_t>(nC));
    for (label c = 0; c < nC; ++c) {
        const scalar kk = std::max(k[c], kKMin), w = std::max(omega[c], kOmegaMin), y = yWall[c];
        CD[c] = 2.0 * kAlphaW2 * dot(gk[c], gw[c]) / w;
        scalar cdp = std::max(CD[c], 1e-10);
        scalar a1 = std::min(std::min(std::max(std::sqrt(kk) / (kBetaStar * w * y), 500.0 * nu / (y * y * w)),
                                      4.0 * kAlphaW2 * kk / (cdp * y * y)),
                             10.0);
        F1[c] = std::tanh(a1 * a1 * a1 * a1);
        scalar a2 = std::min(std::max(2.0 * std::sqrt(kk) / (kBetaStar * w * y), 500.0 * nu / (y * y * w)), 100.0);
        F2[c] = std::tanh(a2 * a2);
        G[c] = (mut[c] / rho) * GbyNu[c];
    }
    // duvar fonksiyonu: duvara bitişik hücrelerde ω ve üretim
    std::vector<char> wallCell(static_cast<size_t>(nC), 0);
    std::vector<scalar> wCnt(static_cast<size_t>(nC), 0.0), wVal(static_cast<size_t>(nC), 0.0), gVal(static_cast<size_t>(nC), 0.0);
    for (label f = nI; f < nF; ++f)
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Wall) wCnt[m_.owner[f]] += 1;
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        if (cs_.boundaries[size_t(faceBc_[bf])].flow != FlowBc::Wall) continue;
        const label c = m_.owner[f];
        const scalar wt = 1.0 / wCnt[c], y = m_.wallDist[f], kk = std::max(k[c], 0.0);
        if (omegaMenter_) continue;   // Menter: ω duvar yüzünde Dirichlet; duvar hücresi ve üretimi serbest
        const scalar wVis = 6.0 * nu / (kBeta1 * y * y), wLog = std::sqrt(kk) / (kCmu25 * wfKappa_ * y);
        wallCell[c] = 1;
        wVal[c] += wt * std::sqrt(wVis * wVis + wLog * wLog);
        // ω için ikinci dereceden (binomial) harman kullanıldığında üretim de tüm y+ değerlerinde duvar fonksiyonu
        // biçimindedir (OpenFOAM v2012+ omegaWallFunction varsayılanı 'binomial2' ile aynı davranış): y+ < y+_lam
        // iken ν_t,w = 0 olduğundan G = ν |∂U/∂n| C_μ^¼ √k / (κ y). Önceki sürüm burada ayrık ν_t S² kullanıyordu.
        {
            const Vec3 n = m_.Sf[f] / std::max(m_.magSf[f], VSMALL);
            Vec3 du = U[c] - Ub[bf];
            du -= dot(du, n) * n;
            scalar magGradUw = mag(du) / y;
            gVal[c] += wt * (mutb[bf] / rho + nu) * magGradUw * kCmu25 * std::sqrt(kk) / (wfKappa_ * y);
        }
    }
    for (label c = 0; c < nC; ++c)
        if (wallCell[c]) G[c] = gVal[c];

    // ω denklemi
    std::vector<scalar> gam(static_cast<size_t>(nF)), su(static_cast<size_t>(nC)), sp(static_cast<size_t>(nC));
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        scalar f1 = m_.w[f] * F1[o] + (1 - m_.w[f]) * F1[n];
        gam[f] = cs_.fluid.mu + blend(f1, kAlphaW1, kAlphaW2) * mutFace(f);
    }
    for (label f = nI; f < nF; ++f) gam[f] = cs_.fluid.mu + blend(F1[m_.owner[f]], kAlphaW1, kAlphaW2) * mutb[size_t(f - nI)];
    for (label c = 0; c < nC; ++c) {
        const scalar w = std::max(omega[c], kOmegaMin), V = m_.V[c];
        const scalar gamma = blend(F1[c], kGamma1, kGamma2), beta = blend(F1[c], kBeta1, kBeta2);
        scalar prod = gamma * std::min(GbyNu[c], (kC1 / kA1) * kBetaStar * w * std::max(kA1 * w, kB1 * F2[c] * std::sqrt(S2[c])));
        su[c] = rho * prod * V;
        sp[c] = rho * beta * w * V;
        scalar cdc = (F1[c] - 1.0) * CD[c] / w;   // -SuSp(cdc, ω)
        if (cdc > 0) sp[c] += rho * cdc * V;
        else su[c] += -rho * cdc * w * V;
    }
    omegaWallDirichlet_ = omegaMenter_;
    solveTurbScalar(omega, omegab, gam, su, sp, wallCell, wVal, omegaIn_, omegaBack_, res_.omega);
    omegaWallDirichlet_ = false;
    for (auto& w : omega) w = std::max(w, kOmegaMin);

    // k denklemi
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        scalar f1 = m_.w[f] * F1[o] + (1 - m_.w[f]) * F1[n];
        gam[f] = cs_.fluid.mu + blend(f1, kAlphaK1, kAlphaK2) * mutFace(f);
    }
    for (label f = nI; f < nF; ++f) gam[f] = cs_.fluid.mu + blend(F1[m_.owner[f]], kAlphaK1, kAlphaK2) * mutb[size_t(f - nI)];
    for (label c = 0; c < nC; ++c) {
        const scalar V = m_.V[c];
        su[c] = rho * std::min(G[c], kC1 * kBetaStar * k[c] * omega[c]) * V;
        sp[c] = rho * kBetaStar * omega[c] * V;
    }
    std::vector<char> none;
    solveTurbScalar(k, kb, gam, su, sp, none, wVal, kIn_, kBack_, res_.k);
    // sınırlama (bounding): negatif k -> komşu ortalaması
    for (label c = 0; c < nC; ++c)
        if (k[c] < kKMin) k[c] = kKMin;

    // ν_t
    for (label c = 0; c < nC; ++c) {
        scalar nut = kA1 * k[c] / std::max(kA1 * omega[c], kB1 * F2[c] * std::sqrt(S2[c]));
        mut[c] = rho * std::max(nut, 0.0);
    }
    updateTurbulenceBoundary();
}

}  // namespace oscar
