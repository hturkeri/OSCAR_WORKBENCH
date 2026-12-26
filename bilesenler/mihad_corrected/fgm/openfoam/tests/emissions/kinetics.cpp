// SPDX-License-Identifier: GPL-3.0-or-later
// C interface of noxKinetics.H for verify.py. y: concentrations in State order.
#include "noxKinetics.H"
extern "C" void noxRate(int n, const double* y, const double* NO, int routes, double* out)
{
    const nox::Routes on{bool(routes&1), bool(routes&2), bool(routes&4), bool(routes&8), bool(routes&16), bool(routes&32)};
    for (int i = 0; i < n; ++i)
    {
        const double* p = y + 17*i;
        const nox::State s{p[0],p[1],p[2],p[3],p[4],p[5],p[6],p[7],p[8],p[9],p[10],p[11],p[12],p[13],p[14],p[15],p[16]};
        const nox::Rates r = nox::rates(s, NO[i], on);
        const nox::Radicals b = nox::radicals(s, on);
        out[4*i] = r.NO + r.yield*b.prompt - b.reburn*NO[i];
        out[4*i+1] = b.prompt + b.reburn*NO[i]; out[4*i+2] = r.oxidation; out[4*i+3] = r.yield;
    }
}
extern "C" void layerYield(int n, const double* C, const double* omega, const double* D, const double* q, double* yield)
{
    nox::layerYield(n, C, omega, D, 1, &q, yield);
}
