// OSCAR Private — Solver: enerji denklemi (İP-8b0: solver.cpp'den mekanik taşıma, davranış değişmedi).
// Faz 0 madde 8 (1. adım): sınır katkıları sıcaklık alanının sınır koşulu nesnelerinden gelir (TField, ModelRegistry ile
// adla seçilen BoundaryCondition<scalar>); seri yol da atomiksiz "yüz-hesapla, hücre-topla" montajına geçti. Seride hücre
// listesi (CellFaceAddressing) eski saçma döngüsünün ekleme sırasıyla aynı olduğundan sonuç eskisiyle BİT AYNIDIR.
// Tüm döngüler forRange'den geçer.
// İP-8b5: dağıtık enerji denklemi. Montaj "yüz-hesapla, hücre-topla"dır: her yüz katkısı KANONİK ÇEKİRDEKLE (global yön:
// sahip/komşu = sign > 0 ? (yerel, halo) : (halo, yerel)) bir kez hesaplanır, hücreye ParContext kanonik CSR sırasıyla (global yüz artan;
// seri saçma sırası) toplanır -> köşegen / sağ taraf / satır toplamları P'den bağımsız BİT AYNI. Arayüz katsayıları
// LduMatrix::interfaces[i].coeffs[k] = A(yerel hücre, karşı hücre) (sign > 0: upper, sign < 0: lower).
//
// Halo sözleşmesi (partag::kEnergy):
//   H16  T (haloT_)            : ∇T / limit için (gradScalar(T, ...) çağrılmadan önce güncel; gradScalar paralel ise kendisi
//                                de kullanabilir). TOPLU.
//   H17  ∇T (haloGradT_), sınırlı ∇T (haloGradTL_; yalnız linearUpwind): non-ortogonal düzeltme ve ertelenmiş düzeltme için.
//                                TEK paket. TOPLU.
//   mut halosu (haloMut_) türbülans paketinden önbellekten OKUNUR (türbülanslıda boyutu nProcFaces olmalı).
#include "parallel/context/parctx.hpp"
#include "solvers/simple/solver_internal.hpp"

namespace oscar {

namespace {
// bir iç/işlemci yüzünün (GLOBAL yönde) enerji katkıları
struct EFace {
    scalar upper = 0, lower = 0;   // A(sahip, komşu), A(komşu, sahip)
    scalar dO = 0, dN = 0;         // köşegen katkıları (sahip, komşu)
    scalar corr = 0;               // non-ortogonal düzeltme (sahip +, komşu -)
    scalar dcv = 0;                // ertelenmiş linearUpwind düzeltmesi (sahip -, komşu +)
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
    // fiziksel sınır katkıları: her yamanın sıcaklık sınır koşulu kendi yüzlerini (bf = f - nI) yazar
    std::vector<BcMatrixCoeffs<scalar>> bndA(static_cast<size_t>(nPhys_ - nI));
    TField.boundaryMatrixCoeffs(temperatureBcContext(), bndA);

    std::vector<scalar> sumOff(static_cast<size_t>(nC), 0.0), offSigned;
    const bool chk = iter_ <= 1 && parCheckEnabled();
    if (chk) offSigned.assign(static_cast<size_t>(nC), 0.0);

    // ----------------------------------------------------------------- 1. yüz-hesapla (iç yüzler)
    std::vector<EFace> fe(static_cast<size_t>(nF));   // yalnız [0,nI) ve [nPhys_, nF) kullanılır
    forRange(nI, [&](label f) {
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
    }, pool_);

    // ----------------------------------------------------------------- 1b. yüz-hesapla (işlemci yüzleri, kanonik çekirdek)
    if (par_) {
        const ParContext& X = *par_;
        forRange(X.nProcFaces(), [&](label pf) {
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
        }, pool_);
        // arayüz katsayıları: A(yerel hücre, karşı hücre)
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

    // ----------------------------------------------------------------- 2. hücre-topla (CSR sırası; atomik yok)
    // Seride liste "f artan, iç yüzler sınırdan önce", paralelde "global yüz artan": ikisi de eski saçma sırasıdır.
    const GatherCsr cf = gatherCsr();
    forRange(nC, [&](label c) {
        scalar dg = M.diag[c], bc = b[c], so = 0, sg = 0;   // M.diag[c], b[c] zaten 0
        for (label q = cf.start[c]; q < cf.start[c + 1]; ++q) {
            const label f = cf.idx[q];
            const bool own = cf.sign[q] > 0;
            if (f >= nI && f < nPhys_) {
                const BcMatrixCoeffs<scalar>& r = bndA[size_t(f - nI)];
                if (r.hasDiag) dg += r.diag;
                if (r.hasSource) bc += r.source;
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
    }, pool_);
    if (cs_.heatSource != 0)
        forRange(nC, [&](label c) { b[c] += cs_.heatSource * m_.V[c] / cp; }, pool_);

    const scalar a = cs_.flow ? cs_.num.relaxT : 1.0;
    forRange(nC, [&](label c) {
        scalar d0 = M.diag[c];
        scalar d1 = std::max(std::fabs(d0), sumOff[c]) / a;
        b[c] += (d1 - d0) * T[c];
        M.diag[c] = d1;
    }, pool_);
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
