#include "solvers/simple/solver.hpp"

#include "discretisation/boundaryConditions/pressure/pressureBcSelect.hpp"
#include "discretisation/boundaryConditions/temperature/temperatureBcSelect.hpp"
#include "discretisation/boundaryConditions/turbulence/turbulenceBcSelect.hpp"
#include "discretisation/boundaryConditions/velocity/velocityBcSelect.hpp"
#include "parallel/context/parctx.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>

namespace oscar {

namespace {
inline scalar comp(const Vec3& v, int i) { return v[i]; }
}  // namespace

Solver::Solver(const Mesh& mesh, CaseSpec& cs, ParContext* par) : m_(mesh), cs_(cs), par_(par) {
    if (par_ && &par_->mesh() != &m_) throw Error("Solver: paralel kipte ağ ParContext::mesh() (yerel alt ağ) olmalıdır");
    setupCommon();
    buildLsq();
    initFields();
    initTurbulence();
}

// Masaüstü --np kipi: rank 0'da global ağ üzerinde birleştirilmiş (çözmeyen) çözücü. Alanlar adoptState ile gelir.
Solver::Solver(const Mesh& globalMesh, CaseSpec& cs, GatheredTag) : m_(globalMesh), cs_(cs), gathered_(true) {
    setupCommon();
    initFields();
    const size_t nC = static_cast<size_t>(m_.nCells), nB = static_cast<size_t>(m_.nFaces() - m_.nInternalFaces());
    k.assign(nC, 0.0);
    omega.assign(nC, 1.0);
    mut.assign(nC, 0.0);
    yWall.assign(nC, 1e10);
    kb.assign(nB, 0.0);
    omegab.assign(nB, 1.0);
    mutb.assign(nB, 0.0);
    yPlusb.assign(nB, 0.0);
    kWall_.assign(nB, cs_.fluid.k);
}

// numerics.non_orth_correctors = auto (-1): dik / az çarpık ağda ikinci basınç çözümü gereksizdir (düzeltme terimi
// |corrVec| = tan θ ile orantılı, yakınsamış çözüm düzeltici sayısından bağımsız). En büyük açı global (işlemci yüzleri dahil).
void Solver::resolveNonOrthCorrectors() {
    if (cs_.num.nonOrthCorrectors >= 0) return;
    scalar t = 0.0;
    for (label f = 0; f < m_.nInternalFaces(); ++f) t = std::max(t, mag(m_.corrVec[f]));
    if (par_)
        for (const ProcFaceGeom& g : par_->procGeom()) t = std::max(t, mag(g.corrVec));
    t = gMax(t);
    constexpr scalar kPi = 3.14159265358979323846;   // M_PI standart değil (MinGW -std=c++17 tanımlamaz)
    const scalar deg = std::atan(t) * 180.0 / kPi;
    cs_.num.nonOrthCorrectors = deg <= Numerics::kNonOrthAutoDeg ? 0 : 1;
    if (master() && !gathered_)
        std::printf("Non-ortogonal düzeltici: otomatik -> %d (en büyük non-ortogonallik %.3g°, eşik %.0f°)\n",
                    cs_.num.nonOrthCorrectors, deg, Numerics::kNonOrthAutoDeg);
}

void Solver::setThreadPool(ThreadPool* pool) {
    pool_ = pool;
    for (LduMatrix* M : {MU_.get(), MP_.get(), MT_.get()})
        if (M) M->setPool(pool);
}

void Solver::adoptState(SolverState&& st) {
    const size_t nC = static_cast<size_t>(m_.nCells), nF = static_cast<size_t>(m_.nFaces());
    const size_t nB = nF - static_cast<size_t>(m_.nInternalFaces());
    auto chk = [](bool ok, const char* what) {
        if (!ok) throw Error(std::string("Solver::adoptState: ") + what + " boyutu ağla uyuşmuyor");
    };
    chk(st.U.size() == nC && st.p.size() == nC && st.T.size() == nC, "hücre alanı");
    chk(st.Ub.size() == nB && st.pb.size() == nB && st.Tb.size() == nB && st.qWall.size() == nB, "sınır alanı");
    chk(st.phi.size() == nF, "phi");
    U = std::move(st.U);
    p = std::move(st.p);
    T = std::move(st.T);
    Ub = std::move(st.Ub);
    pb = std::move(st.pb);
    Tb = std::move(st.Tb);
    qWall = std::move(st.qWall);
    phi = std::move(st.phi);
    if (turbulent()) {
        chk(st.k.size() == nC && st.omega.size() == nC && st.mut.size() == nC, "türbülans hücre alanı");
        chk(st.kb.size() == nB && st.omegab.size() == nB && st.mutb.size() == nB && st.yPlusb.size() == nB,
            "türbülans sınır alanı");
        k = std::move(st.k);
        omega = std::move(st.omega);
        mut = std::move(st.mut);
        if (st.yWall.size() == nC) yWall = std::move(st.yWall);
        kb = std::move(st.kb);
        omegab = std::move(st.omegab);
        mutb = std::move(st.mutb);
        yPlusb = std::move(st.yPlusb);
    }
    res_ = st.res;
    iter_ = st.iterations;
    converged_ = st.converged;
    history_ = std::move(st.history);
}

scalar Solver::gSum(scalar x) const { return par_ ? par_->gSum(x) : x; }
scalar Solver::gMax(scalar x) const { return par_ ? par_->gMax(x) : x; }
void Solver::gSum(std::vector<scalar>& v) const {
    if (par_) par_->gSum(v);
}
bool Solver::master() const { return !par_ || par_->master(); }

// Kurucular arası ortak kurulum. Seride (par_ == nullptr) İP-8b1 öncesi kurucu gövdesiyle aynı işlemleri aynı sırada yapar.
void Solver::setupCommon() {
    // İP-8a2: GAMG seçenekleri vaka anahtarlarından (numerics.amg_aggregation / amg_coarse_scaling; varsayılanlar eski davranış)
    gamg_.setOptions({cs_.num.amgAggregation == "quad", cs_.num.amgCoarseScaling, cs_.num.amgSmoother == "multicolor"});
    gamgT_.setOptions({cs_.num.amgAggregation == "quad", cs_.num.amgCoarseScaling, cs_.num.amgSmoother == "multicolor"});
    const label nI = m_.nInternalFaces(), nF = m_.nFaces(), nB = nF - nI;
    nPhys_ = par_ ? par_->nPhysFaces() : nF;
    nOrigPatches_ = par_ ? par_->nOrigPatches() : int(m_.patches.size());
    if (int(cs_.boundaries.size()) < nOrigPatches_)
        throw Error("Solver: vaka sınır koşulu sayısı (" + std::to_string(cs_.boundaries.size()) + ") ağ yama sayısından (" +
                    std::to_string(nOrigPatches_) + ") az");
    lduLo_.assign(m_.owner.begin(), m_.owner.begin() + nI);
    addr_.lo = &lduLo_;
    addr_.up = &m_.neighbour;
    addr_.nCells = m_.nCells;
    MU_ = std::make_unique<LduMatrix>(addr_);
    MP_ = std::make_unique<LduMatrix>(addr_);
    MT_ = std::make_unique<LduMatrix>(addr_);
    MP_->symmetric = true;
    resolveNonOrthCorrectors();

    // sınır yüzü -> yama (yalnız özgün yamalar; işlemci yüzleri -1 kalır ve fiziksel döngülere girmez)
    faceBc_.assign(static_cast<size_t>(nB), -1);
    for (size_t ip = 0; ip < static_cast<size_t>(nOrigPatches_); ++ip)
        for (label f = m_.patches[ip].start; f < m_.patches[ip].start + m_.patches[ip].size; ++f)
            faceBc_[size_t(f - nI)] = int(ip);
    // sınır koşulları (T, U, p, k, ω): yama başına, vaka dosyasındaki adla (ModelRegistry) kurulur
    TField.setBoundaryConditions(makeTemperatureBcs(m_, cs_.boundaries, nOrigPatches_));
    UField.setBoundaryConditions(makeVelocityBcs(m_, cs_.boundaries, nOrigPatches_));
    PField.setBoundaryConditions(makePressureBcs(m_, cs_.boundaries, nOrigPatches_));
    KField.setBoundaryConditions(makeKBcs(m_, cs_.boundaries, nOrigPatches_));
    OmegaField.setBoundaryConditions(makeOmegaBcs(m_, cs_.boundaries, nOrigPatches_, cs_.turb.omegaWall == "menter"));
    hasPressureBc_ = false;
    for (size_t ip = 0; ip < static_cast<size_t>(nOrigPatches_); ++ip)
        if (PField.boundaryCondition(ip).fixesValue() && m_.patches[ip].size > 0) hasPressureBc_ = true;
    if (par_) hasPressureBc_ = par_->gMax(hasPressureBc_ ? 1.0 : 0.0) > 0.5;   // yama bazı rank'larda boş olabilir

    // 2B: empty yüzlerin normal yönü çözülmez
    Vec3 en;
    label nEmpty = 0;
    for (label f = nI; f < nPhys_; ++f)
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Empty) {
            Vec3 n = m_.Sf[f] / std::max(m_.magSf[f], VSMALL);
            en += Vec3(std::fabs(n.x), std::fabs(n.y), std::fabs(n.z));
            ++nEmpty;
        }
    if (par_) {   // yön seçimi tüm rank'larda aynı olmalı (global toplam)
        std::vector<scalar> v = {en.x, en.y, en.z, scalar(nEmpty)};
        par_->gSum(v);
        en = Vec3(v[0], v[1], v[2]);
        nEmpty = label(v[3]);
    }
    if (nEmpty) {
        skipDir_ = 0;
        for (int i = 1; i < 3; ++i)
            if (en[i] > en[skipDir_]) skipDir_ = i;
    }
    // İP-3z2: çarpıklık düzeltme vektörleri. k = Cf − (C_O + (1−w)d) (Mesh::skewVec); |k|/|d| büyüdükçe Cf, P–N
    // segmentinin dışına düşer ve k·(∇U)_f doğrusal dışkestirimi güvenilmezleşir: k, yönü korunarak limit·|d|'ye kırpılır.
    // (İP-8b1: yalnız yerel iç yüzler; işlemci yüzlerinin çarpıklığı ParContext::procGeom().skewVec — sonraki paketler.)
    skewK_.assign(static_cast<size_t>(nI), Vec3());
    skewFaces_.clear();
    nSkewClipped_ = 0;
    if (cs_.num.skewCorrection)
        for (label f = 0; f < nI; ++f) {
            const Vec3& kf = m_.skewVec[f];
            if (kf.x == 0.0 && kf.y == 0.0 && kf.z == 0.0) continue;
            const scalar dk = mag(kf), dd = mag(m_.C[m_.neighbour[f]] - m_.C[m_.owner[f]]);
            const scalar kmax = cs_.num.skewLimit * dd;
            if (dk > kmax) {
                skewK_[f] = (kmax / dk) * kf;
                ++nSkewClipped_;
            } else {
                skewK_[f] = kf;
            }
            skewFaces_.push_back(f);
        }
    if (gathered_) return;
    if (!par_) {
        if (!skewFaces_.empty())
            std::printf("Çarpıklık düzeltmesi: %zu iç yüz, %ld yüzde |k| %g|d|'ye kırpıldı, sınır: %s\n", skewFaces_.size(),
                        static_cast<long>(nSkewClipped_), cs_.num.skewLimit, cs_.num.skewBound.c_str());
    } else {
        std::vector<scalar> cnt = {scalar(skewFaces_.size()), scalar(nSkewClipped_)};
        par_->gSum(cnt);
        if (cnt[0] > 0 && par_->master())
            std::printf("Çarpıklık düzeltmesi: %.0f iç yüz (işlemci yüzleri hariç), %.0f yüzde |k| %g|d|'ye kırpıldı, sınır: %s\n", cnt[0],
                        cnt[1], cs_.num.skewLimit, cs_.num.skewBound.c_str());
    }
}

// ------------------------------------------------------------------------------------------- başlangıç alanları
void Solver::initFields() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces(), nB = nF - nI;
    U.assign(static_cast<size_t>(nC), cs_.flow ? cs_.U0 : Vec3());
    if (skipDir_ >= 0)
        for (auto& u : U) u[skipDir_] = 0;
    p.assign(static_cast<size_t>(nC), cs_.p0);
    T.assign(static_cast<size_t>(nC), cs_.T0);
    Ub.assign(static_cast<size_t>(nB), Vec3());
    pb.assign(static_cast<size_t>(nB), cs_.p0);
    Tb.assign(static_cast<size_t>(nB), cs_.T0);
    qWall.assign(static_cast<size_t>(nB), 0.0);
    phi.assign(static_cast<size_t>(nF), 0.0);
    rAUV_.assign(static_cast<size_t>(nC), 0.0);
    HbyA_.assign(static_cast<size_t>(nC), Vec3());
    gradP_.assign(static_cast<size_t>(nC), Vec3());
    for (int i = 0; i < 3; ++i) gradU_[i].assign(static_cast<size_t>(nC), Vec3());
    // giriş yüzü hızları (yama alanları paralelde global toplam: kütle debisi girişi için)
    std::vector<scalar> patchArea(static_cast<size_t>(nOrigPatches_), 0.0);
    for (size_t pi = 0; pi < static_cast<size_t>(nOrigPatches_); ++pi) {
        const Patch& pt = m_.patches[pi];
        scalar area = 0;
        for (label f = pt.start; f < pt.start + pt.size; ++f) area += m_.magSf[f];
        patchArea[pi] = area;
    }
    gSum(patchArea);
    for (size_t pi = 0; pi < static_cast<size_t>(nOrigPatches_); ++pi) {
        const Patch& pt = m_.patches[pi];
        const BoundarySpec& b = cs_.boundaries[pi];
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            size_t bf = size_t(f - nI);
            if (b.thermal == ThermalBc::FixedTemperature) Tb[bf] = b.temperature;
        }
    }
    // basınç ve hız: her yamanın sınır koşulu kendi başlangıç değerini yazar (akış çözülmüyorsa hız sıfır kalır)
    PField.initBoundaryValues(pressureBcContext(), patchArea);
    if (cs_.flow) UField.initBoundaryValues(velocityBcContext(), patchArea);
    // başlangıç akıları
    for (label f = 0; f < nI; ++f) {
        Vec3 uf = m_.w[f] * U[m_.owner[f]] + (1 - m_.w[f]) * U[m_.neighbour[f]];
        phi[f] = cs_.flow ? cs_.fluid.rho * dot(uf, m_.Sf[f]) : 0.0;
    }
    // İP-8b1: işlemci yüzleri — kanonik çekirdek (global yön: sign>0 ? (yerel, halo) : (halo, yerel)); yerel yön = sign * global
    if (par_) {
        par_->haloCells(U, haloU_, partag::kInit);   // TOPLU
        for (label pf = 0; pf < par_->nProcFaces(); ++pf) {
            const label f = nPhys_ + pf;
            const ProcFaceGeom& g = par_->procGeom(pf);
            const Vec3& Ul = U[m_.owner[f]];
            const Vec3& Uh = haloU_[size_t(pf)];
            const Vec3 uf = g.sign > 0 ? g.w * Ul + (1 - g.w) * Uh : g.w * Uh + (1 - g.w) * Ul;
            const scalar phiG = cs_.flow ? cs_.fluid.rho * dot(uf, g.Sf) : 0.0;
            phi[f] = g.sign > 0 ? phiG : -phiG;
        }
    }
    computeInletFluxes();
    inflowMass_ = 0;
    for (label f = nI; f < nPhys_; ++f)
        if (phi[f] < 0) inflowMass_ -= phi[f];
    inflowMass_ = gSum(inflowMass_);
    // basınç referans hücresi: ilk hücre (yalnız sabit basınç sınırı yoksa)
    pRefCell_ = 0;
}

void Solver::computeInletFluxes() {
    const label nI = m_.nInternalFaces();
    if (!cs_.flow) {
        for (label f = nI; f < nPhys_; ++f) phi[f] = 0;
        return;
    }
    // sınır kütle akıları hızın sınır koşullarından (giriş: ρ U_giriş·S, açıklık: ρ U_P·S, diğerleri 0)
    UField.boundaryMassFlux(velocityBcContext(), U, phi);
}

void Solver::updateBoundaryValues() {
    // basınç: sabit basınçlı yamalar değişmez, diğerleri hücre değerini alır
    PField.updateBoundaryValues(pressureBcContext());
    // hız: her yamanın sınır koşulu kendi yüzlerinin Ub değerini yazar
    UField.updateBoundaryValues(velocityBcContext());
    // sıcaklık: her yamanın sınır koşulu kendi yüzlerinin Tb ve qWall değerini yazar
    TField.updateBoundaryValues(temperatureBcContext());
}

TransportBcContext<Vec3> Solver::velocityBcContext() const {
    TransportBcContext<Vec3> ctx{m_, U, phi};
    ctx.boundaryValues = &Ub;
    ctx.rho = cs_.fluid.rho;
    ctx.gammaLaminar = cs_.fluid.mu;
    ctx.turbViscosity = turbulent() ? &mutb : nullptr;
    ctx.turbFactor = 1.0;
    return ctx;
}

TransportBcContext<scalar> Solver::pressureBcContext() const {
    TransportBcContext<scalar> ctx{m_, p, phi};
    ctx.boundaryValues = &pb;
    ctx.rho = cs_.fluid.rho;
    return ctx;
}

TransportBcContext<scalar> Solver::temperatureBcContext() const {
    TransportBcContext<scalar> ctx{m_, T, phi};
    ctx.boundaryValues = &Tb;
    ctx.rho = cs_.fluid.rho;
    ctx.conductivity = cs_.fluid.k;
    ctx.cp = cs_.fluid.cp;
    ctx.wallConductivity = &kWall_;
    ctx.gammaLaminar = cs_.fluid.k / cs_.fluid.cp;
    ctx.turbViscosity = turbulent() ? &mutb : nullptr;
    ctx.turbFactor = turbulent() ? 1.0 / cs_.turb.prt : 0.0;
    return ctx;
}

// OSCAR_PROFILE=1: aşama süreleri (rank 0 ve rank'lar arası en büyük). TOPLU çağrı: paralelde tüm rank'lar çağırır.
void Solver::printPhaseTimes() {
    if (!profOn_) return;
    std::vector<scalar> v = {prof_.mom, prof_.momSolve, prof_.press, prof_.pSolve, prof_.bnd, prof_.cont, prof_.turb,
                             prof_.energy, prof_.total};
    std::vector<scalar> mx = v;
    if (par_) par_->gReduce(mx, std::vector<ReduceOp>(mx.size(), ReduceOp::Max));
    if (!master()) return;
    const char* nm[] = {"momentum (toplam)", "  momentum çözümü", "basınç (toplam)", "  basınç çözümü", "sınır güncelleme",
                        "süreklilik", "türbülans", "enerji", "iterasyon toplamı"};
    std::printf("OSCAR_PROFILE aşama süreleri [s] (%d iterasyon): rank 0 / rank'lar arası en büyük\n", iter_);
    for (size_t i = 0; i < v.size(); ++i) {
        int w = 0;   // UTF-8 görünür genişlik (Türkçe karakterler çok baytlı)
        for (const char* c = nm[i]; *c; ++c) w += (static_cast<unsigned char>(*c) & 0xC0) != 0x80;
        std::printf("  %s%*s %9.3f %9.3f\n", nm[i], std::max(0, 20 - w), "", v[i], mx[i]);
    }
}

// ------------------------------------------------------------------------------------------- ana döngü
// İP-8b5: dağıtık kontrol akışı. Yakınsama / ıraksama / durdurma kararları yalnız GLOBAL değerlerden verilir (res_.* çözücü
// kalıntıları global indirgenmiştir) ve her rank'ta aynıdır. İterasyon sonunda TEK vektör allreduce:
//   [durdur bayrağı (yalnız rank 0 stopRequested'ı çağırır: .stop dosyası), NaN/Inf bayrağı (yerel alanlar + kalıntılar),
//    yakınsama kararı (min), yakınsama kararı (max)]; son ikisi eşit değilse kalıntılar rank'larda tutarsızdır -> Error (tüm rank).
// Yazdırma yalnız rank 0; history_ her rank'ta global değerlerle tutulur. Seride (par_ == nullptr) eski davranış bit aynı.
int Solver::run(const std::function<bool()>& stopRequested) {
    auto t0 = std::chrono::steady_clock::now();
    if (!restarted_) {   // restart: sınır değerleri ve ∇p kayıttan (kesintisiz koşunun iterasyon sınırındaki durumu)
        updateBoundaryValues();
        if (cs_.flow) {
            gradGauss(p, pb, gradP_);
        }
    }
    const int nIt = iterStart_ + cs_.ctl.iterations;
    int status = 1;
    profOn_ = std::getenv("OSCAR_PROFILE") != nullptr;
    using clk = std::chrono::steady_clock;
    auto tick = [&](double& acc, clk::time_point& t) {   // OSCAR_PROFILE: son işaretten bu yana geçen süre acc'ye
        if (!profOn_) return;
        const clk::time_point n = clk::now();
        acc += std::chrono::duration<double>(n - t).count();
        t = n;
    };
    for (iter_ = iterStart_ + 1; iter_ <= nIt; ++iter_) {
        clk::time_point tp = clk::now();
        const clk::time_point tIt = tp;
        if (cs_.flow) {
            momentumPredictor();
            tick(prof_.mom, tp);
            updateBoundaryValues();
            tick(prof_.bnd, tp);
            pressureCorrector();
            tick(prof_.press, tp);
            updateBoundaryValues();
            tick(prof_.bnd, tp);
            res_.cont = continuityError();
            tick(prof_.cont, tp);
            if (turbulent()) turbulenceCorrect();
            tick(prof_.turb, tp);
        }
        if (cs_.energy) {
            energyEquation();
            updateBoundaryValues();
            tick(prof_.energy, tp);
        }
        if (profOn_) prof_.total += std::chrono::duration<double>(clk::now() - tIt).count();
        bool ok = true;
        if (cs_.flow) {
            for (int i = 0; i < 3; ++i) ok = ok && (i == skipDir_ || res_.U[i] < cs_.ctl.tolU);
            ok = ok && res_.p < cs_.ctl.tolP;
            ok = ok && res_.cont < cs_.ctl.tolCont;   // control.tolerance.continuity (bağıl kütle dengesizliği)
            if (turbulent()) ok = ok && res_.k < cs_.ctl.tolTurb && res_.omega < cs_.ctl.tolTurb;
        }
        if (cs_.energy) ok = ok && res_.T < cs_.ctl.tolT;
        char line[320];
        int n = std::snprintf(line, sizeof line, "Iter %6d", iter_);
        if (cs_.flow) {
            const char* nm[3] = {"Ux", "Uy", "Uz"};
            for (int i = 0; i < 3; ++i)
                if (i != skipDir_) n += std::snprintf(line + n, sizeof line - size_t(n), "  %s %.4e", nm[i], res_.U[i]);
            n += std::snprintf(line + n, sizeof line - size_t(n), "  p %.4e  cont %.3e  pIt %d", res_.p, res_.cont,
                               res_.pIters);
            if (turbulent())
                n += std::snprintf(line + n, sizeof line - size_t(n), "  k %.4e  omega %.4e", res_.k, res_.omega);
        }
        if (cs_.energy) n += std::snprintf(line + n, sizeof line - size_t(n), "  T %.4e", res_.T);
        history_.push_back(line);
        if (master() && (iter_ % cs_.ctl.logInterval == 0 || iter_ == 1 || ok)) {
            double el = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
            std::printf("%s  t %.1fs\n", line, el);
            std::fflush(stdout);
        }
        // sayısal patlama denetimi
        bool bad = false;
        for (int i = 0; i < 3 && cs_.flow; ++i) bad = bad || !std::isfinite(res_.U[i]);
        bad = bad || !std::isfinite(res_.p) || !std::isfinite(res_.T) || !std::isfinite(res_.k) ||
              !std::isfinite(res_.omega);
        // durdurma isteği: serideki koşullarla aynı (yakınsamayıp sürüyorsa); yalnız rank 0 sorar
        const bool convNow = ok && iter_ > 1;
        const bool stopAsked = !convNow && (cs_.flow || cs_.energy) && !(!cs_.flow && res_.T < cs_.ctl.tolT);
        if (par_) {
            for (const scalar v : T) bad = bad || !std::isfinite(v);   // yerel alan denetimi (kalıntılar sonlu kalsa da)
            for (const scalar v : p) bad = bad || !std::isfinite(v);
            bool wantStop = false;
            if (stopAsked && master() && stopRequested && !bad) wantStop = stopRequested();
            std::vector<scalar> flags = {wantStop ? 1.0 : 0.0, bad ? 1.0 : 0.0, ok ? 1.0 : 0.0, ok ? 1.0 : 0.0};
            par_->gReduce(flags, {ReduceOp::Max, ReduceOp::Max, ReduceOp::Min, ReduceOp::Max});
            if (flags[2] != flags[3]) throw Error("run: yakınsama kararı rank'lar arasında tutarsız (kalıntılar global değil)");
            bad = flags[1] > 0.5;
            if (bad) throw Error("çözüm ıraksadı (NaN/Inf). Gevşetme katsayılarını düşürün ya da ağı denetleyin.");
            if (onIteration) onIteration(iter_);
            if (convNow) {
                converged_ = true;
                status = 0;
                if (master()) std::printf("YAKINSADI: %d iterasyonda tüm kalıntılar ölçütün altında\n", iter_);
                break;
            }
            if (!cs_.flow && !cs_.energy) break;
            if (!cs_.flow && res_.T < cs_.ctl.tolT) { converged_ = true; status = 0; break; }
            if (flags[0] > 0.5) {
                if (master()) std::printf("DURDURULDU: kullanıcı isteğiyle %d. iterasyonda\n", iter_);
                status = 2;
                break;
            }
            continue;
        }
        if (bad) throw Error("çözüm ıraksadı (NaN/Inf). Gevşetme katsayılarını düşürün ya da ağı denetleyin.");
        if (onIteration) onIteration(iter_);
        if (ok && iter_ > 1) {
            converged_ = true;
            status = 0;
            std::printf("YAKINSADI: %d iterasyonda tüm kalıntılar ölçütün altında\n", iter_);
            break;
        }
        if (!cs_.flow && !cs_.energy) break;
        if (!cs_.flow && res_.T < cs_.ctl.tolT) { converged_ = true; status = 0; break; }
        if (stopRequested && stopRequested()) {
            std::printf("DURDURULDU: kullanıcı isteğiyle %d. iterasyonda\n", iter_);
            status = 2;
            break;
        }
    }
    if (iter_ > nIt) iter_ = nIt;
    printPhaseTimes();   // OSCAR_PROFILE (TOPLU: paralelde tüm rank'lar buraya gelir)
    if (master()) std::fflush(stdout);
    return status;
}

}  // namespace oscar
