// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef noxKinetics_H
#define noxKinetics_H
#include <algorithm>
#include <cmath>
//- NO formation and destruction rate from the major species and radicals of a
//  flamelet table whose mechanism need not contain any nitrogen chemistry.
//  Plain C++ (no OpenFOAM types), so tests/emissions can compare it with Cantera.
//  Units: kmol, m3, s, K.
//
//  Routes            source of the rate constants
//  thermal           extended Zeldovich, Hanson and Salimian (1984)
//  prompt            CH + N2 = HCN + N of GRI-Mech 2.11. The GRI-Mech 3.0 rate (option)
//                    is twice as fast and overpredicts NO of the Sandia piloted
//                    flames by about 2 (Cao and Pope, Combust. Flame 143 (2005) 450).
//                    Without CH in the table, CH is in
//                    quasi-steady state with CH2 (GRI-Mech 3.0 rates)
//  N2O               O + N2 + M, N2O + O, H, OH (GRI-Mech 3.0), N2O quasi-steady
//  NNH               N2 + H = NNH in equilibrium, NNH + O (GRI-Mech 3.0)
//  reburn            NO + CH, CH2, CH3, HCCO (GRI-Mech 3.0)
//
//  HCN is transported next to NO: the prompt route and reburning feed it on the
//  rich side and O and OH consume it (GRI-Mech 3.0) after it has mixed with
//  leaner gas. The nitrogen atoms it frees, and those split off N2, form one pool
//  (N, NH) in quasi-steady state. The pool is oxidised to NO or recombines with
//  NO to N2.
namespace nox
{
struct State
{
    double T, M;                                  // total concentration M
    double O2, O, H, OH, H2, H2O, CO, CO2, N2;
    double CH, CH2, CH2S, CH3, CH4, HCCO;         // CH < 0: not in the table
};

struct Routes { bool thermal, prompt, n2o, nnh, reburn, gri30Prompt; };

inline double arrhenius(double A, double b, double Ta, double T)
{
    return A*std::pow(T, b)*std::exp(-Ta/T);
}

//- CH in quasi-steady state with CH2 and singlet CH2
inline double steadyCH(const State& s)
{
    const double T = s.T;
    const double made =
        s.CH2*(arrhenius(8.64e11, -0.20714, 76.8, T)*s.H + arrhenius(1.13e4, 2, 1509.7, T)*s.OH)
      + s.CH2S*3e10*s.H;
    const double lost =
        arrhenius(1.08e11, 0, 1565, T)*s.H2 + arrhenius(5.71e9, 0, -379.9, T)*s.H2O
      + 6.71e10*s.O2 + 5.7e10*s.O + 3e10*s.OH + 1.65e11*s.H + 6e10*s.CH4 + 3e10*s.CH3
      + arrhenius(1.9e11, 0, 7947, T)*s.CO2;
    return lost > 0 ? made/lost : 0;
}

//- Hydrocarbon radicals live in the thin layer where the fuel burns
struct Radicals
{
    double prompt;      // CH + N2 -> HCN + N               [kmol/m3/s]
    double reburn;      // NO + CHi -> HCN, per NO          [1/s]
};
inline Radicals radicals(const State& s, const Routes& on)
{
    const double T = s.T;
    Radicals r{0, 0};
    if (T < 600 || s.N2 <= 0) return r;
    const double CH = s.CH >= 0 ? s.CH : steadyCH(s);
    if (on.prompt)
        r.prompt = (on.gri30Prompt ? arrhenius(3.12e6, 0.88, 10130, T) : arrhenius(2.86e5, 1.1, 10266, T))*CH*s.N2;
    if (on.reburn)
    {
        r.reburn = 8.18e10*CH + 9e9*s.HCCO
          + (s.CH2 + s.CH2S)*(arrhenius(3.1e14, -1.38, 639.1, T) + arrhenius(2.9e11, -0.69, 382.5, T)
              + arrhenius(3.8e10, -0.36, 291.9, T))
          + s.CH3*(arrhenius(9.6e10, 0, 14493, T) + arrhenius(1e9, 0, 10945, T));
    }
    return r;
}

//- Everything else at the NO concentration NO. With the radicals and [HCN]:
//    d[NO]/dt  = NO + yield*(oxidation*[HCN] + prompt) - reburn*NO
//    d[HCN]/dt = prompt + reburn*NO - oxidation*[HCN]
struct Rates
{
    double NO;          // thermal, N2O, NNH and their reverse  [kmol/m3/s]
    double oxidation;   // HCN oxidation                        [1/s]
    double yield;       // NO made per N or HCN of the pool, -1 (all to N2) ... 1
};
inline Rates rates(const State& s, const double NO, const Routes& on)
{
    const double T = s.T;
    if (T < 600 || s.N2 <= 0) return Rates{0, 0, 0};

    // N2 split per second, by route
    const double thermal = on.thermal ? 1.8e11*std::exp(-38370/T)*s.O*s.N2 : 0;
    double nitrous = 0;
    if (on.n2o)
    {
        // N2O + M = N2 + O + M, Lindemann fall-off with GRI-Mech 3.0 efficiencies
        const double third = s.M + 5*s.H2O + s.CO2 + 0.5*s.CO + s.H2 + s.CH4;
        const double low = arrhenius(6.37e11, 0, 28502, T)*third, high = arrhenius(7.91e10, 0, 28190, T);
        const double split = low*high/(low + high);
        const double made = split/arrhenius(6.68933e9, -1.4413, 20903.8, T)*s.O*s.N2;
        const double toNO = arrhenius(2.9e10, 0, 11649, T)*s.O;
        const double lost = split + toNO + arrhenius(1.4e9, 0, 5439.7, T)*s.O
          + arrhenius(3.87e11, 0, 9500.6, T)*s.H + arrhenius(2e9, 0, 10597.6, T)*s.OH;
        nitrous = lost > 0 ? made*toNO/lost : 0;
    }
    const double nnh = on.nnh
      ? 7e10*arrhenius(1.66307e-5, 0.63401, 3304.4, T)*s.N2*s.H*s.O : 0;

    // NO turned back into N
    const double back = arrhenius(3.8e6, 1, 20820, T)*s.O + arrhenius(1.7e11, 0, 24560, T)*s.H;
    const double recombine = arrhenius(3.8e10, 0, 425, T);
    const double oxidise = arrhenius(1.8e7, 1, 4680, T)*s.O2 + arrhenius(7.1e10, 0, 450, T)*s.OH;

    // Thermal and NNH: one NO at once and one N in the pool
    const double loss = recombine*NO + oxidise;
    const double toN2 = loss > 0 ? recombine*NO/loss : 0;     // share of the pool ending as N2
    const double direct = thermal + nnh;
    Rates r;
    r.yield = 1 - 2*toN2;
    r.NO = direct + 2*nitrous - back*NO + (direct + back*NO)*r.yield;
    r.oxidation = s.O*(arrhenius(20.3 + 5.07, 2.64, 2506, T) + arrhenius(3.91e6, 1.58, 13385.8, T))
      + s.OH*(arrhenius(1.1e3, 2.03, 6728.1, T) + arrhenius(4.4, 2.26, 3220.6, T) + arrhenius(0.16, 2.56, 4529, T));
    return r;
}

//- Mean of a radical rate q over a premixed flame layer, per unit progress C made.
//
//  A steady flame balances convection, diffusion and source of C. With the
//  diffusive flux G = D dC/dx as function of C:  dG/dC = m - D*omega/G,
//  G = 0 at both ends; m is the eigenvalue (mass burning rate). Then
//    yield = int q dx / int omega dx = int q D/G dC / (m (C_b - C_u)).
//  n nodes: C, omega_C [kg/m3/s], D = rho*diffusivity [kg/m/s], q[k][node].
inline void layerYield
(
    const int n, const double* C, const double* omega, const double* D,
    const int nq, const double* const* q, double* yield
)
{
    for (int k = 0; k < nq; ++k) yield[k] = 0;
    const double span = C[n-1] - C[0];
    double peak = 0;
    for (int i = 0; i < n; ++i) peak = std::max(peak, omega[i]*D[i]);
    if (span < 1e-6 || peak <= 0) return;
    const int sub = 8;
    double sums[8];
    // March from the unburnt side; false when G falls to 0 before the burnt end
    const auto march = [&](const double m, const bool collect)
    {
        double G = 0;
        for (int k = 0; k < nq; ++k) sums[k] = 0;
        for (int i = 0; i < n - 1; ++i)
        {
            const double h = (C[i+1] - C[i])/sub;
            for (int j = 0; j < sub; ++j)
            {
                const double t = (j + 0.5)/sub;
                const double source = std::max(0., (1-t)*omega[i] + t*omega[i+1])*((1-t)*D[i] + t*D[i+1]);
                // Implicit midpoint: G - G0 = m h - source h/Gm with Gm = (G + G0)/2
                const double g = G + 0.5*m*h, disc = g*g - 2*source*h;
                if (disc <= 0) return false;
                const double Gm = 0.5*(g + std::sqrt(disc));
                if (collect && i < n - 2)
                    for (int k = 0; k < nq; ++k)
                        sums[k] += ((1-t)*q[k][i] + t*q[k][i+1])*((1-t)*D[i] + t*D[i+1])/Gm*h;
                G = 2*Gm - G;
                if (G <= 0) return false;
            }
        }
        return true;
    };
    double low = 0, high = 4*std::sqrt(peak/span);
    while (!march(high, false)) high *= 2;
    for (int i = 0; i < 50; ++i) { const double m = 0.5*(low + high); if (march(m, false)) high = m; else low = m; }
    march(high, true);
    for (int k = 0; k < nq; ++k) yield[k] = sums[k]/(high*span);
}
}
#endif
