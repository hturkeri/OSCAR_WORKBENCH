// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMSprayThermo_H
#define FGMSprayThermo_H
#include "FGMThermo.H"
#include "SpecieMixture.H"
#include "multiComponentMixture.H"
#include "thermoPhysicsTypes.H"
namespace Foam
{
typedef SpecieMixture<multiComponentMixture<gasHThermoPhysics>> FGMCarrierMixture;
// SLGThermo cross-casts fluidThermo to basicSpecieMixture. Bulk properties
// remain PDF properties; only individual species use JANAF/transport data.
class FGMSprayThermo : public FGMThermo, public FGMCarrierMixture
{
    FGMCombustion& reaction_;
    List<string> tableFields_;
    scalarList zWeights_, cWeights_;
    wordList compatibleVapors_;
public:
    FGMSprayThermo(const fvMesh&,FGMCombustion&,volScalarField&,const dictionary&);
    void syncSpecies();
    virtual void correct();
    const scalarList& zWeights() const {return zWeights_;}
    const scalarList& cWeights() const {return cWeights_;}
    const wordList& compatibleVapors() const {return compatibleVapors_;}
    using FGMThermo::rho;
    using FGMThermo::Cp;
    using FGMThermo::Cv;
    using FGMThermo::W;
    using FGMThermo::mu;
    using FGMThermo::kappa;
    virtual tmp<volScalarField> Cp() const {return FGMThermo::Cp();}
    virtual tmp<scalarField> Cp(const scalarField& p,const scalarField& t,label patch) const
        {return FGMThermo::Cp(p,t,patch);}
    virtual tmp<scalarField> Cp(const scalarField& p,const scalarField& t,const labelList& cells) const
        {return FGMThermo::Cp(p,t,cells);}
    virtual tmp<volScalarField> Cv() const {return FGMThermo::Cv();}
    virtual tmp<scalarField> Cv(const scalarField& p,const scalarField& t,label patch) const
        {return FGMThermo::Cv(p,t,patch);}
    virtual tmp<volScalarField> W() const {return FGMThermo::W();}
    virtual tmp<volScalarField> kappa() const {return FGMThermo::kappa();}
    virtual tmp<scalarField> kappa(label patch) const {return FGMThermo::kappa(patch);}
};
}
#endif
