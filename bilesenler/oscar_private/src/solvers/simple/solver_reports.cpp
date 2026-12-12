// OSCAR Private — Solver: yama raporları (İP-8b0: solver.cpp'den mekanik taşıma, davranış değişmedi).
#include "parallel/context/parctx.hpp"
#include "solvers/simple/solver_internal.hpp"

namespace oscar {

// ------------------------------------------------------------------------------------------- raporlar
// İP-8b5 / koordinatör sözleşmesi:
//  * reports(): YEREL-KISMİ (rank'ın kendi yüzleri; iletişim YOK, toplu değil). Seride bugünkü değerle bit aynı. Alanlar yerel yüzlerden:
//    nFaces, area (Σ A), massFlow (Σ φ), force/forcePressure/forceViscous (Σ), heatRate (Σ) TOPLAMDIR (global = rank toplamı);
//    pAvg/TAvgArea/Uavg/yPlusAvg yerel alan-ağırlıklı ORTALAMA, TAvgMass yerel kütle-ağırlıklı ortalama, yPlusMax yerel maks'tır
//    (bunlar global olarak toplanamaz: globalReports() kullanın). foam_reports.* yalnız force* toplamlarını kullanır ve kendisi gReduce eder.
//  * globalReports(): TOPLU (paralelde tüm rank'lar aynı sırada çağırmalı; seride reports() ile aynı). Yerel TOPLAMLAR (alan, debi,
//    p·A, T·A, U·A, Σφ·T, ısı, kuvvetler, y+·A, yüz sayısı; y+ maks: Max) TEK vektör gReduce (binomial ağaç) ile globale indirgenir;
//    ortalamalar/oranlar indirgemeden SONRA global toplamlardan türetilir. summary.json/stdout için bunu kullanın.
std::vector<PatchReport> Solver::reports() const { return reportsImpl(false); }
std::vector<PatchReport> Solver::globalReports() const { return reportsImpl(true); }

std::vector<PatchReport> Solver::reportsImpl(bool global) const {
    const label nI = m_.nInternalFaces();
    const scalar cp = cs_.fluid.cp, mu = cs_.fluid.mu;
    std::vector<PatchReport> out;
    std::vector<scalar> sumPhiTs;   // yama başına Σ φ T (yerel kısmi; paralelde global)
    for (size_t pi = 0; pi < static_cast<size_t>(nOrigPatches_); ++pi) {   // İP-8b1: yalnız özgün yamalar
        const Patch& pt = m_.patches[pi];
        const BoundarySpec& bs = cs_.boundaries[pi];
        PatchReport r;
        r.name = pt.name;
        r.type = bs.flow == FlowBc::Wall ? std::string("wall/") + thermalBcName(bs.thermal) : flowBcName(bs.flow);
        r.nFaces = pt.size;
        if (bs.flow == FlowBc::Empty) { out.push_back(r); sumPhiTs.push_back(0.0); continue; }
        scalar sumPhiT = 0;
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            const size_t bf = size_t(f - nI);
            const label c = m_.owner[f];
            const scalar A = m_.magSf[f];
            r.area += A;
            r.massFlow += phi[f];
            r.pAvg += pb[bf] * A;
            r.TAvgArea += Tb[bf] * A;
            r.Uavg += Ub[bf] * A;
            sumPhiT += phi[f] * Tb[bf];
            if (bs.flow == FlowBc::Wall) {
                r.heatRate += qWall[bf] * A;
                const Vec3 n = m_.Sf[f] / std::max(A, VSMALL);
                Vec3 du = U[c] - Ub[bf];
                du -= dot(du, n) * n;
                scalar muW = mu + (turbulent() ? mutb[bf] : 0.0);
                const Vec3 fP = pb[bf] * m_.Sf[f], fV = muW * A / m_.wallDist[f] * du;
                r.force += fP + fV;
                r.forcePressure += fP;
                r.forceViscous += fV;
                if (turbulent()) {
                    r.yPlusAvg += yPlusb[bf] * A;
                    r.yPlusMax = std::max(r.yPlusMax, yPlusb[bf]);
                }
            } else if (bs.flow != FlowBc::Symmetry) {
                r.heatRate += -cp * phi[f] * Tb[bf] + qWall[bf] * A;   // akışkana giren entalpi + iletim (+ içeri)
            }
        }
        out.push_back(r);
        sumPhiTs.push_back(sumPhiT);
    }
    // global indirgeme (paralel): [nFaces, area, massFlow, pA, TA, UA(3), heatRate, force(3), fP(3), fV(3), yPlusA, sumPhiT, yPlusMax(Max)]
    if (par_ && global) {
        constexpr size_t K = 21;
        std::vector<scalar> v(out.size() * K, 0.0);
        std::vector<ReduceOp> ops(v.size(), ReduceOp::Sum);
        for (size_t i = 0; i < out.size(); ++i) ops[i * K + 20] = ReduceOp::Max;   // yPlusMax
        for (size_t i = 0; i < out.size(); ++i) {
            const PatchReport& r = out[i];
            scalar* q = v.data() + i * K;
            q[0] = scalar(r.nFaces);
            q[1] = r.area;
            q[2] = r.massFlow;
            q[3] = r.pAvg;
            q[4] = r.TAvgArea;
            for (int d = 0; d < 3; ++d) q[5 + d] = r.Uavg[d];
            q[8] = r.heatRate;
            for (int d = 0; d < 3; ++d) {
                q[9 + d] = r.force[d];
                q[12 + d] = r.forcePressure[d];
                q[15 + d] = r.forceViscous[d];
            }
            q[18] = r.yPlusAvg;
            q[19] = sumPhiTs[i];
            q[20] = r.yPlusMax;
        }
        par_->gReduce(v, ops);
        for (size_t i = 0; i < out.size(); ++i) {
            PatchReport& r = out[i];
            const scalar* q = v.data() + i * K;
            r.nFaces = label(q[0]);
            r.area = q[1];
            r.massFlow = q[2];
            r.pAvg = q[3];
            r.TAvgArea = q[4];
            for (int d = 0; d < 3; ++d) r.Uavg[d] = q[5 + d];
            r.heatRate = q[8];
            for (int d = 0; d < 3; ++d) {
                r.force[d] = q[9 + d];
                r.forcePressure[d] = q[12 + d];
                r.forceViscous[d] = q[15 + d];
            }
            r.yPlusAvg = q[18];
            sumPhiTs[i] = q[19];
            r.yPlusMax = q[20];
        }
    }
    for (size_t i = 0; i < out.size(); ++i) {
        PatchReport& r = out[i];
        const BoundarySpec& bs = cs_.boundaries[i];
        if (bs.flow == FlowBc::Empty) continue;
        if (r.area > 0) {
            r.pAvg /= r.area;
            r.TAvgArea /= r.area;
            r.Uavg /= r.area;
            r.yPlusAvg /= r.area;
        }
        r.TAvgMass = std::fabs(r.massFlow) > 1e-300 ? sumPhiTs[i] / r.massFlow : r.TAvgArea;
    }
    return out;
}

}  // namespace oscar
