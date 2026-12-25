// SPDX-License-Identifier: GPL-3.0-or-later
#include "basicSprayCloud.H"
#include "LiquidEvaporationBoil.H"
#include <cmath>

namespace Foam
{

// Single-component convection/diffusion Law 2 mass transfer. The inherited
// boiling, critical limits and enthalpy coupling use the OpenFOAM models.
template<class CloudType>
class FgmLaw2Evaporation : public LiquidEvaporationBoil<CloudType>
{
    using Base = LiquidEvaporationBoil<CloudType>;

public:
    TypeName("fgmLaw2Evaporation");

    FgmLaw2Evaporation(const dictionary& dict, CloudType& cloud)
    :
        Base(dict, cloud)
    {
        if (this->activeLiquids_.size() != 1 || this->liquids_.size() != 1)
        {
            FatalErrorInFunction << "fgmLaw2Evaporation requires a pure liquid"
                << exit(FatalError);
        }
    }

    autoPtr<PhaseChangeModel<CloudType>> clone() const override
    {
        return autoPtr<PhaseChangeModel<CloudType>>(new FgmLaw2Evaporation(*this));
    }

    void calculate
    (
        const scalar dt, const label celli, const scalar Re, const scalar Pr,
        const scalar d, const scalar nu, const scalar rho, const scalar T,
        const scalar Ts, const scalar pc, const scalar Tc, const scalarField& X,
        const scalarField& solMass, const scalarField& liqMass,
        scalarField& dMassPC
    ) const override
    {
        const label lid = this->liqToLiqMap_[0];
        const label gid = this->liqToCarrierMap_[0];
        const auto& liquid = this->liquids_.properties()[lid];
        const scalar pv = liquid.pv(pc, T);
        if (T >= liquid.Tc() - SMALL || pv >= 0.999*pc)
        {
            Base::calculate(dt, celli, Re, Pr, d, nu, rho, T, Ts, pc, Tc,
                X, solMass, liqMass, dMassPC);
            return;
        }

        const auto& gas = this->owner().thermo().carrier();
        const scalar Ybulk = gas.Y()[gid][celli];
        if (Ybulk >= 1) return;

        // Preserve the relative composition of all non-vapour carrier species.
        scalar dryMoles = 0;
        forAll(gas.Y(), i)
        {
            if (i != gid) dryMoles += gas.Y()[i][celli]/gas.W(i);
        }
        if (dryMoles <= 0) return;
        const scalar Wdry = (1 - Ybulk)/dryMoles;
        const scalar Xs = pv/pc;
        const scalar Ys = Xs*gas.W(gid)/(Xs*gas.W(gid) + (1 - Xs)*Wdry);
        if (Ys <= Ybulk) return;

        const scalar Dab = liquid.D(pc, Ts);
        const scalar Sh = this->Sh(Re, nu/Dab);
        const scalar BM = (Ys - Ybulk)/(1 - Ys);
        dMassPC[lid] += dt*constant::mathematical::pi*d*Sh*Dab
            *this->owner().rho()[celli]*std::log1p(BM);
    }
};

} // namespace Foam

makePhaseChangeModelType(FgmLaw2Evaporation, basicSprayCloud);
