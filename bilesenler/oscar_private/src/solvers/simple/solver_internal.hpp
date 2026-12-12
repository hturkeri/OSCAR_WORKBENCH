// OSCAR Private — Solver gerçekleştirmesinin dosyalar arası ortak başlıkları (yalnız iç kullanım; İP-8b0).
// Solver sınıfı solver.hpp'de tanımlıdır; üye işlevleri konuya göre bölünmüştür:
//   solver.cpp           kurucu, initFields, computeInletFluxes, updateBoundaryValues, run   ("core")
//   solver_grad.cpp      buildLsq, gradScalar, gradGauss, limit
//   solver_momentum.cpp  momentumPredictor
//   solver_pressure.cpp  skewCorrection, pressureCorrector, divPhiCell, continuityError
//   solver_energy.cpp    energyEquation
//   solver_reports.cpp   reports
//   turbulence.cpp       türbülans altyapısı (duvar mesafesi, duvar fonksiyonları, solveTurbScalar); modeller turbulence/
// Birden çok dosyada gereken dosya-yerel yardımcılar buraya (inline) konur.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdio>

#include "parallel/context/parctx.hpp"
#include "solvers/simple/solver.hpp"

namespace oscar {

// İşlemci yüzü kanonik enterpolasyonu: GLOBAL sahip ağırlığı w; (sahip, komşu) = sign > 0 ? (yerel, halo) : (halo, yerel).
// Seri iç yüz ifadesi "w * a_sahip + (1 - w) * a_komşu" ile aynı işlem sırası -> iki tarafta ve seride bit aynı.
template <class T>
inline T pfInterp(const ProcFaceGeom& G, const T& loc, const T& hal) {
    if (Solver::testCorruptProcKernel) return G.w * loc + (1 - G.w) * hal;   // bozma testi (kanonik değil)
    return G.sign > 0 ? G.w * loc + (1 - G.w) * hal : G.w * hal + (1 - G.w) * loc;
}

}  // namespace oscar
