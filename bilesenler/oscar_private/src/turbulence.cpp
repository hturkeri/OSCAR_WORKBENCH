// OSCAR Private — k-ω SST türbülans modeli (Menter 2003 sürümü) ve duvar fonksiyonları.
// Duvar uzaklığı: en yakın duvar yüzü yayılımı (mesh wave türü).
// Duvar işlemi: ω için viskoz/log bileşenlerinin ikinci dereceden harmanı, k için sıfır gradyan, duvar ν_t için
// Spalding tek-formül duvar yasası (varsayılan; tüm y+'da sürekli) ya da iki katmanlı log-yasası (y+ > y+_lam);
// isteğe bağlı duvara kadar çözümlü ağlar için Menter ω duvar koşulu; ısıl duvarlarda Jayatilleke duvar fonksiyonu.
// Tüm uygulama özgündür (denklemlerden yazılmıştır).
//
// İP-8b4 — dağıtık k-ω SST (par_ != nullptr). Halo noktaları (etiket partag::kTurbulence = 7303, duvar mesafesi 7305):
//   H0  initTurbulence sonu: mut (haloMut_ önbelleği; momentum/enerji mutFace'i için)
//   H10 turbulenceCorrect: U (Green–Gauss ∇U_i)          H11: k, ω (LSQ ∇k, ∇ω; haloK_, haloOmega_)
//   H12 F1 (yüz Γ; mut haloMut_'tan)                     H13 solveTurbScalar: non-orth düzeltme gradyanı g (Vec3)
//   H14 solveTurbScalar: fixedCell, fixedVal (ω duvar hücresi sabitlemesi arayüzü aşar)
//   H15 turbulenceCorrect sonu: mut (H0 ile aynı çağrı)
// Montaj "yüz-hesapla, hücre-topla": yüz büyüklükleri GLOBAL yönde (kanonik çekirdek, ProcFaceGeom), hücre toplamları
// ParContext kanonik CSR sırasıyla -> her hücrenin toplama sırası seri saçma döngüsüyle aynı (bit düzeyinde P'den bağımsız).
// par_ == nullptr iken seri kod yolu İP-8b4 öncesiyle aynıdır (I1).
// İP-8bG: paralel gradyanlar solver_grad.cpp'deki ortak gradScalar/gradGauss (4 argümanlı, halo hazır) ile hesaplanır.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <string>
#include <utility>
#include <vector>

#include "parctx.hpp"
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

// İP-8b4: duvar yüzü merkezleri için özgün k-d ağacı (yalnız std). Kesin en yakın komşu, TOPLAM sıra (d², global yüz no):
// sonuç ağacın biçiminden ve girdi sırasından bağımsızdır (eşitlikte küçük yüz no). Budama kesindir: bölme düzleminin
// uzak tarafındaki her nokta için fl(|q_a - p_a|)² >= fl(|q_a - s|)² ve magSqr bu terimden küçük olamaz (negatif olmayan
// terimlerin kayan nokta toplamı monotondur) -> düzlem² > en iyi ise uzak taraf atlanır, eşitlikte ziyaret edilir.
// Örtük düzen: düğüm k'nın çocukları 2k+1, 2k+2; aralık [lo,hi) her düğümde mid = lo + (hi-lo)/2 ile yeniden hesaplanır.
class WallKdTree {
public:
    // pts/ids: duvar yüzü merkezleri ve global yüz numaraları (herhangi bir sırada)
    void build(std::vector<Vec3>&& pts, std::vector<label>&& ids) {
        const std::size_t n = pts.size();
        std::vector<std::uint32_t> perm(n);
        for (std::size_t i = 0; i < n; ++i) perm[i] = static_cast<std::uint32_t>(i);
        std::size_t nNodes = 1;
        while (nNodes * kLeaf < 2 * n + kLeaf) nNodes *= 2;
        split_.assign(2 * nNodes, 0.0);
        axis_.assign(2 * nNodes, 3);
        if (n) buildRec(0, 0, n, pts, ids, perm);
        p_.resize(n);
        id_.resize(n);
        for (std::size_t i = 0; i < n; ++i) { p_[i] = pts[perm[i]]; id_[i] = ids[perm[i]]; }
    }
    // en yakın: d2 (en küçük), eşitlikte en küçük global yüz no
    void nearest(const Vec3& q, scalar& d2, label& id) const {
        d2 = std::numeric_limits<scalar>::infinity();
        id = std::numeric_limits<label>::max();
        if (!p_.empty()) query(0, 0, p_.size(), q, d2, id);
    }

private:
    static constexpr std::size_t kLeaf = 8;
    void buildRec(std::size_t node, std::size_t lo, std::size_t hi, const std::vector<Vec3>& pts, const std::vector<label>& ids,
                  std::vector<std::uint32_t>& perm) {
        if (hi - lo <= kLeaf || node >= axis_.size()) return;   // yaprak (axis_ = 3)
        Vec3 mn = pts[perm[lo]], mx = mn;
        for (std::size_t i = lo + 1; i < hi; ++i) {
            const Vec3& v = pts[perm[i]];
            mn = Vec3(std::min(mn.x, v.x), std::min(mn.y, v.y), std::min(mn.z, v.z));
            mx = Vec3(std::max(mx.x, v.x), std::max(mx.y, v.y), std::max(mx.z, v.z));
        }
        const Vec3 ext = mx - mn;
        const int a = ext.x >= ext.y && ext.x >= ext.z ? 0 : (ext.y >= ext.z ? 1 : 2);
        const std::size_t mid = lo + (hi - lo) / 2;
        std::nth_element(perm.begin() + std::ptrdiff_t(lo), perm.begin() + std::ptrdiff_t(mid), perm.begin() + std::ptrdiff_t(hi),
                         [&](std::uint32_t i, std::uint32_t j) {
                             const scalar ci = pts[i][a], cj = pts[j][a];
                             return ci < cj || (ci == cj && ids[i] < ids[j]);
                         });
        axis_[node] = static_cast<unsigned char>(a);
        split_[node] = pts[perm[mid]][a];
        buildRec(2 * node + 1, lo, mid, pts, ids, perm);
        buildRec(2 * node + 2, mid, hi, pts, ids, perm);
    }
    void query(std::size_t node, std::size_t lo, std::size_t hi, const Vec3& q, scalar& d2, label& id) const {
        const unsigned char a = node < axis_.size() ? axis_[node] : 3;
        if (a == 3) {
            for (std::size_t i = lo; i < hi; ++i) {
                const scalar dd = magSqr(q - p_[i]);
                if (dd < d2 || (dd == d2 && id_[i] < id)) { d2 = dd; id = id_[i]; }
            }
            return;
        }
        const std::size_t mid = lo + (hi - lo) / 2;
        const scalar diff = q[a] - split_[node];
        // sol: koordinat <= bölme, sağ: >= bölme
        if (diff < 0) {
            query(2 * node + 1, lo, mid, q, d2, id);
            if (diff * diff <= d2) query(2 * node + 2, mid, hi, q, d2, id);
        } else {
            query(2 * node + 2, mid, hi, q, d2, id);
            if (diff * diff <= d2) query(2 * node + 1, lo, mid, q, d2, id);
        }
    }
    std::vector<Vec3> p_;
    std::vector<label> id_;
    std::vector<scalar> split_;
    std::vector<unsigned char> axis_;
};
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
// turbulence.wall_distance = exact (varsayılan, İP-8b4): computeWallDistanceExact (aşağıda). = meshwave: bu işlev.
// En yakın duvar yüzü yayılımı ("mesh wave" türü): her hücre, komşularının bildiği duvar yüzlerinden kendi merkezine
// en yakın olanı devralır; değişiklik kalmayana dek ileri/geri taramalar yapılır. Uzaklık, hücre merkezinden en yakın
// duvar yüzü merkezine olan uzaklıktır; duvara bitişik hücrelerde yüze dik geometrik uzaklık kullanılır.
// (Önceki Poisson yaklaşımı çekirdek bölgede uzaklığı %10-20 küçük veriyordu; F1/F2 harmanlarını bozuyordu.)
// İP-8b4: hücre durumu (duvar yüzü merkezi Vec3, GLOBAL yüz no, d²) — yerel yüz indisine bağlı değil. Paralelde:
// yerel taramalar değişim bitene dek -> halo (7305: yüz no + merkez) -> işlemci yüzlerinden relax -> gMax(değişim);
// global değişim kalmayana dek. Seride (ve P=1) tek tur: bugünkü taramalarla aynı işlemler (bit aynı).
void Solver::computeWallDistance() {
    const label nC = m_.nCells, nI = m_.nInternalFaces();
    yWall.assign(static_cast<size_t>(nC), 1e10);
    if (cs_.turb.wallDistance != "meshwave") {
        computeWallDistanceExact();
        return;
    }
    std::vector<label> near(static_cast<size_t>(nC), -1);   // en yakın duvar yüzünün GLOBAL numarası
    std::vector<Vec3> nearCf(static_cast<size_t>(nC));       // o yüzün merkezi (global ağla bit aynı)
    std::vector<scalar> d2(static_cast<size_t>(nC), 1e300);
    bool anyWall = false;
    for (label f = nI; f < nPhys_; ++f) {
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow != FlowBc::Wall) continue;
        anyWall = true;
        const label c = m_.owner[f];
        const scalar dd = magSqr(m_.C[c] - m_.Cf[f]);
        if (dd < d2[c]) { d2[c] = dd; near[c] = m_.globalFace(f); nearCf[c] = m_.Cf[f]; }
    }
    if (par_) anyWall = par_->gMax(anyWall ? 1.0 : 0.0) > 0.5;   // duvarı olmayan rank'lar da yayılıma katılır
    if (!anyWall) return;
    auto relaxFrom = [&](label wf, const Vec3& wCf, label to) {
        if (wf < 0 || near[to] == wf) return false;
        const scalar dd = magSqr(m_.C[to] - wCf);
        if (dd < d2[to] * (1.0 - 1e-12)) { d2[to] = dd; near[to] = wf; nearCf[to] = wCf; return true; }
        return false;
    };
    auto relax = [&](label from, label to) { return relaxFrom(near[from], nearCf[from], to); };
    auto sweeps = [&]() {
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
    };
    sweeps();
    if (par_ && par_->parallel()) {
        std::vector<label> hNear;
        std::vector<Vec3> hCf;
        HaloPack pk(*par_, partag::kWallDist);
        pk.add(near, hNear).add(nearCf, hCf);
        const std::vector<label>& pfCell = par_->procFaceCell();
        for (;;) {
            pk.exchange();   // TOPLU
            bool changed = false;
            for (label pf = 0; pf < par_->nProcFaces(); ++pf)
                changed = relaxFrom(hNear[size_t(pf)], hCf[size_t(pf)], pfCell[size_t(pf)]) || changed;
            if (par_->gMax(changed ? 1.0 : 0.0) < 0.5) break;   // karar global
            sweeps();
        }
    }
    for (label c = 0; c < nC; ++c) yWall[c] = std::max(std::sqrt(d2[c]), 1e-12);
    // duvara bitişik hücrelerde geometrik normal uzaklık
    for (label f = nI; f < nPhys_; ++f)
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Wall)
            yWall[m_.owner[f]] = std::min(yWall[m_.owner[f]], m_.wallDist[f]);
}

// İP-8b4: KESİN duvar uzaklığı (turbulence.wall_distance = exact, varsayılan). Tanım mesh-wave'in yaklaştırdığıyla aynı:
// hücre merkezinden EN YAKIN DUVAR YÜZÜ MERKEZİNE uzaklık; duvara bitişik hücrede yüze dik geometrik uzaklıkla min.
// Paralelde tüm duvar yüzü merkezleri (+ global yüz no) rank 0'da toplanır (ağaç gather), global yüz no artan sıralanır
// ve tüm rank'lara yayınlanır (ağaç broadcast; etiketsiz toplu işlemler); her rank aynı k-d ağacını kurar. Eşitlikte
// (d², global yüz no) toplam sırası -> sonuç P'den, ayrıştırmadan ve arka uçtan (Thread/TCP/MPI) bağımsız, BİT AYNI.
// Bellek: duvar yüzü başına ~34 B kalıcı (ağaç) + kurulumda ~64 B geçici; süre O(nC log nW).
void Solver::computeWallDistanceExact() {
    const label nC = m_.nCells, nI = m_.nInternalFaces();
    std::vector<scalar> rec;   // {Cf.x, Cf.y, Cf.z, global yüz no}
    for (label f = nI; f < nPhys_; ++f) {
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow != FlowBc::Wall) continue;
        rec.insert(rec.end(), {m_.Cf[f].x, m_.Cf[f].y, m_.Cf[f].z, scalar(m_.globalFace(f))});
    }
    if (par_ && par_->parallel()) {
        const std::vector<std::vector<scalar>> all = par_->comm().gatherVec(rec, 0);   // TOPLU
        if (par_->master()) {
            std::vector<std::pair<scalar, std::pair<size_t, size_t>>> ord;
            for (size_t r = 0; r < all.size(); ++r)
                for (size_t i = 0; i + 4 <= all[r].size(); i += 4) ord.push_back({all[r][i + 3], {r, i}});
            std::sort(ord.begin(), ord.end());
            rec.clear();
            rec.reserve(ord.size() * 4);
            for (const auto& o : ord) rec.insert(rec.end(), all[o.second.first].begin() + std::ptrdiff_t(o.second.second),
                                                 all[o.second.first].begin() + std::ptrdiff_t(o.second.second + 4));
        }
        par_->comm().broadcastVec(rec, 0);   // TOPLU
    }
    const size_t nW = rec.size() / 4;
    if (nW == 0) return;   // duvar yok: yWall = 1e10 (meshwave ile aynı)
    WallKdTree tree;
    {
        std::vector<Vec3> pts(nW);
        std::vector<label> ids(nW);
        for (size_t i = 0; i < nW; ++i) {
            pts[i] = Vec3(rec[4 * i], rec[4 * i + 1], rec[4 * i + 2]);
            ids[i] = label(rec[4 * i + 3]);
        }
        std::vector<scalar>().swap(rec);
        tree.build(std::move(pts), std::move(ids));
    }
    for (label c = 0; c < nC; ++c) {
        scalar d2;
        label id;
        tree.nearest(m_.C[c], d2, id);
        yWall[c] = std::max(std::sqrt(d2), 1e-12);
    }
    for (label f = nI; f < nPhys_; ++f)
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
    if (par_) haloMut_.assign(static_cast<size_t>(par_->nProcFaces()), 0.0);   // laminer: mut = 0 (iletişim yok)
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
    std::vector<scalar> rec;   // İP-8b4 (par_): giriş yüzü kayıtları {global yüz, k·A, ω·A, A}
    for (label f = nI; f < nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& b = cs_.boundaries[size_t(faceBc_[bf])];
        scalar I = b.turbIntensity >= 0 ? b.turbIntensity : t.intensity;
        scalar L = b.turbLength > 0 ? b.turbLength : t.lengthScale;
        if (b.flow == FlowBc::VelocityInlet || b.flow == FlowBc::MassFlowInlet) {
            kIn_[bf] = b.kValue > 0 ? b.kValue : kOf(I, mag(Ub[bf]));
            omegaIn_[bf] = b.omegaValue > 0 ? b.omegaValue
                           : b.viscosityRatio > 0 ? wOfRatio(kIn_[bf], b.viscosityRatio) : wOf(kIn_[bf], L);
            if (par_) {
                rec.insert(rec.end(), {scalar(m_.globalFace(f)), kIn_[bf] * m_.magSf[f], omegaIn_[bf] * m_.magSf[f],
                                       m_.magSf[f]});
                continue;
            }
            kSum += kIn_[bf] * m_.magSf[f];
            wSum += omegaIn_[bf] * m_.magSf[f];
            aRef += m_.magSf[f];
        }
    }
    if (par_) {
        // GLOBAL referans: giriş yüzleri rank 0'da toplanır ve global yüz numarası artan sırayla (seri döngü sırası)
        // toplanır -> kRef/wRef seriyle bit aynı, girişi olmayan rank'lar dahil (TOPLU; yalnız başlangıçta bir kez).
        const std::vector<std::vector<scalar>> all = par_->comm().gatherVec(rec, 0);
        scalar s3[3] = {0, 0, 0};
        if (par_->master()) {
            std::vector<std::pair<scalar, size_t>> ord;
            std::vector<scalar> flat;
            for (const auto& r : all) flat.insert(flat.end(), r.begin(), r.end());
            for (size_t i = 0; i + 4 <= flat.size(); i += 4) ord.push_back({flat[i], i});
            std::sort(ord.begin(), ord.end());
            for (const auto& o : ord) {
                s3[0] += flat[o.second + 1];
                s3[1] += flat[o.second + 2];
                s3[2] += flat[o.second + 3];
            }
        }
        par_->comm().broadcast(s3, sizeof s3, 0);
        kSum = s3[0];
        wSum = s3[1];
        aRef = s3[2];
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
    for (label f = nI; f < nPhys_; ++f) {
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
    if (par_) {
        par_->haloCells(mut, haloMut_, partag::kTurbulence);  // H0: başlangıç mut halosu (TOPLU)
    }
    turbParCheck("turb_init_yWall", yWall);
    turbParCheck("turb_init_k", k);
    turbParCheck("turb_init_omega", omega);
    turbParCheck("turb_init_mut", mut);
}

// sınır yüz değerleri ve duvar ν_t (log-yasası duvar fonksiyonu)
void Solver::updateTurbulenceBoundary() {
    const label nI = m_.nInternalFaces();
    const scalar rho = cs_.fluid.rho, nu = cs_.fluid.mu / rho;
    const scalar Pr = cs_.fluid.mu * cs_.fluid.cp / cs_.fluid.k;
    for (label f = nI; f < nPhys_; ++f) {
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

// ------------------------------------------------------------------------------------------- İP-8b4 yardımcıları
int Solver::testCorruptProcKernel = 0;

namespace {
// İşlemci yüzü kanonik enterpolasyonu: GLOBAL sahip ağırlığı w; (sahip, komşu) = sign > 0 ? (yerel, halo) : (halo, yerel).
// Seri iç yüz ifadesi "w * a_sahip + (1 - w) * a_komşu" ile aynı işlem sırası -> iki tarafta ve seride bit aynı.
template <class T>
inline T pfInterp(const ProcFaceGeom& G, const T& loc, const T& hal) {
    if (Solver::testCorruptProcKernel) return G.w * loc + (1 - G.w) * hal;   // bozma testi (kanonik değil)
    return G.sign > 0 ? G.w * loc + (1 - G.w) * hal : G.w * hal + (1 - G.w) * loc;
}
// hücre başına katsayı dizisi özeti -> [0,1) aralığında tam temsil edilebilir double (PARCHECK için)
inline scalar hashToScalar(std::uint64_t h) { return scalar(h >> 11) * 0x1p-53; }
}  // namespace

void Solver::turbParCheck(const std::string& name, const std::vector<scalar>& v) const {
    if (onParCheck) onParCheck(name, v);
    if (par_) par_->parCheck(name, v);   // kapalıysa iletişim yok
    else if (parCheckEnabled()) parCheckPrint(name, serialFieldHash(v));
}

void Solver::turbulenceStepForTest() {
    if (par_) par_->haloCells(mut, haloMut_, partag::kTurbulence);
    turbulenceCorrect();
}

// ------------------------------------------------------------------------------------------- skaler taşınım
// Γ: yüz difüzyon katsayıları (iç + sınır; paralelde işlemci yüzleri GLOBAL yönde, gamma[nPhys_ + pf]), su: açık kaynak
// [birim·kg/s], sp: örtük batak (köşegene eklenir, ≥0)
void Solver::solveTurbScalar(std::vector<scalar>& x, const std::vector<scalar>& xb, const std::vector<scalar>& gamma,
                             std::vector<scalar>& su, std::vector<scalar>& sp, const std::vector<char>& fixedCell,
                             const std::vector<scalar>& fixedVal, const std::vector<scalar>& inletVal,
                             const std::vector<scalar>& backVal, scalar& residual) {
    const label nC = m_.nCells, nI = m_.nInternalFaces();
    LduMatrix& M = *MT_;
    if (par_ && par_->parallel() && !M.parallel()) {   // arayüz iskeleti (ProcPatch sırası = pf sırası)
        M.interfaces = makeInterfaces(par_->sub().procPatches);
        M.setComm(&par_->comm(), partag::kLdu);
    }
    M.zero();
    M.symmetric = false;
    std::vector<scalar> b(su);
    std::vector<Vec3> g;
    const char* eq = &x == &omega ? "omega" : "k";
    const bool chk = iter_ <= 1 && (onParCheck || parCheckEnabled());
    std::vector<scalar> ifc;   // işlemci yüzü katsayısı A(yerel, karşı) (pf)
    if (!par_) {
        // ---------------- seri yol (İP-8b4 öncesiyle aynı)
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
        for (label f = nI; f < nPhys_; ++f) {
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
    } else {
        // ---------------- paralel yol: yüz-hesapla (GLOBAL yön), hücre-topla (kanonik CSR)
        const label nF = m_.nFaces(), nPF = par_->nProcFaces();
        const auto &cs = par_->cellFaceStart(), &ci = par_->cellFaceIdx();
        const auto& cg = par_->cellFaceSign();
        const std::vector<scalar>& xH = &x == &omega ? haloOmega_ : haloK_;   // H11'de alındı (x o zamandan beri değişmedi)
        std::vector<Vec3> gH;
        if (cs_.num.nonOrthCorrectors > 0) {
            gradScalar(x, xb, xH, g);   // İP-8b2 ortak gradyan (halo H11'de alındı)
            par_->haloCells(g, gH, partag::kTurbulence);   // H13 (TOPLU)
        }
        std::vector<scalar> dO(static_cast<size_t>(nF), 0.0), dN(static_cast<size_t>(nF), 0.0), corr;
        if (!g.empty()) corr.assign(static_cast<size_t>(nF), 0.0);
        ifc.assign(static_cast<size_t>(nPF), 0.0);
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            const scalar F = phi[f], D = gamma[f] * m_.magSf[f] * m_.deltaCoeff[f];
            M.upper[f] = -D + std::min(F, 0.0);
            M.lower[f] = -D - std::max(F, 0.0);
            dO[size_t(f)] = D + std::max(F, 0.0);
            dN[size_t(f)] = D - std::min(F, 0.0);
            if (!g.empty())
                corr[size_t(f)] = gamma[f] * m_.magSf[f] * dot(m_.corrVec[f], m_.w[f] * g[o] + (1 - m_.w[f]) * g[n]);
        }
        for (label pf = 0; pf < nPF; ++pf) {
            const label f = nPhys_ + pf, l = m_.owner[f];
            const ProcFaceGeom& G = par_->procGeom(pf);
            const scalar F = G.sign > 0 || testCorruptProcKernel ? phi[f] : -phi[f];   // GLOBAL yön akısı (yerel phi = sign * global)
            const scalar D = gamma[f] * G.magSf * G.deltaCoeff;
            const scalar up = -D + std::min(F, 0.0), lo = -D - std::max(F, 0.0);
            dO[size_t(f)] = D + std::max(F, 0.0);
            dN[size_t(f)] = D - std::min(F, 0.0);
            ifc[size_t(pf)] = G.sign > 0 ? up : lo;   // A(yerel, karşı): yerel global sahipse upper, komşuysa lower
            if (!g.empty()) corr[size_t(f)] = gamma[f] * G.magSf * dot(G.corrVec, pfInterp(G, g[l], gH[size_t(pf)]));
        }
        // köşegen ve sağ taraf: hücre başına kanonik sırayla
        for (label c = 0; c < nC; ++c) {
            scalar d = 0.0, bc = b[c];
            for (label q = cs[size_t(c)]; q < cs[size_t(c) + 1]; ++q) {
                const label f = ci[size_t(q)];
                const bool ownR = cg[size_t(q)] > 0;
                if (f < nI || f >= nPhys_) {
                    d += ownR ? dO[size_t(f)] : dN[size_t(f)];
                    if (!corr.empty()) {
                        if (ownR) bc += corr[size_t(f)];
                        else bc -= corr[size_t(f)];
                    }
                    continue;
                }
                const size_t bf = size_t(f - nI);
                const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
                const scalar F = phi[f], D = gamma[f] * m_.magSf[f] * m_.deltaCoeff[f];
                switch (bs.flow) {
                    case FlowBc::VelocityInlet:
                    case FlowBc::MassFlowInlet:
                        d += D + std::max(F, 0.0);
                        bc += (D - std::min(F, 0.0)) * inletVal[bf];
                        break;
                    case FlowBc::Pressure:
                        if (F >= 0) d += F;
                        else bc -= F * backVal[bf];
                        break;
                    case FlowBc::Wall:
                        if (omegaWallDirichlet_) {
                            d += D;
                            bc += D * xb[bf];
                        }
                        break;
                    default: break;
                }
            }
            M.diag[c] = d;
            b[c] = bc;
        }
        for (label c = 0; c < nC; ++c) M.diag[c] += sp[c];
        // gevşetme: Σ|a_N| kanonik sırayla (işlemci yüzleri dahil)
        const scalar a = cs_.num.relaxTurb;
        for (label c = 0; c < nC; ++c) {
            scalar so = 0.0;
            for (label q = cs[size_t(c)]; q < cs[size_t(c) + 1]; ++q) {
                const label f = ci[size_t(q)];
                if (f < nI) so += std::fabs(cg[size_t(q)] > 0 ? M.upper[f] : M.lower[f]);
                else if (f >= nPhys_) so += std::fabs(ifc[size_t(f - nPhys_)]);
            }
            scalar d0 = M.diag[c];
            scalar d1 = std::max(std::fabs(d0), so) / a;
            b[c] += (d1 - d0) * x[c];
            M.diag[c] = d1;
        }
        // sabitlenmiş hücreler (H14): karşı hücre sabit ve yerel değilse b -= a * sabit_değer, katsayı 0; yerel sabitse 0
        if (!fixedCell.empty()) {
            std::vector<scalar> fixS(static_cast<size_t>(nC)), fixH, valH;
            for (label c = 0; c < nC; ++c) fixS[c] = fixedCell[c] ? 1.0 : 0.0;
            HaloPack(*par_, partag::kTurbulence).add(fixS, fixH).add(fixedVal, valH).exchange();   // TOPLU
            for (label c = 0; c < nC; ++c) {
                if (fixedCell[c]) continue;
                scalar bc = b[c];
                for (label q = cs[size_t(c)]; q < cs[size_t(c) + 1]; ++q) {
                    const label f = ci[size_t(q)];
                    if (f < nI) {
                        const bool ownR = cg[size_t(q)] > 0;
                        const label o2 = ownR ? m_.neighbour[f] : m_.owner[f];
                        if (fixedCell[o2]) bc -= (ownR ? M.upper[f] : M.lower[f]) * fixedVal[o2];
                    } else if (f >= nPhys_) {
                        const size_t pf = size_t(f - nPhys_);
                        if (fixH[pf] != 0.0) bc -= ifc[pf] * valH[pf];
                    }
                }
                b[c] = bc;
            }
            for (label f = 0; f < nI; ++f)
                if (fixedCell[m_.owner[f]] || fixedCell[m_.neighbour[f]]) { M.upper[f] = 0; M.lower[f] = 0; }
            for (label pf = 0; pf < nPF; ++pf)
                if (fixedCell[m_.owner[nPhys_ + pf]] || fixH[size_t(pf)] != 0.0) ifc[size_t(pf)] = 0;
            for (label c = 0; c < nC; ++c)
                if (fixedCell[c]) { b[c] = M.diag[c] * fixedVal[c]; x[c] = fixedVal[c]; }
        }
        // arayüz katsayıları (ProcPatch sırası = pf sırası)
        if (par_->parallel()) {
            size_t pf = 0;
            for (auto& itf : M.interfaces)
                for (size_t q = 0; q < itf.coeffs.size(); ++q, ++pf) {
                    if (itf.faceCells[q] != m_.owner[nPhys_ + label(pf)]) throw Error("solveTurbScalar: arayüz/işlemci yüzü sırası uyuşmuyor");
                    itf.coeffs[q] = ifc[pf];
                }
        }
    }
    if (chk) {   // PARCHECK (ilk iterasyon): köşegen, köşegen dışı (hücre başına kanonik sıralı katsayı dizisi özeti), sağ taraf
        std::vector<std::uint64_t> h(static_cast<size_t>(nC), 14695981039346656037ull);
        if (!par_) {
            for (label f = 0; f < nI; ++f) {
                h[size_t(m_.owner[f])] = fnv1a(&M.upper[f], sizeof(scalar), h[size_t(m_.owner[f])]);
                h[size_t(m_.neighbour[f])] = fnv1a(&M.lower[f], sizeof(scalar), h[size_t(m_.neighbour[f])]);
            }
        } else {
            const auto &cs = par_->cellFaceStart(), &ci = par_->cellFaceIdx();
            const auto& cg = par_->cellFaceSign();
            for (label c = 0; c < nC; ++c)
                for (label q = cs[size_t(c)]; q < cs[size_t(c) + 1]; ++q) {
                    const label f = ci[size_t(q)];
                    if (f >= nI && f < nPhys_) continue;
                    const scalar a = f < nI ? (cg[size_t(q)] > 0 ? M.upper[f] : M.lower[f]) : ifc[size_t(f - nPhys_)];
                    h[size_t(c)] = fnv1a(&a, sizeof(scalar), h[size_t(c)]);
                }
        }
        std::vector<scalar> off(static_cast<size_t>(nC));
        for (label c = 0; c < nC; ++c) off[c] = hashToScalar(h[size_t(c)]);
        turbParCheck(std::string("turb_") + eq + "_diag", M.diag);
        turbParCheck(std::string("turb_") + eq + "_offdiag", off);
        turbParCheck(std::string("turb_") + eq + "_b", b);
    }
    SolveStats st = M.solve(x, b, cs_.num.solT);
    residual = st.initialResidual;
}

// ------------------------------------------------------------------------------------------- SST düzeltme
void Solver::turbulenceCorrect() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar rho = cs_.fluid.rho, nu = cs_.fluid.mu / rho;
    const label nPF = par_ ? par_->nProcFaces() : 0;
    // güncel hız gradyanı
    std::vector<Vec3> UH;
    if (par_) par_->haloCells(U, UH, partag::kTurbulence);   // H10 (TOPLU)
    std::vector<scalar> uc(static_cast<size_t>(nC)), ubc(Ub.size()), uh(static_cast<size_t>(nPF));
    std::vector<Vec3> gU[3];
    for (int i = 0; i < 3; ++i) {
        for (label c = 0; c < nC; ++c) uc[c] = U[c][i];
        for (size_t f = 0; f < Ub.size(); ++f) ubc[f] = Ub[f][i];
        if (!par_) gradGauss(uc, ubc, gU[i]);
        else {
            for (label pf = 0; pf < nPF; ++pf) uh[size_t(pf)] = UH[size_t(pf)][i];
            gradGauss(uc, ubc, uh, gU[i]);   // İP-8b2 ortak gradyan (uh: H10'da alınan taze U halosu)
        }
    }
    // Duvar fonksiyonu hücreleri (y* > y+_lam): hücre içinde hız profili doğrusal değil, log-yasasıdır. Ayrık gradyan
    // (U_üst_yüz - U_duvar)/Δy, merkezdeki log-yasası türevinin (u_τ/(κ y)) ~3 katıdır ve S üzerinden ν_t'yi
    // (a1 k / max(a1 ω, F2 S)) yapay biçimde ~3 kat düşürür. Duvar hücresinde G zaten log-yasası türeviyle
    // hesaplandığından (omegaWallFunction), S'e giren duvar-normal teğetsel türev de aynı log-yasası değeriyle
    // değiştirilir: ∂U_t/∂n_iç = C_μ^¼ √k / (κ y). Bu durumda ν_t = k/ω_log = κ u_τ y (log-yasası) elde edilir.
    if (cs_.turb.wallStrainCorrection && !omegaMenter_) {
        std::vector<scalar> nW(static_cast<size_t>(nC), 0.0);
        for (label f = nI; f < nPhys_; ++f)
            if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Wall) nW[m_.owner[f]] += 1;
        for (label f = nI; f < nPhys_; ++f) {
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
    if (!par_) {
        gradScalar(k, kb, gk);
        gradScalar(omega, omegab, gw);
    } else {
        HaloPack(*par_, partag::kTurbulence).add(k, haloK_).add(omega, haloOmega_).exchange();   // H11 (TOPLU)
        gradScalar(k, kb, haloK_, gk);
        gradScalar(omega, omegab, haloOmega_, gw);
    }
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
    for (label f = nI; f < nPhys_; ++f)
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Wall) wCnt[m_.owner[f]] += 1;
    for (label f = nI; f < nPhys_; ++f) {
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
    if (par_) par_->haloCells(F1, haloF1_, partag::kTurbulence);   // H12 (TOPLU; mut halosu haloMut_ önbelleğinde)
    // işlemci yüzü Γ (GLOBAL yön, kanonik çekirdek): mu + blend(F1_f) * mut_f
    auto procGamma = [&](std::vector<scalar>& gm, scalar aIn, scalar aOut) {
        for (label pf = 0; pf < nPF; ++pf) {
            const label f = nPhys_ + pf, l = m_.owner[f];
            const ProcFaceGeom& Gp = par_->procGeom(pf);
            const scalar f1 = pfInterp(Gp, F1[l], haloF1_[size_t(pf)]);
            const scalar mf = pfInterp(Gp, mut[l], haloMut_[size_t(pf)]);
            gm[size_t(f)] = cs_.fluid.mu + blend(f1, aIn, aOut) * mf;
        }
    };

    // ω denklemi
    std::vector<scalar> gam(static_cast<size_t>(nF)), su(static_cast<size_t>(nC)), sp(static_cast<size_t>(nC));
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        scalar f1 = m_.w[f] * F1[o] + (1 - m_.w[f]) * F1[n];
        gam[f] = cs_.fluid.mu + blend(f1, kAlphaW1, kAlphaW2) * mutFace(f);
    }
    for (label f = nI; f < nPhys_; ++f) gam[f] = cs_.fluid.mu + blend(F1[m_.owner[f]], kAlphaW1, kAlphaW2) * mutb[size_t(f - nI)];
    procGamma(gam, kAlphaW1, kAlphaW2);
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
    for (label f = nI; f < nPhys_; ++f) gam[f] = cs_.fluid.mu + blend(F1[m_.owner[f]], kAlphaK1, kAlphaK2) * mutb[size_t(f - nI)];
    procGamma(gam, kAlphaK1, kAlphaK2);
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
    if (par_) par_->haloCells(mut, haloMut_, partag::kTurbulence);   // H15 (TOPLU; H0 ile aynı çağrı)
    if (iter_ <= 1) {
        turbParCheck("turb_k", k);
        turbParCheck("turb_omega", omega);
        turbParCheck("turb_mut", mut);
    }
}

}  // namespace oscar
