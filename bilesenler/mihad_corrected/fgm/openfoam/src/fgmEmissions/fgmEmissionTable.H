// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmEmissionTable_H
#define fgmEmissionTable_H
#include "FGMTable.H"
#include <vector>
namespace Foam
{
//- Source terms of NO, HCN and CO on the axes of an existing fgmTable.
//
//  Prompt NO and reburning need the CH radicals of the thin layer where the fuel
//  burns. A cell of the flow has one mean c, mostly close to 1, so reading them at
//  that c overstates them (Sandia D: 2.5 times). They are tied to the progress
//  made instead: rate = yield(Z)*omega_C, with the yield of the laminar flame
//  layer (nox::layerYield).
//
//  The other rates are evaluated from T, rho and composition of the undisturbed
//  flamelets (the Zseg = 0 slice of the table) and averaged over the beta PDF of
//  Z. The table file needs no extra column. Only what the equations need is
//  kept, in single precision; the table itself is released after reading.
class fgmEmissionTable
{
public:
    //- NO mass fractions at which the nonlinear part is tabulated
    static const std::vector<scalar>& noLevels();
    enum column
    {
        cU, cB, hMin, hAd, hMax,            // coordinates
        density, gamma, YO2, YH2O, R,       // state [SI], gamma = lambda/cp
        YCO,                                // CO of the table
        coRate,                             // CO made with the progress variable [kg/m3/s]
        coBack, coBackY,                    // k and k*Y_CO of CO + OH = CO2 + H  [1/s]
        hcnRate, hcnReburn, hcnLoss,        // [kg/m3/s], [1/s] of NO, [1/s] of HCN
        noFirst                             // then the columns of enum noColumn per level
    };
    //- NO rate [kg/m3/s], NO made of oxidised HCN [1/s of HCN], NO made with the prompt HCN [kg/m3/s]
    enum noColumn { noRate, noOxidation, noPrompt, nNoColumns };
private:
    scalarField axes_[4];
    label n_;
    std::vector<float> data_;
    bool hasNO_;

    void build(const fileName&, const dictionary& routes, bool wantNO);
    static label bracket(const scalarField& axis, scalar x, scalar& t);
public:
    //- One interpolated point
    class Point
    {
        const float* row_[16];
        scalar w_[16];
        friend class fgmEmissionTable;
    public:
        scalar operator()(const label column) const
        {
            scalar sum = 0;
            for (label i = 0; i < 16; ++i) sum += w_[i]*row_[i][column];
            return sum;
        }
        //- Value of a noColumn at the NO mass fraction Y
        scalar level(const label offset, const scalar Y) const;
    };
    fgmEmissionTable(const fileName&, const dictionary& routes, bool wantNO);
    Point at(scalar Z, scalar variance, scalar C, scalar h) const;
    bool hasNO() const { return hasNO_; }
};
}
#endif
