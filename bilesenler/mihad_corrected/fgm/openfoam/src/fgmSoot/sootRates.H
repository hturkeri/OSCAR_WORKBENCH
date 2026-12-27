// SPDX-License-Identifier: GPL-3.0-or-later
// Moss-Brookes rate constants (Brookes and Moss, Combust. Flame 116, 1999) and
// the gas-phase part of the rates. SI units with kmol.
#ifndef sootRates_H
#define sootRates_H
#include "dictionary.H"
#include <cmath>
namespace Foam
{
namespace soot
{
constexpr scalar NA = 6.02214076e26;    // [1/kmol]
constexpr scalar RR = 8314.46261815324; // [J/kmol/K]
//- Transported number of particles per kg of gas is nSoot*Nnorm
constexpr scalar Nnorm = 1e15;

struct Constants
{
    //- Inception: Cinc [C2H2] exp(-Tinc/T) [kmol/m3/s]
    scalar Cinc, Tinc;
    //- Mass of an incipient particle [kg/kmol]
    scalar Mp;
    //- Coagulation [-]
    scalar Ccoag;
    //- Surface growth Cgrowth [C2H2]^mGrowth exp(-Tgrowth/T) [kg/m2/s]:
    //  Cgrowth is in kg m/kmol/s when mGrowth = 1
    scalar Cgrowth, Tgrowth, mGrowth;
    //- Oxidation by OH (Fenimore and Jones) [kg m/kmol/sqrt(K)/s], [-]
    scalar Coh, etaOH;
    //- Oxidation by O2 (Lee et al.) [kg m/kmol/sqrt(K)/s], [K]. 0 = off
    scalar CO2, TO2;
    //- Scale of the whole oxidation rate [-]
    scalar Cox;
    //- Soot density [kg/m3]
    scalar rho;

    void read(const dictionary& d)
    {
        const auto get = [&](const char* name, const scalar value)
        {
            const scalar x = d.getOrDefault<scalar>(name, value);
            if (!(x >= 0) || !std::isfinite(x))
            {
                FatalIOErrorInFunction(d)
                    << name << " must be finite and not negative"
                    << exit(FatalIOError);
            }
            return x;
        };
        Cinc = get("inceptionRate", 54);
        Tinc = get("inceptionTemperature", 21100);
        Mp = get("inceptionMass", 144);
        Ccoag = get("coagulation", 1);
        Cgrowth = get("growthRate", 11700);
        Tgrowth = get("growthTemperature", 12100);
        mGrowth = get("growthExponent", 1);
        Coh = get("oxidationRateOH", 105.8125);
        etaOH = get("collisionEfficiencyOH", 0.04);
        CO2 = get("oxidationRateO2", 0);
        TO2 = get("oxidationTemperatureO2", 19778);
        Cox = get("oxidationScale", 0.015);
        rho = get("sootDensity", 1800);
        if (Mp <= 0 || rho <= 0)
        {
            FatalIOErrorInFunction(d)
                << "inceptionMass and sootDensity must be positive"
                << exit(FatalIOError);
        }
    }
};

//- Rates of one gas state. Concentrations in kmol/m3.
struct Rates
{
    scalar inception;   // [kmol/m3/s]
    scalar growth;      // [kg/m2/s]
    scalar oxidation;   // [kg/m2/s]
    Rates
    (
        const Constants& k, const scalar T,
        const scalar c2h2, const scalar oh, const scalar o2
    )
    :
        inception(k.Cinc*c2h2*std::exp(-k.Tinc/T)),
        growth(k.Cgrowth*std::pow(c2h2, k.mGrowth)*std::exp(-k.Tgrowth/T)),
        oxidation
        (
            k.Cox*std::sqrt(T)
           *(k.Coh*k.etaOH*oh + k.CO2*o2*std::exp(-k.TO2/T))
        )
    {}
};

//- Surface area per volume [m2/m3] = areaFactor*N^(1/3)*M^(2/3)
//  for N particles and M kg of soot per m3 of gas
inline scalar areaFactor(const Constants& k)
{
    return std::cbrt(constant::mathematical::pi)*std::pow(6/k.rho, 2./3.);
}
//- Diameter of the mean particle [m]
inline scalar diameter(const Constants& k, const scalar M, const scalar N)
{
    return std::cbrt(6*M/(constant::mathematical::pi*k.rho*N));
}
//- Diameter of an incipient particle [m]
inline scalar minDiameter(const Constants& k)
{
    return diameter(k, k.Mp/NA, 1);
}
//- Coagulation: dN/dt = -coagulation()*N^2 [m3/s]
inline scalar coagulation(const Constants& k, const scalar T, const scalar d)
{
    return k.Ccoag*std::sqrt(24*RR*T/(k.rho*NA)*d);
}
}
}
#endif
