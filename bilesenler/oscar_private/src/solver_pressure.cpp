// OSCAR Private — Solver: çarpıklık düzeltmesi, basınç düzeltici, süreklilik (İP-8b0: solver.cpp'den mekanik taşıma).
//
// İP-8b3 — dağıtık SIMPLE basınç adımı (par_ != nullptr). Seri yol (par_ == nullptr) DEĞİŞMEDİ (I1: çıktılar bit aynı).
// Paralel yol "yüz-hesapla, hücre-topla": yüz büyüklükleri (iç + işlemci yüzleri kanonik çekirdekle GLOBAL yönde) önce
// yüz dizilerine yazılır, sonra hücre başına ParContext kanonik CSR sırasıyla (= seri saçma sırası) toplanır. Böylece
// phiHbyA, köşegen, iç/arayüz katsayıları, b0, ∇p (Green–Gauss), divPhiCell hücre bazında seriyle BİT AYNIDIR; yalnız
// doğrusal çözüm (dağıtık GAMG/PCG) farklı bitler üretir (K2).
// Halo noktaları (hepsi partag::kPressure = 7302, toplu):
//   H4+H6  U, HbyA_, rAUV_, gradP_ -> haloU_, haloHbyA_, haloRAUV_, haloGradP_ (tek paket, düzeltici başında)
//   H5     (skewBound == "neighbours" ve herhangi bir rank'ta çarpık işlemci yüzü) yerel lo/hi -> komşu lo/hi;
//          çarpık işlemci yüzünde ∇U komşu değeri: haloGradU_ (İP-8b2 H2: momentumPredictor gradU_ ile birlikte doldurur);
//          herhangi bir rank'ta boyutu nProcFaces değilse burada yerel geçici diziye değiş tokuş edilir (yedek)
//   H7     her doğrusal çözümden sonra pNew
//   H8     non-orth ara düzelticide gradGauss(pNew) sonrası gp
//   H9     gevşetilmiş p -> haloP_ (∇p ve sonraki paketler için)
// LduMatrix: MP_->interfaces = makeInterfaces(procPatches) (arayüz i yüz k <-> pf = Σ_{j<i} boyut_j + k), setComm(kLdu);
// arayüz katsayısı -a (iç yüz upper/lower ile aynı işaret). OSCAR_PAR_CHECK=1: p_phiHbyA, p_offdiag (hücre başına yüz
// değeri parmak izi), p_diag, p_b0 (hücre alanı), p_phi_antisim (işlemci yüzü antisimetri uyumsuzluk sayısı) PARCHECK
// satırları her basınç düzelticisinde (seri yolda da aynı tanımla) basılır ve pCheckLog_'a eklenir.
#include "solver_internal.hpp"

#include <cstring>

#include "parctx.hpp"

namespace oscar {

namespace {
inline size_t zs(label i) { return static_cast<size_t>(i); }

inline scalar hashAsScalar(std::uint64_t h) {
    scalar v;
    std::memcpy(&v, &h, sizeof v);
    return v;
}

// Hücre başına yüz değeri parmak izi (seri): hücrenin yüzleri global yüz artan (seride iç < sınır kendiliğinden),
// v[f] GLOBAL yönde; withPhys=false ise yalnız iç yüzler. FNV-1a özeti double bitleri olarak saklanır.
std::vector<scalar> faceFingerprintSerial(const Mesh& m, const std::vector<scalar>& v, bool withPhys) {
    const label nI = m.nInternalFaces();
    std::vector<scalar> out(zs(m.nCells));
    std::vector<label> fs;
    std::vector<scalar> seq;
    for (label c = 0; c < m.nCells; ++c) {
        fs = m.cellFaces[zs(c)];
        std::sort(fs.begin(), fs.end());
        seq.clear();
        for (label f : fs)
            if (f < nI || withPhys) seq.push_back(v[zs(f)]);
        out[zs(c)] = hashAsScalar(fnv1a(seq.data(), seq.size() * sizeof(scalar)));
    }
    return out;
}

// Aynı tanım, paralel: kanonik CSR sırası (global yüz artan, iç/işlemci < fiziksel sınır); v[f] iç ve işlemci yüzlerinde
// GLOBAL yönde. Bit aynı değerler -> globalHash ile seri faceFingerprintSerial özetiyle aynı.
std::vector<scalar> faceFingerprintPar(const ParContext& X, const std::vector<scalar>& v, bool withPhys) {
    const Mesh& m = X.mesh();
    const label nI = m.nInternalFaces(), nPh = X.nPhysFaces();
    const auto& st = X.cellFaceStart();
    const auto& ix = X.cellFaceIdx();
    std::vector<scalar> out(zs(m.nCells));
    std::vector<scalar> seq;
    for (label c = 0; c < m.nCells; ++c) {
        seq.clear();
        for (label q = st[zs(c)]; q < st[zs(c) + 1]; ++q) {
            const label f = ix[zs(q)];
            if (f < nI || f >= nPh || withPhys) seq.push_back(v[zs(f)]);
        }
        out[zs(c)] = hashAsScalar(fnv1a(seq.data(), seq.size() * sizeof(scalar)));
    }
    return out;
}
}  // namespace

// ------------------------------------------------------------------------------------------- çarpıklık düzeltmesi
// İP-3z2: iç yüz başına (HbyA)_f düzeltmesi δ = k_lim·(∇U)_f (k_lim: kurucuda kırpılmış k). bound != none ise δ bileşen
// bazında, düzeltilmiş yüz hızı U_lin + δ belirlenen aralıkta kalacak şekilde kesilir:
//   cell       [min(U_P, U_N), max(U_P, U_N)]
//   neighbours P ve N hücreleri ile tüm yüz komşuları (sınır yüz değerleri dahil) üzerindeki [min, max]
// (∇U momentum adımındaki sınırlandırılmamış LSQ gradyanı; U güncel momentum tahmini.) Düzeltilecek yüz yoksa boş döner.
//
// İP-8b3 paralel: dönüş boyutu nFaces (iç + işlemci yüzleri; fiziksel yüzler 0). Herhangi bir rank'ta çarpık yüz varsa
// (skewAny_, global) TÜM rank'larda dolu döner (seride tüm iç yüzlere "+= 0" uygulanır; ±0 bitleri seriyle aynı kalsın).
// lo/hi hücre başına kanonik CSR sırasıyla (seri güncelleme sırası) kurulur; işlemci yüzü komşusu haloU_ (H4).
// İşlemci yüzünde δ GLOBAL yönde (sahip, komşu) = sign>0 ? (yerel, halo) : (halo, yerel) ile hesaplanır; δ bir hız
// düzeltmesidir (yöne bağlı değil), iki tarafta bit aynı. Önkoşul: setupPressurePar() ve H4 yapılmış olmalı.
std::vector<Vec3> Solver::skewCorrection() const {
    std::vector<Vec3> d;
    if (par_) {
        if (!skewAny_) return d;
        const ParContext& X = *par_;
        const label nI = m_.nInternalFaces(), nF = m_.nFaces(), nP = X.nProcFaces();
        d.assign(zs(nF), Vec3());
        const std::string& bound = cs_.num.skewBound;
        const bool nbrs = bound == "neighbours";
        std::vector<Vec3> lo, hi, loH, hiH;
        if (nbrs) {
            lo = U;
            hi = U;
            const auto& st = X.cellFaceStart();
            const auto& ix = X.cellFaceIdx();
            for (label c = 0; c < m_.nCells; ++c) {
                Vec3& l = lo[zs(c)];
                Vec3& h = hi[zs(c)];
                for (label q = st[zs(c)]; q < st[zs(c) + 1]; ++q) {
                    const label f = ix[zs(q)];
                    const Vec3& v = f < nI ? U[zs(m_.owner[zs(f)] == c ? m_.neighbour[zs(f)] : m_.owner[zs(f)])]
                                    : f >= nPhys_ ? haloU_[zs(f - nPhys_)] : Ub[zs(f - nI)];
                    for (int i = 0; i < 3; ++i) {
                        l[i] = std::min(l[i], v[i]);
                        h[i] = std::max(h[i], v[i]);
                    }
                }
            }
            if (skewProcAny_) HaloPack(X, partag::kPressure).add(lo, loH).add(hi, hiH).exchange();   // H5
        }
        // ∇U komşu değerleri (çarpık işlemci yüzleri): İP-8b2 haloGradU_ ya da yedek değiş tokuş (karar global)
        std::vector<Vec3> gH[3];
        const std::vector<Vec3>* gUH[3] = {&haloGradU_[0], &haloGradU_[1], &haloGradU_[2]};
        if (skewProcAny_) {
            bool have = true;
            for (int i = 0; i < 3; ++i) have = have && label(haloGradU_[i].size()) == nP;
            if (X.gMin(have ? 1.0 : 0.0) < 0.5) {
                HaloPack(X, partag::kPressure).add(gradU_[0], gH[0]).add(gradU_[1], gH[1]).add(gradU_[2], gH[2]).exchange();
                for (int i = 0; i < 3; ++i) gUH[i] = &gH[i];
            }
        }
        auto clampDel = [&](Vec3& del, scalar w, const Vec3& UO, const Vec3& UN, const Vec3* loO, const Vec3* loN,
                            const Vec3* hiO, const Vec3* hiN) {
            if (bound == "none") return;
            for (int i = 0; i < 3; ++i) {
                const scalar ul = w * UO[i] + (1 - w) * UN[i];
                scalar a, b;
                if (bound == "cell") {
                    a = std::min(UO[i], UN[i]);
                    b = std::max(UO[i], UN[i]);
                } else {
                    a = std::min((*loO)[i], (*loN)[i]);
                    b = std::max((*hiO)[i], (*hiN)[i]);
                }
                del[i] = std::min(std::max(ul + del[i], a), b) - ul;
            }
        };
        for (label f : skewFaces_) {
            const label o = m_.owner[zs(f)], n = m_.neighbour[zs(f)];
            const scalar w = m_.w[zs(f)];
            const Vec3& kv = skewK_[zs(f)];
            Vec3 del;
            for (int i = 0; i < 3; ++i) del[i] = dot(w * gradU_[i][zs(o)] + (1 - w) * gradU_[i][zs(n)], kv);
            clampDel(del, w, U[zs(o)], U[zs(n)], nbrs ? &lo[zs(o)] : nullptr, nbrs ? &lo[zs(n)] : nullptr,
                     nbrs ? &hi[zs(o)] : nullptr, nbrs ? &hi[zs(n)] : nullptr);
            d[zs(f)] = del;
        }
        for (label pf : skewProcFaces_) {
            const ProcFaceGeom& g = X.procGeom(pf);
            const label c = X.procFaceCell()[zs(pf)];
            const bool own = g.sign > 0;
            const size_t ip = zs(pf), ic = zs(c);
            const scalar w = g.w;
            const Vec3& kv = skewKProc_[ip];
            Vec3 del;
            for (int i = 0; i < 3; ++i) {
                const Vec3& gl = gradU_[i][ic];
                const Vec3& gh = (*gUH[i])[ip];
                del[i] = dot(w * (own ? gl : gh) + (1 - w) * (own ? gh : gl), kv);
            }
            const Vec3& Ul = U[ic];
            const Vec3& Uh = haloU_[ip];
            clampDel(del, w, own ? Ul : Uh, own ? Uh : Ul, nbrs ? (own ? &lo[ic] : &loH[ip]) : nullptr,
                     nbrs ? (own ? &loH[ip] : &lo[ic]) : nullptr, nbrs ? (own ? &hi[ic] : &hiH[ip]) : nullptr,
                     nbrs ? (own ? &hiH[ip] : &hi[ic]) : nullptr);
            d[zs(nPhys_ + pf)] = del;
        }
        return d;
    }
    if (skewFaces_.empty()) return d;
    const label nI = m_.nInternalFaces();
    d.assign(static_cast<size_t>(nI), Vec3());
    const std::string& bound = cs_.num.skewBound;
    std::vector<Vec3> lo, hi;
    if (bound == "neighbours") {
        lo = U;
        hi = U;
        auto upd = [](Vec3& l, Vec3& h, const Vec3& v) {
            for (int i = 0; i < 3; ++i) {
                l[i] = std::min(l[i], v[i]);
                h[i] = std::max(h[i], v[i]);
            }
        };
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            upd(lo[o], hi[o], U[n]);
            upd(lo[n], hi[n], U[o]);
        }
        for (label f = nI; f < nPhys_; ++f) {
            const label c = m_.owner[f];
            upd(lo[c], hi[c], Ub[size_t(f - nI)]);
        }
    }
    for (label f : skewFaces_) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        const scalar w = m_.w[f];
        const Vec3& kv = skewK_[f];
        Vec3 del;
        for (int i = 0; i < 3; ++i) del[i] = dot(w * gradU_[i][o] + (1 - w) * gradU_[i][n], kv);
        if (bound != "none") {
            for (int i = 0; i < 3; ++i) {
                const scalar ul = w * U[o][i] + (1 - w) * U[n][i];
                scalar a, b;
                if (bound == "cell") {
                    a = std::min(U[o][i], U[n][i]);
                    b = std::max(U[o][i], U[n][i]);
                } else {
                    a = std::min(lo[o][i], lo[n][i]);
                    b = std::max(hi[o][i], hi[n][i]);
                }
                del[i] = std::min(std::max(ul + del[i], a), b) - ul;
            }
        }
        d[size_t(f)] = del;
    }
    return d;
}

// ------------------------------------------------------------------------------------------- basınç düzeltme
void Solver::pressureCorrector() {
    if (par_) {
        pressureCorrectorPar();
        return;
    }
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar rho = cs_.fluid.rho;
    LduMatrix& M = *MP_;
    M.zero();
    std::vector<scalar> phiHbyA(static_cast<size_t>(nF), 0.0), aF(static_cast<size_t>(nF), 0.0), rAUf(static_cast<size_t>(nI));
    std::vector<scalar> b0(static_cast<size_t>(nC), 0.0);
    const std::vector<Vec3> skewCorr = skewCorrection();
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        const scalar w = m_.w[f];
        // Çarpıklık düzeltmesi: HbyA yüz MERKEZİNE taşınır, (HbyA)_f = enterpolasyon + k·(∇U)_f. Düzeltmesiz doğrusal
        // enterpolasyon değeri P-N doğrusu üzerindeki x_i noktasında verir; çarpık yüzde (Cf ≠ x_i) akı k·∇u kadar
        // hatalıdır ve bu, ağ incelince KÜÇÜLMEYEN (hacme oranla O(1)) bir süreklilik hatası doğurur. Basınç denklemi bunu
        // hücre-ölçekli salınımlı bir basınç kipiyle (zikzak ağda sütun-sütun ±, y'de doğrusal) giderir; bu kip Green–Gauss
        // ∇p'ye düzgün bir sahte x bileşeni ekler ve dp/dx'i bozar (Poiseuille zikzak 25°: 100x20 %55 -> 400x80 %82,
        // ağ inceldikçe artan).
        // ∇U: momentumPredictor'daki LSQ gradyanı (yakınsamada güncel alanınki). rAU∇p kısmına düzeltme gerekmez:
        // Rhie–Chow terimi doğrusal p için zaten sıfırdır. Dik/düzgün ağlarda skewVec = 0 (davranış değişmez).
        // Sınırlayıcı (İP-3z2): bkz. skewCorrection().
        Vec3 hf = w * HbyA_[o] + (1 - w) * HbyA_[n];
        if (!skewCorr.empty()) hf += skewCorr[size_t(f)];
        phiHbyA[f] = rho * dot(hf, m_.Sf[f]);
        rAUf[f] = w * rAUV_[o] + (1 - w) * rAUV_[n];
        const scalar a = rho * rAUf[f] * m_.magSf[f] * m_.deltaCoeff[f];
        aF[f] = a;
        M.upper[f] = M.lower[f] = -a;
        M.diag[o] += a;
        M.diag[n] += a;
        b0[o] -= phiHbyA[f];
        b0[n] += phiHbyA[f];
    }
    for (label f = nI; f < nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        const label c = m_.owner[f];
        switch (bs.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet: phiHbyA[f] = rho * dot(Ub[bf], m_.Sf[f]); break;
            case FlowBc::Pressure: {
                phiHbyA[f] = rho * dot(HbyA_[c], m_.Sf[f]);
                const scalar a = rho * rAUV_[c] * m_.magSf[f] * m_.deltaCoeff[f];
                aF[f] = a;
                M.diag[c] += a;
                b0[c] += a * bs.pressure;
                break;
            }
            default: phiHbyA[f] = 0; break;
        }
        b0[c] -= phiHbyA[f];
    }
    if (!hasPressureBc_) {
        b0[pRefCell_] += M.diag[pRefCell_] * cs_.p0;
        M.diag[pRefCell_] += M.diag[pRefCell_];
    }
    if (parCheckEnabled()) {   // İP-8b3: seri başvuru özetleri (yalnız OSCAR_PAR_CHECK=1; sayısal durumu değiştirmez)
        std::vector<scalar> off(static_cast<size_t>(nF), 0.0);
        for (label f = 0; f < nI; ++f) off[f] = M.upper[f];
        const std::pair<const char*, std::uint64_t> hs[4] = {
            {"p_phiHbyA", serialFieldHash(faceFingerprintSerial(m_, phiHbyA, true))},
            {"p_offdiag", serialFieldHash(faceFingerprintSerial(m_, off, false))},
            {"p_diag", serialFieldHash(M.diag)},
            {"p_b0", serialFieldHash(b0)}};
        for (const auto& h : hs) {
            pCheckLog_.push_back({h.first, h.second});
            parCheckPrint(h.first, h.second);
        }
    }
    std::vector<scalar> pNew(p), bb(static_cast<size_t>(nC)), nonOrth(static_cast<size_t>(nI), 0.0), pbNew(pb);
    std::vector<Vec3> gp = gradP_;
    const int nCorr = std::max(0, cs_.num.nonOrthCorrectors);
    for (int ic = 0; ic <= nCorr; ++ic) {
        bb = b0;
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            const scalar w = m_.w[f];
            Vec3 gf = w * gp[o] + (1 - w) * gp[n];
            nonOrth[f] = rho * rAUf[f] * m_.magSf[f] * dot(m_.corrVec[f], gf);
            bb[o] += nonOrth[f];
            bb[n] -= nonOrth[f];
        }
        SolveStats st = solvePressure(M, pNew, bb);   // İP-8b1: tek noktadan basınç çözümü
        if (ic == 0) { res_.p = st.initialResidual; res_.pIters = st.iterations; }
        else res_.pIters += st.iterations;
        if (ic < nCorr) {
            for (label f = nI; f < nPhys_; ++f) {
                const size_t bf = size_t(f - nI);
                if (cs_.boundaries[size_t(faceBc_[bf])].flow != FlowBc::Pressure) pbNew[bf] = pNew[m_.owner[f]];
            }
            gradGauss(pNew, pbNew, gp);   // ∇p ile tutarlı (Green–Gauss)
        }
    }
    // akı düzeltmesi (gevşetilmemiş basınçla: süreklilik korunur)
    for (label f = 0; f < nI; ++f)
        phi[f] = phiHbyA[f] - (aF[f] * (pNew[m_.neighbour[f]] - pNew[m_.owner[f]]) + nonOrth[f]);
    for (label f = nI; f < nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        if (bs.flow == FlowBc::Pressure) phi[f] = phiHbyA[f] - aF[f] * (bs.pressure - pNew[m_.owner[f]]);
        else phi[f] = phiHbyA[f];
    }
    if (parCheckEnabled()) {   // seride işlemci yüzü yok: uyumsuzluk 0 (paralel satırla aynı ad)
        pCheckLog_.push_back({"p_phi_antisim", 0});
        parCheckPrint("p_phi_antisim", 0);
    }
    // basınç gevşetme ve hız düzeltmesi
    const scalar ap = cs_.num.relaxP;
    for (label c = 0; c < nC; ++c) p[c] += ap * (pNew[c] - p[c]);
    for (label f = nI; f < nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        pb[bf] = bs.flow == FlowBc::Pressure ? bs.pressure : p[m_.owner[f]];
    }
    // ∇p Green–Gauss ile: Σ_hücre V ∇p = Σ_sınır p_f S_f (ayrık momentum korunumu; basınç kuvveti yüzey
    // integraline birebir eşit). LSQ gradyanı bu özdeşliği sağlamaz; keskin kenar/orifis gibi yerlerde net
    // basınç kuvvetini bozup kayıpları ~%10 eksik veriyordu (çatal vakası).
    gradGauss(p, pb, gradP_);
    for (label c = 0; c < nC; ++c) {
        U[c] = HbyA_[c] - rAUV_[c] * gradP_[c];
        if (skipDir_ >= 0) U[c][skipDir_] = 0;
    }
}

// ------------------------------------------------------------------------------------------- İP-8b3: paralel kurulum
// İlk paralel basınç düzelticisinde (TOPLU) bir kez: basınç matrisi arayüzleri + iletişimci, pRefCell_ sahibi,
// işlemci yüzü çarpıklık vektörleri (seri kurucudaki kırpmanın GLOBAL yönde aynısı) ve global sayaçlar.
void Solver::setupPressurePar() {
    if (pParReady_) return;
    pParReady_ = true;
    const ParContext& X = *par_;
    MP_->interfaces = makeInterfaces(X.sub().procPatches);
    MP_->setComm(&X.comm(), partag::kLdu);
    pRefLocal_ = -1;
    for (label c = 0; c < m_.nCells; ++c)
        if (X.cellMap()[zs(c)] == pRefCell_) { pRefLocal_ = c; break; }
    const label nP = X.nProcFaces();
    skewKProc_.assign(zs(nP), Vec3());
    skewProcFaces_.clear();
    scalar nOwned = 0, nClipOwned = 0;   // her işlemci yüzü bir kez (global sahip tarafı)
    if (cs_.num.skewCorrection)
        for (label pf = 0; pf < nP; ++pf) {
            const ProcFaceGeom& g = X.procGeom(pf);
            const Vec3& kf = g.skewVec;
            if (kf.x == 0.0 && kf.y == 0.0 && kf.z == 0.0) continue;
            const Vec3& Cl = m_.C[zs(X.procFaceCell()[zs(pf)])];
            const Vec3& Ch = X.nbrC()[zs(pf)];
            const scalar dk = mag(kf), dd = mag((g.sign > 0 ? Ch : Cl) - (g.sign > 0 ? Cl : Ch));
            const scalar kmax = cs_.num.skewLimit * dd;
            const bool clip = dk > kmax;
            skewKProc_[zs(pf)] = clip ? (kmax / dk) * kf : kf;
            skewProcFaces_.push_back(pf);
            if (g.sign > 0) {
                nOwned += 1;
                nClipOwned += clip ? 1 : 0;
            }
        }
    std::vector<scalar> v = {skewProcFaces_.empty() ? 0.0 : 1.0, (skewFaces_.empty() && skewProcFaces_.empty()) ? 0.0 : 1.0,
                             nOwned, nClipOwned, scalar(nSkewClipped_)};
    X.gReduce(v, {ReduceOp::Max, ReduceOp::Max, ReduceOp::Sum, ReduceOp::Sum, ReduceOp::Sum});
    skewProcAny_ = v[0] > 0.5;
    skewAny_ = v[1] > 0.5;
    nSkewClipped_ = label(v[3] + v[4]);   // GLOBAL toplam: iç + işlemci yüzleri (her yüz bir kez)
    if (v[2] > 0 && X.master())
        std::printf("Çarpıklık düzeltmesi (işlemci yüzleri): %.0f yüz, %.0f yüzde |k| %g|d|'ye kırpıldı; toplam kırpılan %ld\n",
                    v[2], v[3], cs_.num.skewLimit, static_cast<long>(nSkewClipped_));
}

// ------------------------------------------------------------------------------------------- İP-8b3: paralel düzeltici
void Solver::pressureCorrectorPar() {
    setupPressurePar();
    const ParContext& X = *par_;
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces(), nP = X.nProcFaces();
    const scalar rho = cs_.fluid.rho;
    const auto& st = X.cellFaceStart();
    const auto& ix = X.cellFaceIdx();
    const auto& sg = X.cellFaceSign();
    LduMatrix& M = *MP_;
    M.zero();
    // H4 + H6 (tek paket)
    HaloPack(X, partag::kPressure).add(U, haloU_).add(HbyA_, haloHbyA_).add(rAUV_, haloRAUV_).add(gradP_, haloGradP_).exchange();
    // yüz-hesapla: iç ve işlemci yüzlerinde phiHbyA/rAUf/aF/nonOrth GLOBAL yönde; fiziksel yüzlerde yerel (= global)
    std::vector<scalar> phiHbyA(zs(nF), 0.0), aF(zs(nF), 0.0), rAUf(zs(nF), 0.0);
    const std::vector<Vec3> skewCorr = skewCorrection();
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        const scalar w = m_.w[f];
        Vec3 hf = w * HbyA_[o] + (1 - w) * HbyA_[n];
        if (!skewCorr.empty()) hf += skewCorr[size_t(f)];
        phiHbyA[f] = rho * dot(hf, m_.Sf[f]);
        rAUf[f] = w * rAUV_[o] + (1 - w) * rAUV_[n];
        const scalar a = rho * rAUf[f] * m_.magSf[f] * m_.deltaCoeff[f];
        aF[f] = a;
        M.upper[f] = M.lower[f] = -a;
    }
    for (label pf = 0; pf < nP; ++pf) {   // kanonik çekirdek
        const label f = nPhys_ + pf;
        const ProcFaceGeom& g = X.procGeom(pf);
        const size_t ip = zs(pf), ic = zs(m_.owner[zs(f)]);
        const bool own = g.sign > 0;
        const scalar w = g.w;
        Vec3 hf = own ? w * HbyA_[ic] + (1 - w) * haloHbyA_[ip] : w * haloHbyA_[ip] + (1 - w) * HbyA_[ic];
        if (!skewCorr.empty()) hf += skewCorr[zs(f)];
        phiHbyA[zs(f)] = rho * dot(hf, g.Sf);
        rAUf[zs(f)] = own ? w * rAUV_[ic] + (1 - w) * haloRAUV_[ip] : w * haloRAUV_[ip] + (1 - w) * rAUV_[ic];
        aF[zs(f)] = rho * rAUf[zs(f)] * g.magSf * g.deltaCoeff;
    }
    for (label f = nI; f < nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        const label c = m_.owner[f];
        switch (bs.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet: phiHbyA[f] = rho * dot(Ub[bf], m_.Sf[f]); break;
            case FlowBc::Pressure:
                phiHbyA[f] = rho * dot(HbyA_[c], m_.Sf[f]);
                aF[f] = rho * rAUV_[c] * m_.magSf[f] * m_.deltaCoeff[f];
                break;
            default: phiHbyA[f] = 0; break;
        }
    }
    // arayüz katsayıları: -a (arayüz i, yüz k <-> pf; ParContext işlemci yamaları bitişik ve sıralı)
    {
        label pf0 = 0;
        for (LduInterface& itf : M.interfaces) {
            for (size_t q = 0; q < itf.coeffs.size(); ++q) itf.coeffs[q] = -aF[zs(nPhys_ + pf0) + q];
            pf0 += label(itf.coeffs.size());
        }
        if (pf0 != nP) throw Error("pressureCorrector: basınç matrisi arayüzleri işlemci yüzleriyle uyuşmuyor");
    }
    // hücre-topla: köşegen ve b0 (seri saçma sırası)
    std::vector<scalar> b0(zs(nC), 0.0);
    for (label c = 0; c < nC; ++c) {
        scalar dg = 0, bc = 0;
        for (label q = st[zs(c)]; q < st[zs(c) + 1]; ++q) {
            const label f = ix[zs(q)];
            if (f < nI || f >= nPhys_) {
                dg += aF[zs(f)];
                if (sg[zs(q)] > 0) bc -= phiHbyA[zs(f)];
                else bc += phiHbyA[zs(f)];
            } else {
                const BoundarySpec& bs = cs_.boundaries[zs(faceBc_[zs(f - nI)])];
                if (bs.flow == FlowBc::Pressure) {
                    dg += aF[zs(f)];
                    bc += aF[zs(f)] * bs.pressure;
                }
                bc -= phiHbyA[zs(f)];
            }
        }
        M.diag[zs(c)] = dg;
        b0[zs(c)] = bc;
    }
    // basınç referansı: yalnız global pRefCell_'in sahibi rank (sabit basınç sınırı hiçbir rank'ta yoksa)
    if (!hasPressureBc_ && pRefLocal_ >= 0) {
        const size_t r = zs(pRefLocal_);
        b0[r] += M.diag[r] * cs_.p0;
        M.diag[r] += M.diag[r];
    }
    if (parCheckEnabled()) {   // TOPLU (globalHash rank 0'a toplar)
        std::vector<scalar> off(zs(nF), 0.0);
        for (label f = 0; f < nI; ++f) off[zs(f)] = M.upper[zs(f)];
        for (label pf = 0; pf < nP; ++pf) off[zs(nPhys_ + pf)] = -aF[zs(nPhys_ + pf)];
        const std::pair<const char*, std::uint64_t> hs[4] = {
            {"p_phiHbyA", X.globalHash(faceFingerprintPar(X, phiHbyA, true))},
            {"p_offdiag", X.globalHash(faceFingerprintPar(X, off, false))},
            {"p_diag", X.globalHash(M.diag)},
            {"p_b0", X.globalHash(b0)}};
        for (const auto& h : hs) {
            pCheckLog_.push_back({h.first, h.second});
            if (X.master()) parCheckPrint(h.first, h.second);
        }
    }
    std::vector<scalar> pNew(p), bb(zs(nC)), nonOrth(zs(nF), 0.0), pbNew(pb), pNewH;
    std::vector<Vec3> gp = gradP_, gpH = haloGradP_;
    const int nCorr = std::max(0, cs_.num.nonOrthCorrectors);
    for (int ic = 0; ic <= nCorr; ++ic) {
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            const scalar w = m_.w[f];
            Vec3 gf = w * gp[o] + (1 - w) * gp[n];
            nonOrth[f] = rho * rAUf[f] * m_.magSf[f] * dot(m_.corrVec[f], gf);
        }
        for (label pf = 0; pf < nP; ++pf) {
            const label f = nPhys_ + pf;
            const ProcFaceGeom& g = X.procGeom(pf);
            const size_t ip = zs(pf), icl = zs(m_.owner[zs(f)]);
            const Vec3 gf = g.sign > 0 ? g.w * gp[icl] + (1 - g.w) * gpH[ip] : g.w * gpH[ip] + (1 - g.w) * gp[icl];
            nonOrth[zs(f)] = rho * rAUf[zs(f)] * g.magSf * dot(g.corrVec, gf);
        }
        for (label c = 0; c < nC; ++c) {
            scalar v = b0[zs(c)];
            for (label q = st[zs(c)]; q < st[zs(c) + 1]; ++q) {
                const label f = ix[zs(q)];
                if (f >= nI && f < nPhys_) continue;
                if (sg[zs(q)] > 0) v += nonOrth[zs(f)];
                else v -= nonOrth[zs(f)];
            }
            bb[zs(c)] = v;
        }
        SolveStats sts = solvePressure(M, pNew, bb);   // dağıtık GAMG/PCG (M.setComm); kalıntılar global
        if (ic == 0) { res_.p = sts.initialResidual; res_.pIters = sts.iterations; }
        else res_.pIters += sts.iterations;
        X.haloCells(pNew, pNewH, partag::kPressure);   // H7
        if (ic < nCorr) {
            for (label f = nI; f < nPhys_; ++f) {
                const size_t bf = size_t(f - nI);
                if (cs_.boundaries[size_t(faceBc_[bf])].flow != FlowBc::Pressure) pbNew[bf] = pNew[m_.owner[f]];
            }
            gradGauss(pNew, pbNew, pNewH, gp);   // İP-8b2 ortak Green–Gauss (halo hazır)
            X.haloCells(gp, gpH, partag::kPressure);   // H8
        }
    }
    // akı düzeltmesi (gevşetilmemiş basınçla); işlemci yüzü: GLOBAL yönde hesap, yerel yön = sign * global
    for (label f = 0; f < nI; ++f)
        phi[f] = phiHbyA[f] - (aF[f] * (pNew[m_.neighbour[f]] - pNew[m_.owner[f]]) + nonOrth[f]);
    for (label pf = 0; pf < nP; ++pf) {
        const label f = nPhys_ + pf;
        const ProcFaceGeom& g = X.procGeom(pf);
        const scalar pl = pNew[zs(m_.owner[zs(f)])], ph = pNewH[zs(pf)];
        const scalar pO = g.sign > 0 ? pl : ph, pN = g.sign > 0 ? ph : pl;
        const scalar phiG = phiHbyA[zs(f)] - (aF[zs(f)] * (pN - pO) + nonOrth[zs(f)]);
        phi[zs(f)] = g.sign > 0 ? phiG : -phiG;
    }
    for (label f = nI; f < nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        if (bs.flow == FlowBc::Pressure) phi[f] = phiHbyA[f] - aF[f] * (bs.pressure - pNew[m_.owner[f]]);
        else phi[f] = phiHbyA[f];
    }
    if (parCheckEnabled()) {
        const ProcAntisymReport r = X.checkProcAntisymmetry(phi, partag::kPressure);
        pCheckLog_.push_back({"p_phi_antisim", std::uint64_t(r.nBitMismatch)});
        if (X.master()) {
            parCheckPrint("p_phi_antisim", std::uint64_t(r.nBitMismatch));
            if (r.nBitMismatch != 0)
                std::printf("HATA: p_phi antisimetri ihlali: %lld işlemci yüzü (maks |phi_a+phi_b| %.3e)\n",
                            r.nBitMismatch, r.maxAbs);
        }
    }
    // basınç gevşetme ve hız düzeltmesi
    const scalar ap = cs_.num.relaxP;
    for (label c = 0; c < nC; ++c) p[c] += ap * (pNew[c] - p[c]);
    for (label f = nI; f < nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        pb[bf] = bs.flow == FlowBc::Pressure ? bs.pressure : p[m_.owner[f]];
    }
    X.haloCells(p, haloP_, partag::kPressure);   // H9
    gradGauss(p, pb, haloP_, gradP_);   // İP-8b2 ortak Green–Gauss (halo hazır)
    for (label c = 0; c < nC; ++c) {
        U[c] = HbyA_[c] - rAUV_[c] * gradP_[c];
        if (skipDir_ >= 0) U[c][skipDir_] = 0;
    }
}

// İP-8b1: tek noktadan basınç çözümü. Seçim cs_.num.pressureSolver: "GAMG" -> gamg_, diğerleri LduMatrix::solve
// (PCG/PBiCGStab/GaussSeidel/auto). İleride: "gpu" arka ucu buraya bağlanır. Paralelde M.setComm sonrası toplu işlemdir.
SolveStats Solver::solvePressure(LduMatrix& M, std::vector<scalar>& x, const std::vector<scalar>& b) {
    return cs_.num.pressureSolver == "GAMG" ? gamg_.solve(M, x, b, cs_.num.solP) : M.solve(x, b, cs_.num.solP);
}

// İP-8b3 paralel: işlemci yüzleri sınır gibi (d[sahip] += phi, yerel yön) toplanır; hücre başına kanonik CSR sırası
// -> seri ile hücre bazında bit aynı (yerel yön = sign * global, d - x == d + (-x)).
std::vector<scalar> Solver::divPhiCell() const {
    const label nI = m_.nInternalFaces();
    std::vector<scalar> d(static_cast<size_t>(m_.nCells), 0.0);
    if (par_) {
        const auto& st = par_->cellFaceStart();
        const auto& ix = par_->cellFaceIdx();
        for (label c = 0; c < m_.nCells; ++c) {
            scalar v = 0;
            for (label q = st[zs(c)]; q < st[zs(c) + 1]; ++q) {
                const label f = ix[zs(q)];
                if (f < nI && m_.owner[zs(f)] != c) v -= phi[zs(f)];
                else v += phi[zs(f)];
            }
            d[zs(c)] = v;
        }
        return d;
    }
    for (label f = 0; f < nI; ++f) {
        d[m_.owner[f]] += phi[f];
        d[m_.neighbour[f]] -= phi[f];
    }
    for (label f = nI; f < nPhys_; ++f) d[m_.owner[f]] += phi[f];
    return d;
}

// İP-8b3 paralel: Σ|d| global; yedek referans Σ|phi| iç + fiziksel + işlemci yüzlerinin yalnız sign>0 tarafı (global).
scalar Solver::continuityError() const {
    if (par_) {
        const std::vector<scalar> d = divPhiCell();
        std::vector<scalar> v = {0.0, 0.0};
        for (scalar x : d) v[0] += std::fabs(x);
        if (inflowMass_ <= VSMALL) {
            for (label f = 0; f < nPhys_; ++f) v[1] += std::fabs(phi[zs(f)]);
            for (label pf = 0; pf < par_->nProcFaces(); ++pf)
                if (par_->procGeom(pf).sign > 0) v[1] += std::fabs(phi[zs(nPhys_ + pf)]);
        }
        par_->gSum(v);
        const scalar ref = inflowMass_ > VSMALL ? inflowMass_ : std::max(v[1], VSMALL);
        return v[0] / ref;
    }
    auto d = divPhiCell();
    scalar s = 0;
    for (scalar v : d) s += std::fabs(v);
    scalar ref = inflowMass_;
    if (ref <= VSMALL) {
        for (size_t f = 0; f < phi.size(); ++f) ref += std::fabs(phi[f]);
        ref = std::max(ref, VSMALL);
    }
    return s / ref;
}

}  // namespace oscar
