// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMThermo_H
#define FGMThermo_H
#include "psiThermo.H"
#include "FGMCombustion.H"
namespace Foam
{
// psiThermo-compatible, absolute-enthalpy table thermo for reactingFGMFoam.
class FGMThermo : public psiThermo
{
    FGMCombustion& chemistry_;
    volScalarField& ha_;
    scalar referencePressure_, pressureTolerance_;
    scalar sample(const string&,scalar T,label i,label patch=-1) const;
    tmp<scalarField> samples(const string&,const scalarField&,const labelList&) const;
    tmp<scalarField> samples(const string&,const scalarField&,label) const;
public:
    TypeName("FGMThermo");
    FGMThermo(const fvMesh&,FGMCombustion&,volScalarField&);
    virtual void correct();
    //- Abort if p leaves the single-pressure table tolerance.
    //  Separate from correct() so solvers can keep the original call order
    //  and check once per time step/iteration.
    void checkPressure() const;
    virtual word thermoName() const {return "FGM_absoluteEnthalpy";}
    virtual bool incompressible() const {return false;}
    virtual bool isochoric() const {return false;}
    virtual volScalarField& he(){return ha_;}
    virtual const volScalarField& he() const{return ha_;}
    virtual tmp<volScalarField> he(const volScalarField&,const volScalarField&) const;
    virtual tmp<scalarField> he(const scalarField&,const scalarField&,const labelList&) const;
    virtual tmp<scalarField> he(const scalarField&,const scalarField&,label) const;
    virtual tmp<volScalarField> hc() const {return chemistry_.property("hc_J_kg");}
    virtual tmp<scalarField> THE(const scalarField&,const scalarField&,const scalarField&,const labelList&) const;
    virtual tmp<scalarField> THE(const scalarField&,const scalarField&,const scalarField&,label) const;
    virtual tmp<volScalarField> Cp() const {return chemistry_.property("cp_J_kg_K");}
    virtual tmp<scalarField> Cp(const scalarField&,const scalarField& t,const labelList& c) const
        {return samples("cp_J_kg_K",t,c);}
    virtual tmp<scalarField> Cp(const scalarField&,const scalarField& t,label p) const
        {return samples("cp_J_kg_K",t,p);}
    virtual tmp<volScalarField> Cv() const {return chemistry_.property("cv_J_kg_K");}
    virtual tmp<scalarField> Cv(const scalarField&,const scalarField& t,label p) const
        {return samples("cv_J_kg_K",t,p);}
    virtual tmp<scalarField> rhoEoS(const scalarField&,const scalarField&,const labelList&) const;
    virtual tmp<volScalarField> gamma() const {return Cp()/Cv();}
    virtual tmp<scalarField> gamma(const scalarField& p,const scalarField& t,label i) const {return Cp(p,t,i)/Cv(p,t,i);}
    virtual tmp<volScalarField> Cpv() const {return Cp();}
    virtual tmp<scalarField> Cpv(const scalarField& p,const scalarField& t,label i) const {return Cp(p,t,i);}
    virtual tmp<volScalarField> CpByCpv() const {return Cp()/Cp();}
    virtual tmp<scalarField> CpByCpv(const scalarField&,const scalarField& t,label) const
        {return tmp<scalarField>(new scalarField(t.size(),1));}
    virtual tmp<volScalarField> W() const;
    virtual tmp<volScalarField> kappa() const {return chemistry_.property("lambda_W_m_K");}
    virtual tmp<scalarField> kappa(label p) const {return chemistry_.property("lambda_W_m_K").boundaryField()[p];}
    virtual tmp<volScalarField> alphahe() const {return alpha_;}
    virtual tmp<scalarField> alphahe(label p) const {return alpha_.boundaryField()[p];}
    virtual tmp<volScalarField> alphaEff(const volScalarField& at) const {return alpha_+at;}
    virtual tmp<scalarField> alphaEff(const scalarField& at,label p) const {return alpha_.boundaryField()[p]+at;}
    virtual tmp<volScalarField> kappaEff(const volScalarField& at) const {return kappa()+Cp()*at;}
    virtual tmp<scalarField> kappaEff(const scalarField& at,label p) const
        {return kappa(p)+chemistry_.property("cp_J_kg_K").boundaryField()[p]*at;}
};
}
#endif
