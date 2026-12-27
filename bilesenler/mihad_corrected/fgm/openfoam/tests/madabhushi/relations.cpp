// SPDX-License-Identifier: GPL-3.0-or-later
// Relations of the Madabhushi breakup model against published values.
// No OpenFOAM: g++ -O2 relations.cpp && ./a.out
#include "../../src/madabhushiBreakup/madabhushiRelations.H"
#include <iostream>
#include <random>
#include <stdexcept>

using namespace madabhushi;

int checks = 0;

void check(bool ok, const char* name)
{
    if (!ok) throw std::runtime_error(name);
    ++checks;
}

bool close(double a, double b, double rel)
{
    return std::abs(a - b) <= rel*std::abs(b);
}

int main()
{
    // Jet-A case of Lambert et al. (We 1500, 5 bar, 0.457 mm)
    const double D = 457e-6, rhoL = 780, rhoG = 5.884, muL = 1.5e-3, sigma = 0.025;
    const double u = std::sqrt(1500*sigma/(rhoG*D));

    check(close(tStar(D, u, rhoL, rhoG), D/u*11.5136, 1e-4), "tStar");

    // Pilch and Erdman: values at and between the regime limits
    check(close(Tbreakup(15), 4.5590, 1e-3), "vibrational");
    check(close(Tbreakup(30), 5.0464, 1e-3), "bag");
    check(close(Tbreakup(100), 4.6036, 1e-3), "bag-and-stamen");
    check(close(Tbreakup(1500), 4.7575, 1e-3), "sheet stripping");
    check(Tbreakup(1e4) == 5.5, "wave crest stripping");
    // Neighbouring regimes meet within the scatter of the correlation
    for (double w : {18.0, 45.0, 351.0, 2670.0})
    {
        check(close(Tbreakup(w*(1 - 1e-9)), Tbreakup(w*(1 + 1e-9)), 0.06), "regime jump");
    }
    for (double w = 12.01; w < 1e4; w *= 1.01)
    {
        check(Tbreakup(w) > Tdef && Tstart(w) >= Tdef && Tstart(w) < Tbreakup(w), "time order");
    }

    check(close(discRatio(100), 2.9, 1e-12) && close(discRatio(99.999), 2.9, 1e-4), "disc width");

    // Hand calculation of eq. 7-9
    const double Oh = 1.5e-3/std::sqrt(780*2.9*457e-6*0.025);
    check(close(childSMD(D, 1500, muL, rhoL, sigma), 1.5*std::pow(Oh, 0.2)*D/std::pow(1500, 0.25), 1e-12), "SMD");
    std::cout << "first breakup, factor 0.4: SMD "
        << 0.4e6*childSMD(D, 1500, muL, rhoL, sigma) << " um, rim velocity "
        << rimVelocity(5, D, 1500, tStar(D, u, rhoL, rhoG)) << " m/s\n";

    // The sampled distribution returns the target SMD (equal-mass parcels)
    std::mt19937 gen(1);
    std::normal_distribution<double> gauss;
    double inverse = 0;
    const int n = 1000000;
    for (int i = 0; i < n; ++i) inverse += 1/rootNormalDiameter(50e-6, gauss(gen));
    const double smd = n/inverse;
    std::cout << "root-normal, target 50 um: " << 1e6*smd << " um\n";
    check(close(smd, 50e-6, 0.005), "root-normal SMD");

    // Wave: long-wave limit of the wavelength for a jet at rest is 9.02 r
    const Wave rest(D/2, 1e-6, rhoL, rhoG, 1e-9, sigma);
    check(close(rest.lambda, 9.02*D/2, 1e-3), "Rayleigh wavelength");
    check(rest.stripping(D/2, 0.61, 10) == 0, "no stripping of long waves");
    const Wave fast(D/2, u, rhoL, rhoG, muL, sigma);
    const double r = D/2, rate = fast.stripping(r, 0.61, 10);
    check(close(rate, (r - 0.61*fast.lambda)*fast.lambda*fast.omega/(37.26*r), 1e-12), "stripping");
    std::cout << "waves: child diameter (B0 2.44) " << 2e6*2.44*fast.lambda
        << " um, radius loss " << rate << " m/s\n";

    std::cout << checks << " checks passed\n";
}
