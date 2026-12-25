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
class FGMCarrier : public FGMCarrierMixture
{
public:
    using FGMCarrierMixture::FGMCarrierMixture;
    virtual const scalarList& zWeights() const = 0;
    virtual const scalarList& cWeights() const = 0;
    virtual const wordList& compatibleVapors() const = 0;
};
template<class Thermo>
class FGMSprayModel : public Thermo, public FGMCarrier
{
    FGMCombustion& reaction_;
    List<string> tableFields_;
    scalarList zWeights_, cWeights_;
    wordList compatibleVapors_;
public:
    FGMSprayModel(const fvMesh&,FGMCombustion&,volScalarField&,const dictionary&);
    void syncSpecies();
    virtual void correct();
    const scalarList& zWeights() const {return zWeights_;}
    const scalarList& cWeights() const {return cWeights_;}
    const wordList& compatibleVapors() const {return compatibleVapors_;}
    using Thermo::rho;
    using Thermo::Cp;
    using Thermo::Cv;
    using Thermo::W;
    using Thermo::mu;
    using Thermo::kappa;
    virtual tmp<volScalarField> Cp() const {return Thermo::Cp();}
    virtual tmp<scalarField> Cp(const scalarField& p,const scalarField& t,label patch) const
        {return Thermo::Cp(p,t,patch);}
    virtual tmp<scalarField> Cp(const scalarField& p,const scalarField& t,const labelList& cells) const
        {return Thermo::Cp(p,t,cells);}
    virtual tmp<volScalarField> Cv() const {return Thermo::Cv();}
    virtual tmp<scalarField> Cv(const scalarField& p,const scalarField& t,label patch) const
        {return Thermo::Cv(p,t,patch);}
    virtual tmp<volScalarField> W() const {return Thermo::W();}
    virtual tmp<volScalarField> kappa() const {return Thermo::kappa();}
    virtual tmp<scalarField> kappa(label patch) const {return Thermo::kappa(patch);}
};
using FGMSprayThermo = FGMSprayModel<FGMThermo>;
using FGMRhoSprayThermo = FGMSprayModel<FGMRhoThermo>;
}
#endif
