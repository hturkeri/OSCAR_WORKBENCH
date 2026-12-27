// SPDX-License-Identifier: GPL-3.0-or-later
// Weighted-sum-of-gray-gases data for CO2 + H2O mixtures.
// Smith, Shen & Friedman, J. Heat Transfer 104 (1982) 602: three gray gases
// and one clear window, tabulated for pH2O/pCO2 = 1 and 2.
// Plain C++: also compiled by tests without OpenFOAM.
#ifndef wsggWeights_H
#define wsggWeights_H
#include <algorithm>
namespace wsgg
{
// Gas 0 is the clear window; gases 1..3 are gray.
const int nGases = 4;

struct State
{
    double weight[nGases];       // emission weights, sum = 1
    double kappaPressure[nGases]; // absorption coefficient / (pCO2 + pH2O) [1/(m atm)]
};

// ratio = pH2O/pCO2. It is limited to the tabulated range 1..2, and the
// temperature to 300..2400 K (the published fit covers 600..2400 K).
inline State evaluate(const double ratio, const double temperature)
{
    static const double k[2][3] =
        {{0.4303, 7.055, 178.1}, {0.4201, 6.516, 131.9}};
    static const double b[2][3][4] =
    {
        {
            { 5.150e-1, -2.303e-4,  0.9779e-7, -1.494e-11},
            { 0.7749e-1, 3.399e-4, -2.297e-7,   3.770e-11},
            { 1.907e-1, -1.824e-4,  0.5608e-7, -0.5122e-11}
        },
        {
            { 6.508e-1, -5.551e-4,  3.029e-7,  -5.353e-11},
            {-0.2504e-1, 6.112e-4, -3.882e-7,   6.528e-11},
            { 2.718e-1, -3.118e-4,  1.221e-7,  -1.612e-11}
        }
    };
    const double s = std::min(std::max(ratio, 1.), 2.) - 1;
    const double T = std::min(std::max(temperature, 300.), 2400.);
    State out;
    out.weight[0] = 1;
    out.kappaPressure[0] = 0;
    for (int i = 0; i < 3; ++i)
    {
        double w[2];
        for (int j = 0; j < 2; ++j)
        {
            const double* c = b[j][i];
            w[j] = c[0] + T*(c[1] + T*(c[2] + T*c[3]));
        }
        out.weight[i + 1] = std::max((1 - s)*w[0] + s*w[1], 0.);
        out.weight[0] -= out.weight[i + 1];
        out.kappaPressure[i + 1] = (1 - s)*k[0][i] + s*k[1][i];
    }
    return out;
}

// Planck-mean absorption coefficient of soot [1/m] in the Rayleigh limit:
// 3.83 C0 fv T/C2 with C0 = 36 pi n k/((n^2 - k^2 + 2)^2 + 4 n^2 k^2) = 4.89 for
// the refractive index 1.57 - 0.56i (Smyth and Shaddix 1996), C2 = 0.014388 m K.
inline double sootAbsorption(const double volumeFraction, const double temperature)
{
    return 1302*std::max(volumeFraction, 0.)*temperature;
}
}
#endif
