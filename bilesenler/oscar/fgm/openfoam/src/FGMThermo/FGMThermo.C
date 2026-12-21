// SPDX-License-Identifier: GPL-3.0-or-later
#include "FGMThermo.H"
#include "mixedFvPatchFields.H"
namespace Foam
{
defineTypeNameAndDebug(FGMThermo,0);
FGMThermo::FGMThermo(const fvMesh& mesh,FGMCombustion& chemistry,volScalarField& ha)
: psiThermo(mesh,word::null),chemistry_(chemistry),ha_(ha),
  referencePressure_(get<scalar>("referencePressure")),
  pressureTolerance_(getOrDefault<scalar>("relativePressureTolerance",.05))
{
    if(referencePressure_<=0 || pressureTolerance_<0)
        FatalErrorInFunction<<"Invalid table pressure settings"<<exit(FatalError);
    if(mag(referencePressure_-chemistry_.table().referencePressure())>referencePressure_*1e-8)
        FatalErrorInFunction<<"Table and thermo reference pressures differ; run prepare_table.py"<<exit(FatalError);
    chemistry_.table().field("R_J_kg_K");
    chemistry_.table().field("cv_J_kg_K");
    chemistry_.table().field("hc_J_kg");
    correct();
    psi_.oldTime();
}
void FGMThermo::correct()
{
    // Fixed T supplies the energy Dirichlet value through the table inversion.
    // A solved ha equation needs fixedValue coefficients; calculated alone
    // cannot provide gradientInternalCoeffs for the diffusion operator.
    // The written initial ha value is overwritten here, not an independent BC.
    forAll(T_.boundaryField(),p)
    {
        const auto& tp=T_.boundaryField()[p];
        if(tp.type()!="calculated" && tp.fixesValue() && !isA<mixedFvPatchScalarField>(tp))
        {
            if(ha_.boundaryField()[p].type()!="calculated" && ha_.boundaryField()[p].type()!="fixedValue")
                FatalErrorInFunction<<"Fixed T requires fixedValue ha (table-updated) on "<<tp.patch().name()
                    <<"; otherwise prescribe ha with calculated T"<<exit(FatalError);
            forAll(tp,i)
                ha_.boundaryFieldRef()[p][i]=chemistry_.table().enthalpyAtTemperature
                (chemistry_.Z().boundaryField()[p][i],chemistry_.variance().boundaryField()[p][i],
                 chemistry_.progress().boundaryField()[p][i],tp[i]);
        }
    }
    chemistry_.correct();
    T_.primitiveFieldRef()=chemistry_.property("T_K").primitiveField();
    forAll(T_.boundaryField(),p)
        if(!isA<mixedFvPatchScalarField>(T_.boundaryField()[p])
            && (T_.boundaryField()[p].type()=="calculated" || !T_.boundaryField()[p].fixesValue()))
            T_.boundaryFieldRef()[p]==chemistry_.property("T_K").boundaryField()[p];
    // Fixed-table chemistry with small ideal-gas pressure corrections only.
    psi_==chemistry_.property("rho_kg_m3")/dimensionedScalar("pRef",dimPressure,referencePressure_);
    mu_==chemistry_.property("mu_Pa_s");
    alpha_==chemistry_.property("lambda_W_m_K")/chemistry_.property("cp_J_kg_K");
    checkPressure();
}
void FGMThermo::checkPressure() const
{
    scalar error=max(mag(p_.primitiveField()/referencePressure_-1));
    forAll(p_.boundaryField(),p)
        if(p_.boundaryField()[p].size())error=max(error,max(mag(p_.boundaryField()[p]/referencePressure_-1)));
    reduce(error,maxOp<scalar>());
    if(error>pressureTolerance_)
        FatalErrorInFunction<<"Pressure outside single-pressure table tolerance: "<<error<<exit(FatalError);
}
scalar FGMThermo::sample(const string& name,scalar t,label i,label patch) const
{
    auto at=[&](const volScalarField& f){return patch<0?f[i]:f.boundaryField()[patch][i];};
    const auto& tab=chemistry_.table();
    scalar z=at(chemistry_.Z()),v=at(chemistry_.variance()),C=at(chemistry_.progress());
    scalar h=tab.enthalpyAtTemperature(z,v,C,t);
    if(name=="h_J_kg")return h;
    auto q=tab.coordinates(z,v,C,h);
    return tab.lookup(tab.field(name),q.z,q.g,q.c,q.eta);
}
tmp<scalarField> FGMThermo::samples(const string& n,const scalarField& t,const labelList& cells) const
{
    tmp<scalarField> r(new scalarField(t.size()));
    forAll(t,i)r.ref()[i]=sample(n,t[i],cells[i]);
    return r;
}
tmp<scalarField> FGMThermo::samples(const string& n,const scalarField& t,label patch) const
{
    tmp<scalarField> r(new scalarField(t.size()));
    forAll(t,i)r.ref()[i]=sample(n,t[i],i,patch);
    return r;
}
tmp<scalarField> FGMThermo::he(const scalarField&,const scalarField& t,const labelList& c) const
{return samples("h_J_kg",t,c);}
tmp<scalarField> FGMThermo::he(const scalarField&,const scalarField& t,label p) const
{return samples("h_J_kg",t,p);}
tmp<volScalarField> FGMThermo::he(const volScalarField&,const volScalarField& t) const
{
    tmp<volScalarField> r(new volScalarField(IOobject("FGM_hOfT",t.time().timeName(),t.mesh(),
        IOobject::NO_READ,IOobject::NO_WRITE,false),ha_));
    forAll(t,i)r.ref().primitiveFieldRef()[i]=sample("h_J_kg",t[i],i);
    forAll(t.boundaryField(),p)forAll(t.boundaryField()[p],i)
        r.ref().boundaryFieldRef()[p][i]=sample("h_J_kg",t.boundaryField()[p][i],i,p);
    return r;
}
tmp<scalarField> FGMThermo::THE(const scalarField& h,const scalarField&,const scalarField&,const labelList& cells) const
{
    tmp<scalarField> t(new scalarField(h.size()));
    const auto& tab=chemistry_.table();
    const label iT=tab.field("T_K");
    forAll(h,i)
    {
        label k=cells[i];auto q=tab.coordinates(chemistry_.Z()[k],chemistry_.variance()[k],chemistry_.progress()[k],h[i]);
        t.ref()[i]=tab.lookup(iT,q.z,q.g,q.c,q.eta);
    }
    return t;
}
tmp<scalarField> FGMThermo::THE(const scalarField& h,const scalarField&,const scalarField&,label p) const
{
    tmp<scalarField> t(new scalarField(h.size()));
    const auto& tab=chemistry_.table();
    const label iT=tab.field("T_K");
    forAll(h,i)
    {
        auto q=tab.coordinates(chemistry_.Z().boundaryField()[p][i],chemistry_.variance().boundaryField()[p][i],
                              chemistry_.progress().boundaryField()[p][i],h[i]);
        t.ref()[i]=tab.lookup(iT,q.z,q.g,q.c,q.eta);
    }
    return t;
}
tmp<scalarField> FGMThermo::rhoEoS(const scalarField& p,const scalarField& t,const labelList& c) const
{
    auto r=samples("rho_kg_m3",t,c);r.ref()*=p/referencePressure_;return r;
}
tmp<volScalarField> FGMThermo::W() const
{
    return dimensionedScalar("Ru",dimEnergy/dimMoles/dimTemperature,8314.46261815324)
        /chemistry_.property("R_J_kg_K");
}
}
