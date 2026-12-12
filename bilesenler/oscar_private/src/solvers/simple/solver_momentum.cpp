// OSCAR Private — Solver: momentum tahmincisi.
// İP-8b0: solver.cpp'den mekanik taşıma. İP-8b2: dağıtık biçim ("yüz-hesapla, hücre-topla").
//
// Halo noktaları (hepsi TOPLU, etiket partag::kMomentum; komşu başına tek ileti):
//   H1  U (haloU_) [+ türbülanslıysa mut (haloMut_)]       -> ∇U LSQ sağ tarafı, sınırlayıcı min/max, GG yedeği, μ_t,f
//   H2  ∇U (haloGradU_[3]) [+ linearUpwind ve sınırlayıcı açıksa sınırlı ∇U (gLimH[3]); kapalıysa tek kopya]
//                                                           -> non-orth düzeltme, (∇U)^T, ertelenmiş düzeltme
//   H3  çözülmüş U (haloU_)                                 -> HbyA = (b − Σ a_N U_N)/a_P (işlemci yüzü komşuları)
//   Momentum matrisi arayüzleri: LduMatrix::interfaces + setComm(comm, partag::kLdu) — dağıtık BiCGStab/GS.
// Çıkışta: haloU_ = çözülmüş U'nun halo'su, haloGradU_ = bu iterasyonun (çözüm öncesi) ∇U halo'su, haloMut_ = mut halo'su
// (türbülanslıysa). HbyA_/rAUV_ halo'ları basınç paketinindir.
//
// Toplama sırası: hücre katkıları kanonik CSR (gatherCsr) sırasıyla; serideki ayrı döngülerin her dizideki hücre-içi işlem
// sırası korunur (iç+işlemci yüzleri global yüz artan, sonra fiziksel sınır) -> seride eskisiyle, paralelde P=1 ile bit aynı.
// İşlemci yüzleri: seri iç yüz ifadesi global yönde (F = sign * phi_yerel; ProcFaceGeom w/deltaCoeff/corrVec/Sf/magSf),
// (sahip, komşu) = sign > 0 ? (yerel, halo) : (halo, yerel). Arayüz katsayısı A(yerel, karşı) = sahip rolünde üst
// (−D + min(F,0)), komşu rolünde alt (−D − max(F,0)) — seri upper/lower ile bit aynı.
//
// OSCAR_PAR_CHECK=1 ve ilk iterasyon (iter_ <= 1): "PARCHECK mom_<ad> <özet>" (global hücre sıralı FNV-1a; seride de):
//   mom_gradU{x,y,z}, mom_gLim{x,y,z} (linearUpwind), mom_diag, mom_b{x,y,z} (gevşetme sonrası, ∇p kaynağı öncesi),
//   mom_row (hücre başına köşegen dışı katsayıların kanonik CSR sıralı FNV-1a özeti: üst/alt + arayüz), mom_rAUV,
//   mom_HbyA_op (H işleci, çözüm ÖNCESİ U ile: (b − Σ a_N U⁰_N)/a_P). Çözüm sonrası alanlar (U, HbyA) blok-Jacobi
//   önkoşulu nedeniyle P'ye bağlıdır (K2) ve özetlenmez.
#include "solvers/simple/solver_internal.hpp"

#include <cstring>

#include "parallel/context/parctx.hpp"

namespace oscar {

namespace {
inline size_t z(label i) { return static_cast<size_t>(i); }
}  // namespace

// ------------------------------------------------------------------------------------------- momentum
void Solver::momentumPredictor() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const label nPF = nF - nPhys_;
    const scalar mu = cs_.fluid.mu;
    const bool lud = cs_.num.convection == "linearUpwind";
    const bool turb = turbulent();
    const bool limGrad = lud && cs_.num.limitGradients;
    const bool check = parCheckEnabled() && iter_ <= 1;
    LduMatrix& M = *MU_;
    if (par_ && !M.parallel()) {   // arayüz iskeleti (bir kez): ProcPatch sırası = pf sırası
        M.interfaces = makeInterfaces(par_->sub().procPatches);
        M.setComm(&par_->comm(), partag::kLdu);
    }
    M.zero();
    auto pcheck = [&](const std::string& nm, const auto& v) {
        if (par_) par_->parCheck(nm, v);
        else parCheckPrint(nm, serialFieldHash(v));
    };

    // ---- H1: U (+ mut) halo
    if (par_) {
        HaloPack pk(*par_, partag::kMomentum);
        pk.add(U, haloU_);
        if (turb) pk.add(mut, haloMut_);
        pk.exchange();
        if (parTestSkipHalo_ == 1 && nPF > 0) haloU_[0] = Vec3();
    }
    std::vector<scalar> b[3];
    std::vector<scalar> Uc[3], Ubc[3], Uh[3];
    std::vector<Vec3> gLim[3];
    for (int i = 0; i < 3; ++i) {
        b[i].assign(z(nC), 0.0);
        Uc[i].resize(z(nC));
        Ubc[i].resize(Ub.size());
        Uh[i].resize(z(nPF));
        for (label c = 0; c < nC; ++c) Uc[i][c] = U[c][i];
        for (size_t f = 0; f < Ub.size(); ++f) Ubc[i][f] = Ub[f][i];
        for (label pf = 0; pf < nPF; ++pf) Uh[i][z(pf)] = haloU_[z(pf)][i];
        gradScalar(Uc[i], Ubc[i], Uh[i], gradU_[i]);
        if (lud) {
            gLim[i] = gradU_[i];
            if (cs_.num.limitGradients) limit(Uc[i], Ubc[i], Uh[i], gLim[i]);
        }
    }
    // ---- H2: ∇U (+ sınırlı ∇U) halo
    std::vector<Vec3> gLimHown[3];
    const std::vector<Vec3>* gLimH[3] = {&haloGradU_[0], &haloGradU_[1], &haloGradU_[2]};
    if (par_) {
        HaloPack pk(*par_, partag::kMomentum);
        for (int i = 0; i < 3; ++i) pk.add(gradU_[i], haloGradU_[i]);
        if (limGrad)
            for (int i = 0; i < 3; ++i) {
                pk.add(gLim[i], gLimHown[i]);
                gLimH[i] = &gLimHown[i];
            }
        pk.exchange();
        if (parTestSkipHalo_ == 2 && nPF > 0) {   // test: upwind hücresi karşı rank'ta olan ilk yüzün ∇U halo'sunu atla
            label pt = 0;
            for (label pf = 0; pf < nPF; ++pf) {
                const bool own = par_->procGeom(pf).sign > 0;
                const scalar Fg = own ? phi[nPhys_ + pf] : -phi[nPhys_ + pf];
                if ((Fg >= 0) != own) { pt = pf; break; }
            }
            for (int i = 0; i < 3; ++i) {
                haloGradU_[i][z(pt)] = Vec3();
                if (limGrad) gLimHown[i][z(pt)] = Vec3();
            }
        }
    }
    if (check) {
        const char* cn[3] = {"x", "y", "z"};
        for (int i = 0; i < 3; ++i) pcheck(std::string("mom_gradU") + cn[i], gradU_[i]);
        if (lud)
            for (int i = 0; i < 3; ++i) pcheck(std::string("mom_gLim") + cn[i], gLim[i]);
    }

    // ---- yüz-hesapla: iç + işlemci yüzleri (global yön). j < nI: iç yüz f = j; aksi: işlemci yüzü f = nPhys_ + (j − nI)
    std::vector<scalar> dO(z(nF), 0.0), dN(z(nF), 0.0);   // köşegene katkı: global sahip / global komşu
    std::vector<scalar> coefU(z(nPF), 0.0), coefL(z(nPF), 0.0);   // işlemci yüzü üst/alt (global yön)
    std::vector<scalar> corrF[3], dcF[3];
    for (int i = 0; i < 3; ++i) {
        corrF[i].assign(z(nF), 0.0);
        if (lud) dcF[i].assign(z(nF), 0.0);
    }
    forRange(nI + nPF, [&](label j) {
        const bool inner = j < nI;
        const label f = inner ? j : nPhys_ + (j - nI);
        const label pf = inner ? -1 : j - nI;
        scalar w, magSf, delta, F, mutF = 0.0;
        Vec3 corrVec, Sf, Cupw;
        Vec3 gO[3], gN[3];
        const Vec3* lUpw[3] = {nullptr, nullptr, nullptr};
        if (inner) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            w = m_.w[f];
            magSf = m_.magSf[f];
            delta = m_.deltaCoeff[f];
            corrVec = m_.corrVec[f];
            Sf = m_.Sf[f];
            F = phi[f];
            mutF = mutFace(f);
            for (int e = 0; e < 3; ++e) { gO[e] = gradU_[e][o]; gN[e] = gradU_[e][n]; }
            const label upw = F >= 0 ? o : n;
            Cupw = m_.C[upw];
            if (lud)
                for (int e = 0; e < 3; ++e) lUpw[e] = &gLim[e][z(upw)];
        } else {
            const ProcFaceGeom& g = par_->procGeom(pf);
            const label cl = m_.owner[f];
            const bool own = g.sign > 0;   // yerel hücre global sahip mi
            w = g.w;
            magSf = g.magSf;
            delta = g.deltaCoeff;
            corrVec = g.corrVec;
            Sf = g.Sf;
            F = own ? phi[f] : -phi[f];
            if (turb) {
                const scalar mo = own ? mut[cl] : haloMut_[z(pf)], mn = own ? haloMut_[z(pf)] : mut[cl];
                mutF = w * mo + (1 - w) * mn;
            }
            for (int e = 0; e < 3; ++e) {
                gO[e] = own ? gradU_[e][cl] : haloGradU_[e][z(pf)];
                gN[e] = own ? haloGradU_[e][z(pf)] : gradU_[e][cl];
            }
            const bool upwLocal = (F >= 0) == own;
            Cupw = upwLocal ? m_.C[cl] : par_->nbrC()[z(pf)];
            if (lud)
                for (int e = 0; e < 3; ++e) lUpw[e] = upwLocal ? &gLim[e][z(cl)] : &(*gLimH[e])[z(pf)];
        }
        const scalar muEff = mu + mutF;
        const scalar D = muEff * magSf * delta;
        const scalar up = -D + std::min(F, 0.0), lo = -D - std::max(F, 0.0);
        if (inner) {
            M.upper[f] = up;
            M.lower[f] = lo;
        } else {
            coefU[z(pf)] = up;
            coefL[z(pf)] = lo;
        }
        dO[z(f)] = D + std::max(F, 0.0);
        dN[z(f)] = D - std::min(F, 0.0);
        const Vec3 dr = m_.Cf[f] - Cupw;
        Vec3 gfT[3];   // (∇U)_f satırları: gfT[j] = ∇U_j
        for (int e = 0; e < 3; ++e) gfT[e] = w * gO[e] + (1 - w) * gN[e];
        for (int i = 0; i < 3; ++i) {
            const Vec3& gf = gfT[i];
            scalar corr = muEff * magSf * dot(corrVec, gf);
            if (turb) {   // ∇·(μ_eff (∇U)^T): μ_t değişken olduğunda sıfır değil
                corr += muEff * (gfT[0][i] * Sf.x + gfT[1][i] * Sf.y + gfT[2][i] * Sf.z);
            }
            corrF[i][z(f)] = corr;
            if (lud) dcF[i][z(f)] = F * dot(*lUpw[i], dr);
        }
    }, pool_);
    // işlemci arayüz katsayıları: A(yerel hücre, karşı hücre)
    if (par_) {
        label pf = 0;
        for (LduInterface& itf : M.interfaces)
            for (size_t q = 0; q < itf.coeffs.size(); ++q, ++pf) {
                const bool own = par_->procGeom(pf).sign > 0;
                itf.coeffs[q] = own ? coefU[z(pf)] : coefL[z(pf)];
            }
    }
    auto offCoef = [&](label f, signed char s) -> scalar {   // A(c, karşı) — c'nin rolü s
        if (f < nI) return s > 0 ? M.upper[f] : M.lower[f];
        const size_t pf = z(f - nPhys_);
        return s > 0 ? coefU[pf] : coefL[pf];
    };

    // ---- hücre-topla: köşegen, sağ taraf, |a_N| toplamı; gevşetme (köşegen baskınlığı korunarak)
    const GatherCsr cs = gatherCsr();
    const scalar a = cs_.num.relaxU;
    // fiziksel sınır katkıları: her yamanın hız sınır koşulu kendi yüzlerini (bf = f - nI) yazar
    std::vector<BcMatrixCoeffs<Vec3>> bndA(z(nPhys_ - nI));
    UField.boundaryMatrixCoeffs(velocityBcContext(), bndA);
    forRange(nC, [&](label c) {
        scalar dg = 0.0, so = 0.0;
        scalar bc[3] = {0.0, 0.0, 0.0};
        for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
            const label f = cs.idx[q];
            const signed char s = cs.sign[q];
            if (f < nI || f >= nPhys_) {
                dg += s > 0 ? dO[z(f)] : dN[z(f)];
                for (int i = 0; i < 3; ++i) {
                    if (s > 0) bc[i] += corrF[i][z(f)];
                    else bc[i] -= corrF[i][z(f)];
                    if (lud) {
                        if (s > 0) bc[i] -= dcF[i][z(f)];
                        else bc[i] += dcF[i][z(f)];
                    }
                }
                so += std::fabs(offCoef(f, s));
                continue;
            }
            // fiziksel sınır yüzü: katkı hızın sınır koşulu nesnesinden (bndA, yukarıda hesaplandı)
            const BcMatrixCoeffs<Vec3>& r = bndA[size_t(f - nI)];
            if (r.hasDiag) dg += r.diag;
            if (r.hasSource)
                for (int i = 0; i < 3; ++i) bc[i] += r.source[i];
        }
        const scalar d0 = dg;
        const scalar d1 = std::max(std::fabs(d0), so) / a;
        for (int i = 0; i < 3; ++i) b[i][z(c)] = bc[i] + (d1 - d0) * U[c][i];
        M.diag[c] = d1;
    }, pool_);

    // H işleci: off[c] = Σ_N a_cN x_N (kanonik CSR sırası; işlemci yüzünde x_N = halo). offDiagMul + interfaceMul'un
    // bit aynı (P'den bağımsız toplama sıralı) karşılığı.
    auto hOp = [&](const std::vector<Vec3>& Ux, const std::vector<Vec3>& Uxh, std::vector<Vec3>& H) {
        H.assign(z(nC), Vec3());
        forRange(nC, [&](label c) {
            scalar off[3] = {0.0, 0.0, 0.0};
            for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
                const label f = cs.idx[q];
                if (f >= nI && f < nPhys_) continue;
                const signed char s = cs.sign[q];
                const scalar cf = offCoef(f, s);
                const Vec3& xn = f < nI ? Ux[z(s > 0 ? m_.neighbour[f] : m_.owner[f])] : Uxh[z(f - nPhys_)];
                for (int i = 0; i < 3; ++i) off[i] += cf * xn[i];
            }
            for (int i = 0; i < 3; ++i)
                H[z(c)][i] = i == skipDir_ ? 0.0 : (b[i][z(c)] - off[i]) / M.diag[c];
        }, pool_);
    };

    if (check) {
        const char* cn[3] = {"x", "y", "z"};
        pcheck("mom_diag", M.diag);
        for (int i = 0; i < 3; ++i) pcheck(std::string("mom_b") + cn[i], b[i]);
        std::vector<scalar> row(z(nC), 0.0);   // hücre başına köşegen dışı satırın özeti (bitler double'a taşınır)
        for (label c = 0; c < nC; ++c) {
            std::uint64_t h = fnv1a(nullptr, 0);
            for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
                const label f = cs.idx[q];
                if (f >= nI && f < nPhys_) continue;
                const scalar v = offCoef(f, cs.sign[q]);
                h = fnv1a(&v, sizeof v, h);
            }
            std::memcpy(&row[z(c)], &h, sizeof h);
        }
        pcheck("mom_row", row);
        std::vector<scalar> rA(z(nC));
        for (label c = 0; c < nC; ++c) rA[z(c)] = m_.V[c] / M.diag[c];
        pcheck("mom_rAUV", rA);
        std::vector<Vec3> H0;
        hOp(U, haloU_, H0);   // haloU_ = H1 (çözüm öncesi U)
        pcheck("mom_HbyA_op", H0);
    }

    // ---- çöz (basınç gradyanı kaynağıyla); paralelde dağıtık (arayüzler + global indirgemeler)
    std::vector<scalar> bb(z(nC)), x;
    for (int i = 0; i < 3; ++i) {
        if (i == skipDir_) { res_.U[i] = 0; continue; }
        for (label c = 0; c < nC; ++c) bb[c] = b[i][c] - gradP_[c][i] * m_.V[c];
        x = Uc[i];
        const auto ts = std::chrono::steady_clock::now();
        SolveStats st = M.solve(x, bb, cs_.num.solU);
        if (profOn_) prof_.momSolve += std::chrono::duration<double>(std::chrono::steady_clock::now() - ts).count();
        res_.U[i] = st.initialResidual;
        for (label c = 0; c < nC; ++c) U[c][i] = x[c];
    }
    // ---- H3: çözülmüş U halo; HbyA = (b − Σ a_N U_N) / a_P,  rAUV = V / a_P
    if (par_) {
        par_->haloCells(U, haloU_, partag::kMomentum);
        if (parTestSkipHalo_ == 3 && nPF > 0) haloU_[0] = Vec3();
    }
    hOp(U, haloU_, HbyA_);
    for (label c = 0; c < nC; ++c) rAUV_[c] = m_.V[c] / M.diag[c];
    if (cs_.num.simplec) {
        // SIMPLEC (Van Doormaal & Raithby 1984): komşu düzeltmeleri ihmal edilmez, yaklaşık olarak hücreninkine eşit
        // alınır -> basınç denklemi katsayısı V / (a_P + Σ a_N) (a_N < 0). HbyA bu farkı eski ∇p ile taşır:
        //   HbyA <- HbyA − (V/a_P − V/ã_P) ∇p,   rAU <- V/ã_P,   ã_P = a_P + Σ a_N
        // Böylece basınç düzeltici (seri ve paralel) değişmeden kullanılır; yakınsamada U = HbyA − rAU ∇p aynı kalır.
        // ã_P >= 0.1 a_P kırpması: gevşetmesiz (U 1.0) momentumda ã_P -> 0 olmasın.
        forRange(nC, [&](label c) {
            scalar sOff = 0.0;
            for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
                const label f = cs.idx[q];
                if (f >= nI && f < nPhys_) continue;
                sOff += offCoef(f, cs.sign[q]);
            }
            const scalar aT = std::max(M.diag[c] + sOff, 0.1 * M.diag[c]);
            const scalar rAt = m_.V[c] / aT;
            const scalar dr = rAUV_[c] - rAt;
            for (int i = 0; i < 3; ++i)
                if (i != skipDir_) HbyA_[z(c)][i] -= dr * gradP_[c][i];
            rAUV_[c] = rAt;
        }, pool_);
    }
}

}  // namespace oscar
