// OSCAR Private — Solver gerçekleştirmesinin dosyalar arası ortak başlıkları (yalnız iç kullanım; İP-8b0).
// Solver sınıfı solver.hpp'de tanımlıdır; üye işlevleri konuya göre bölünmüştür:
//   solver.cpp           kurucu, initFields, computeInletFluxes, updateBoundaryValues, run   ("core")
//   solver_grad.cpp      buildLsq, gradScalar, gradGauss, limit
//   solver_momentum.cpp  momentumPredictor
//   solver_pressure.cpp  skewCorrection, pressureCorrector, divPhiCell, continuityError
//   solver_energy.cpp    energyEquation
//   solver_reports.cpp   reports
// Birden çok dosyada gereken dosya-yerel yardımcılar buraya (inline) konur.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdio>

#include "solver.hpp"
