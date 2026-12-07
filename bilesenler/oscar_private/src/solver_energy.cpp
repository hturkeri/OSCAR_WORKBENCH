// OSCAR Private — Solver: enerji denklemi (İP-8b0: solver.cpp'den mekanik taşıma, davranış değişmedi).
// İP-8b5: dağıtık enerji denklemi. Seri (par_ == nullptr) yol eskisiyle BİT AYNI (aynı işlemler aynı sırada, yüz döngüsünde
// saçma). Paralel yolda montaj "yüz-hesapla, hücre-topla"dır: her yüz katkısı KANONİK ÇEKİRDEKLE (global yön: sahip/komşu =
// sign > 0 ? (yerel, halo) : (halo, yerel)) bir kez hesaplanır, hücreye ParContext kanonik CSR sırasıyla (global yüz artan;
// seri saçma sırası) toplanır -> köşegen / sağ taraf / satır toplamları P'den bağımsız BİT AYNI. Arayüz katsayıları
// LduMatrix::interfaces[i].coeffs[k] = A(yerel hücre, karşı hücre) (sign > 0: upper, sign < 0: lower).
//
// Halo sözleşmesi (partag::kEnergy):
//   H16  T (haloT_)            : ∇T / limit için (gradScalar(T, ...) çağrılmadan önce güncel; gradScalar paralel ise kendisi
//                                de kullanabilir). TOPLU.
//   H17  ∇T (haloGradT_), sınırlı ∇T (haloGradTL_; yalnız linearUpwind): non-ortogonal düzeltme ve ertelenmiş düzeltme için.
//                                TEK paket. TOPLU.
//   mut halosu (haloMut_) türbülans paketinden önbellekten OKUNUR (türbülanslıda boyutu nProcFaces olmalı).
#include "parctx.hpp"
#include "solver_internal.hpp"

namespace oscar {

namespace {
// bir iç/işlemci yüzünün (GLOBAL yönde) enerji katkıları
struct EFace {
    scalar upper = 0, lower = 0;   // A(sahip, komşu), A(komşu, sahip)
    scalar dO = 0, dN = 0;         // köşegen katkıları (sahip, komşu)
    scalar corr = 0;               // non-ortogonal düzeltme (sahip +, komşu -)
    scalar dcv = 0;                // ertelenmiş linearUpwind düzeltmesi (sahip -, komşu +)
};
// bir fiziksel sınır yüzünün katkısı (yalnız uygulananlar eklenir: seri ile aynı işlem dizisi)
struct EBnd {
    bool hd = false, hb = false;
    scalar d = 0, bb = 0;
};
}  // namespace

// ------------------------------------------------------------------------------------------- enerji
void Solver::energyEquation() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar G = cs_.fluid.k / cs_.fluid.cp;
    const scalar prtInv = turbulent() ? 1.0 / cs_.turb.prt : 0.0;
    const bool lud = cs_.num.convection == "linearUpwind" && cs_.flow;
    const scalar cp = cs_.fluid.cp;
    LduMatrix& M = *MT_;
    if (par_ && M.comm() == nullptr) {   // paralel: arayüz iskeleti + iletişim (bir kez)
        M.interfaces = makeInterfaces(par_->sub().procPatches);
        M.setComm(&par_->comm(), partag::kLdu);
    }
    M.zero();
    std::vector<scalar> b(static_cast<size_t>(nC), 0.0);
    std::vector<Vec3> gT, gL;
    if (par_) {
        if (turbulent() && haloMut_.size() != size_t(par_->nProcFaces()))
            throw Error("energyEquation: haloMut_ işlemci yüzü sayısına uymuyor (türbülans paketi halosu güncel olmalı)");
        par_->haloCells(T, haloT_, partag::kEnergy);   // H16
    }
    gradScalar(T, Tb, gT);
    if (lud) {
        gL = gT;
        if (cs_.num.limitGradients) limit(T, Tb, gL);
    }
    if (par_) {   // H17: ∇T ve sınırlı ∇T tek pakette
        HaloPack pk(*par_, partag::kEnergy);
        pk.add(gT, haloGradT_);
        if (lud) pk.add(gL, haloGradTL_);
        pk.exchange();
    }

    // yüz çekirdeği (global yönde): F = kütle akısı (sahip -> komşu), Gf = yüz iletkenliği
    auto faceK = [&](scalar F, scalar Gf, scalar magSf, scalar dcoef, const Vec3& corrVec, scalar w, const Vec3& gTo,
                     const Vec3& gTn) {
        EFace e;
        const scalar D = Gf * magSf * dcoef;
        e.upper = -D + std::min(F, 0.0);
        e.lower = -D - std::max(F, 0.0);
        e.dO = D + std::max(F, 0.0);
        e.dN = D - std::min(F, 0.0);
        e.corr = Gf * magSf * dot(corrVec, w * gTo + (1 - w) * gTn);
        return e;
    };
    // fiziksel sınır çekirdeği
    auto bndK = [&](label f) {
        EBnd r;
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        const scalar F = phi[f];
        // duvar: Jayatilleke efektif iletkenliği (laminerde kWall_ = k, yani G); diğer sınırlar: G + μ_t/Pr_t
        const scalar Gb = bs.flow == FlowBc::Wall ? kWall_[bf] / cp : G + (turbulent() ? mutb[bf] * prtInv : 0.0);
        const scalar D = Gb * m_.magSf[f] * m_.deltaCoeff[f];
        switch (bs.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet:
                r.hd = r.hb = true;
                r.d = D + std::max(F, 0.0);
                r.bb = (D - std::min(F, 0.0)) * bs.temperature;
                break;
            case FlowBc::Pressure:
                if (F >= 0) { r.hd = true; r.d = F; }
                else { r.hb = true; r.bb = -(F * bs.temperature); }
                break;
            case FlowBc::Wall:
                switch (bs.thermal) {
                    case ThermalBc::Adiabatic: break;
                    case ThermalBc::FixedTemperature:
                        r.hd = r.hb = true;
                        r.d = D;
                        r.bb = D * bs.temperature;
                        break;
                    case ThermalBc::HeatFlux:
                        r.hb = true;
                        r.bb = bs.heatFlux * m_.magSf[f] / cp;
                        break;
                    case ThermalBc::Convection: {
                        scalar ue = 1.0 / (1.0 / std::max(bs.htc, VSMALL) + m_.wallDist[f] / kWall_[bf]);
                        r.hd = r.hb = true;
                        r.d = ue * m_.magSf[f] / cp;
                        r.bb = ue * m_.magSf[f] / cp * bs.tInf;
                        break;
                    }
                }
                break;
            default: break;
        }
        return r;
    };

    std::vector<scalar> sumOff(static_cast<size_t>(nC), 0.0), offSigned;
    const bool chk = iter_ <= 1 && parCheckEnabled();
    if (chk) offSigned.assign(static_cast<size_t>(nC), 0.0);

    if (!par_) {
        // ----------------------------------------------------------------- seri: yüz döngüsünde saçma (eski yol, bit aynı)
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            const scalar Gf = G + mutFace(f) * prtInv;
            const scalar F = phi[f];
            const EFace e = faceK(F, Gf, m_.magSf[f], m_.deltaCoeff[f], m_.corrVec[f], m_.w[f], gT[o], gT[n]);
            M.upper[f] = e.upper;
            M.lower[f] = e.lower;
            M.diag[o] += e.dO;
            M.diag[n] += e.dN;
            b[o] += e.corr;
            b[n] -= e.corr;
            if (lud) {
                const label upw = F >= 0 ? o : n;
                scalar dc = F * dot(gL[upw], m_.Cf[f] - m_.C[upw]);
                b[o] -= dc;
                b[n] += dc;
            }
        }
        for (label f = nI; f < nPhys_; ++f) {
            const label c = m_.owner[f];
            const EBnd r = bndK(f);
            if (r.hd) M.diag[c] += r.d;
            if (r.hb) b[c] += r.bb;
        }
        if (cs_.heatSource != 0)
            for (label c = 0; c < nC; ++c) b[c] += cs_.heatSource * m_.V[c] / cp;
        for (label f = 0; f < nI; ++f) {
            sumOff[m_.owner[f]] += std::fabs(M.upper[f]);
            sumOff[m_.neighbour[f]] += std::fabs(M.lower[f]);
        }
        if (chk)
            for (label f = 0; f < nI; ++f) {
                offSigned[m_.owner[f]] += M.upper[f];
                offSigned[m_.neighbour[f]] += M.lower[f];
            }
    } else {
        // ----------------------------------------------------------------- paralel: yüz-hesapla, hücre-topla (kanonik CSR)
        const ParContext& X = *par_;
        std::vector<EFace> fe(static_cast<size_t>(nF));   // yalnız [0,nI) ve [nPhys_, nF) kullanılır
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            const scalar Gf = G + mutFace(f) * prtInv;
            const scalar F = phi[f];
            EFace e = faceK(F, Gf, m_.magSf[f], m_.deltaCoeff[f], m_.corrVec[f], m_.w[f], gT[o], gT[n]);
            if (lud) {
                const label upw = F >= 0 ? o : n;
                e.dcv = F * dot(gL[upw], m_.Cf[f] - m_.C[upw]);
            }
            M.upper[f] = e.upper;
            M.lower[f] = e.lower;
            fe[size_t(f)] = e;
        }
        for (label pf = 0; pf < X.nProcFaces(); ++pf) {
            const label f = nPhys_ + pf;
            const ProcFaceGeom& g = X.procGeom(pf);
            const label c = m_.owner[f];
            const bool lo = g.sign > 0;   // yerel hücre global sahip mi
            const size_t ph = size_t(pf);
            scalar mO = 0, mN = 0;
            if (turbulent()) {
                mO = lo ? mut[c] : haloMut_[ph];
                mN = lo ? haloMut_[ph] : mut[c];
            }
            const scalar Gf = G + (turbulent() ? g.w * mO + (1 - g.w) * mN : 0.0) * prtInv;
            const scalar F = lo ? phi[f] : -phi[f];   // global yönde akı
            const Vec3& gTo = lo ? gT[c] : haloGradT_[ph];
            const Vec3& gTn = lo ? haloGradT_[ph] : gT[c];
            EFace e = faceK(F, Gf, g.magSf, g.deltaCoeff, g.corrVec, g.w, gTo, gTn);
            if (lud) {
                const bool upwOwner = F >= 0;
                const bool upwLocal = upwOwner == lo;
                const Vec3& gu = upwLocal ? gL[c] : haloGradTL_[ph];
                const Vec3& Cu = upwLocal ? m_.C[c] : X.nbrC()[ph];
                e.dcv = F * dot(gu, m_.Cf[f] - Cu);
            }
            fe[size_t(f)] = e;
        }
        // arayüz katsayıları: A(yerel hücre, karşı hücre)
        {
            size_t pf0 = 0;
            for (size_t i = 0; i < M.interfaces.size(); ++i) {
                LduInterface& itf = M.interfaces[i];
                for (size_t kf = 0; kf < itf.faceCells.size(); ++kf) {
                    const label f = nPhys_ + label(pf0 + kf);
                    itf.coeffs[kf] = X.procGeom(label(pf0 + kf)).sign > 0 ? fe[size_t(f)].upper : fe[size_t(f)].lower;
                }
                pf0 += itf.faceCells.size();
            }
        }
        const std::vector<label>& cs0 = X.cellFaceStart();
        const std::vector<label>& cfi = X.cellFaceIdx();
        const std::vector<signed char>& cfs = X.cellFaceSign();
        for (label c = 0; c < nC; ++c) {
            scalar dg = 0, bc = 0, so = 0, sg = 0;   // M.diag[c], b[c] zaten 0: yerel kopya, sonunda yazılır
            dg = M.diag[c];
            bc = b[c];
            for (label q = cs0[size_t(c)]; q < cs0[size_t(c) + 1]; ++q) {
                const label f = cfi[size_t(q)];
                const bool own = cfs[size_t(q)] > 0;
                if (f >= nI && f < nPhys_) {
                    const EBnd r = bndK(f);
                    if (r.hd) dg += r.d;
                    if (r.hb) bc += r.bb;
                    continue;
                }
                const EFace& e = fe[size_t(f)];
                if (own) {
                    dg += e.dO;
                    bc += e.corr;
                    if (lud) bc -= e.dcv;
                    so += std::fabs(e.upper);
                    sg += e.upper;
                } else {
                    dg += e.dN;
                    bc -= e.corr;
                    if (lud) bc += e.dcv;
                    so += std::fabs(e.lower);
                    sg += e.lower;
                }
            }
            M.diag[c] = dg;
            b[c] = bc;
            sumOff[size_t(c)] = so;
            if (chk) offSigned[size_t(c)] = sg;
        }
        if (cs_.heatSource != 0)
            for (label c = 0; c < nC; ++c) b[c] += cs_.heatSource * m_.V[c] / cp;
    }

    const scalar a = cs_.flow ? cs_.num.relaxT : 1.0;
    for (label c = 0; c < nC; ++c) {
        scalar d0 = M.diag[c];
        scalar d1 = std::max(std::fabs(d0), sumOff[c]) / a;
        b[c] += (d1 - d0) * T[c];
        M.diag[c] = d1;
    }
    if (chk) {   // OSCAR_PAR_CHECK=1: ilk iterasyonda enerji matrisinin hücre özetleri (P'den bağımsız bit aynı olmalı)
        auto pc = [&](const char* nm, const std::vector<scalar>& v) {
            if (par_) par_->parCheck(nm, v);
            else parCheckPrint(nm, serialFieldHash(v));
        };
        pc("energy_diag", M.diag);
        pc("energy_rhs", b);
        pc("energy_offabs", sumOff);
        pc("energy_offsigned", offSigned);
    }
    bool sym = !cs_.flow;
    SolveStats st;
    if (sym) {
        M.symmetric = true;
        // saf iletim: simetrik -> GAMG (paralelde A.parallel(): dağıtık GAMG; gamgT_ yalnız bu matrisi görür)
        st = gamgT_.solve(M, T, b, SolverControls{"PCG", 1e-14, 0.0, 500});
    } else {
        M.symmetric = false;
        st = M.solve(T, b, cs_.num.solT);
    }
    res_.T = st.initialResidual;
}

}  // namespace oscar
