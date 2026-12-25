// SPDX-License-Identifier: GPL-3.0-or-later
#include "FGMThermo.H"
#include <cmath>
#include <limits>
#include "mixedFvPatchFields.H"
namespace Foam
{
defineTypeNameAndDebug(FGMThermo,0);
defineTypeNameAndDebug(FGMRhoThermo,0);
template<> void FGMTableThermo<psiThermo>::updateStoredDensity() {}
template<> void FGMTableThermo<rhoThermo>::updateStoredDensity()
{
    // Single-pressure table: psi = rhoTable/pRef. The solver owns its own
    // relaxed rho field; this is the thermodynamic density only.
    this->rho_ == psi_*p_;
}
template<class Base>
FGMTableThermo<Base>::FGMTableThermo(const fvMesh& mesh,FGMCombustion& chemistry,volScalarField& ha)
: Base(mesh,word::null),chemistry_(chemistry),ha_(ha),
  referencePressure_(this->template get<scalar>("referencePressure")),
  pressureTolerance_(this->template getOrDefault<scalar>("relativePressureTolerance",.05))
{
    if (!std::isfinite(referencePressure_) || referencePressure_ <= 0
        || !std::isfinite(pressureTolerance_) || pressureTolerance_ < 0)
        FatalErrorInFunction<<"Invalid table pressure settings"<<exit(FatalError);
    if(mag(referencePressure_-chemistry_.table().referencePressure())>referencePressure_*1e-8)
        FatalErrorInFunction<<"Table and thermo reference pressures differ; run prepare_table.py"<<exit(FatalError);
    chemistry_.table().field("R_J_kg_K");
    chemistry_.table().field("cv_J_kg_K");
    chemistry_.table().field("hc_J_kg");
    correct();
    psi_.oldTime();
}
template<class Base>
void FGMTableThermo<Base>::correct()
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
    updateStoredDensity();
}
template<class Base>
void FGMTableThermo<Base>::checkPressure() const
{
    // The table tolerance concerns static absolute pressure, not oscillations.
    // Always reject nonphysical pressure. The optional stop uses inclusive
    // bounds in Pa, so exact endpoints do not suffer cancellation in p/pRef-1.
    const bool enforce = this->template getOrDefault<Switch>("enforcePressureTolerance", false);
    const scalar span = referencePressure_*pressureTolerance_;
    const scalar low = referencePressure_ - span;
    const scalar high = referencePressure_ + span;
    scalar outside = 0;
    scalar finiteMin = std::numeric_limits<scalar>::max();
    scalar finiteMax = -std::numeric_limits<scalar>::max();
    label badCells = 0, badFaces = 0, finiteCount = 0;
    bool reported = false;
    const auto inspect = [&](const scalarField& values, const label patchi)
    {
        forAll(values, i)
        {
            const scalar p = values[i];
            if (std::isfinite(p))
            {
                finiteMin = min(finiteMin, p);
                finiteMax = max(finiteMax, p);
                ++finiteCount;
            }
            if (!std::isfinite(p) || p <= 0)
            {
                outside = std::numeric_limits<scalar>::infinity();
                if (patchi < 0) ++badCells;
                else ++badFaces;
                if (!reported)
                {
                    Pout<< "FGM_PRESSURE_INVALID rank=" << Pstream::myProcNo()
                        << " time=" << p_.time().timeName()
                        << " region=" << p_.mesh().name();
                    if (patchi < 0)
                        Pout<< " cell=" << i << " centre=" << p_.mesh().C()[i];
                    else
                        Pout<< " patch=" << p_.boundaryField()[patchi].patch().name()
                            << " patchType=" << p_.boundaryField()[patchi].type()
                            << " face=" << i;
                    Pout<< " p_Pa=" << p << endl;
                    reported = true;
                }
                continue;
            }
            if (enforce && (p < low || p > high))
                outside = max(outside, mag(p - referencePressure_));
        }
    };
    inspect(p_.primitiveField(), -1);
    forAll(p_.boundaryField(), patchi) inspect(p_.boundaryField()[patchi], patchi);
    // All ranks take the same decision, even if the outlet is on one rank.
    reduce(outside, maxOp<scalar>());
    if (!std::isfinite(outside))
    {
        // Extra diagnostic collectives are only needed on the shared failure path.
        reduce(badCells, sumOp<label>());
        reduce(badFaces, sumOp<label>());
        reduce(finiteCount, sumOp<label>());
        reduce(finiteMin, minOp<scalar>());
        reduce(finiteMax, maxOp<scalar>());
        if (finiteCount)
            Info<< "FGM_PRESSURE_RANGE finite min/max [Pa] = "
                << finiteMin << ", " << finiteMax << nl;
        FatalErrorInFunction << "Invalid absolute pressure: expected finite p > 0 Pa. "
            << "badCells=" << badCells << ", badBoundaryFaces=" << badFaces
            << ". See FGM_PRESSURE_INVALID for the first local location. "
            << "Check pressure updates and absolute-pressure boundary data."
            << exit(FatalError);
    }
    if (outside > 0)
        FatalErrorInFunction << "Pressure outside single-pressure table tolerance: "
            << outside/referencePressure_ << " (enforcePressureTolerance yes)"
            << exit(FatalError);
}
template<class Base>
scalar FGMTableThermo<Base>::sample(const string& name,scalar t,label i,label patch) const
{
    auto at=[&](const volScalarField& f){return patch<0?f[i]:f.boundaryField()[patch][i];};
    const auto& tab=chemistry_.table();
    scalar z=at(chemistry_.Z()),v=at(chemistry_.variance()),C=at(chemistry_.progress());
    scalar h=tab.enthalpyAtTemperature(z,v,C,t);
    if(name=="h_J_kg")return h;
    auto q=tab.coordinates(z,v,C,h);
    return tab.lookup(tab.field(name),q.z,q.g,q.c,q.eta);
}
template<class Base>
tmp<scalarField> FGMTableThermo<Base>::samples(const string& n,const scalarField& t,const labelList& cells) const
{
    tmp<scalarField> r(new scalarField(t.size()));
    forAll(t,i)r.ref()[i]=sample(n,t[i],cells[i]);
    return r;
}
template<class Base>
tmp<scalarField> FGMTableThermo<Base>::samples(const string& n,const scalarField& t,label patch) const
{
    tmp<scalarField> r(new scalarField(t.size()));
    forAll(t,i)r.ref()[i]=sample(n,t[i],i,patch);
    return r;
}
template<class Base>
tmp<scalarField> FGMTableThermo<Base>::he(const scalarField&,const scalarField& t,const labelList& c) const
{return samples("h_J_kg",t,c);}
template<class Base>
tmp<scalarField> FGMTableThermo<Base>::he(const scalarField&,const scalarField& t,label p) const
{return samples("h_J_kg",t,p);}
template<class Base>
tmp<volScalarField> FGMTableThermo<Base>::he(const volScalarField&,const volScalarField& t) const
{
    tmp<volScalarField> r(new volScalarField(IOobject("FGM_hOfT",t.time().timeName(),t.mesh(),
        IOobject::NO_READ,IOobject::NO_WRITE,false),ha_));
    forAll(t,i)r.ref().primitiveFieldRef()[i]=sample("h_J_kg",t[i],i);
    forAll(t.boundaryField(),p)forAll(t.boundaryField()[p],i)
        r.ref().boundaryFieldRef()[p][i]=sample("h_J_kg",t.boundaryField()[p][i],i,p);
    return r;
}
template<class Base>
tmp<scalarField> FGMTableThermo<Base>::THE(const scalarField& h,const scalarField&,const scalarField&,const labelList& cells) const
{
    tmp<scalarField> t(new scalarField(h.size()));
    const auto& tab=chemistry_.table();
    forAll(h,i)
    {
        label k=cells[i];auto q=tab.coordinates(chemistry_.Z()[k],chemistry_.variance()[k],chemistry_.progress()[k],h[i]);
        t.ref()[i]=tab.lookup(tab.field("T_K"),q.z,q.g,q.c,q.eta);
    }
    return t;
}
template<class Base>
tmp<scalarField> FGMTableThermo<Base>::THE(const scalarField& h,const scalarField&,const scalarField&,label p) const
{
    tmp<scalarField> t(new scalarField(h.size()));
    const auto& tab=chemistry_.table();
    forAll(h,i)
    {
        auto q=tab.coordinates(chemistry_.Z().boundaryField()[p][i],chemistry_.variance().boundaryField()[p][i],
                              chemistry_.progress().boundaryField()[p][i],h[i]);
        t.ref()[i]=tab.lookup(tab.field("T_K"),q.z,q.g,q.c,q.eta);
    }
    return t;
}
template<class Base>
tmp<scalarField> FGMTableThermo<Base>::rhoEoS(const scalarField& p,const scalarField& t,const labelList& c) const
{
    auto r=samples("rho_kg_m3",t,c);r.ref()*=p/referencePressure_;return r;
}
template<class Base>
tmp<volScalarField> FGMTableThermo<Base>::W() const
{
    return dimensionedScalar("Ru",dimEnergy/dimMoles/dimTemperature,8314.46261815324)
        /chemistry_.property("R_J_kg_K");
}
template class FGMTableThermo<psiThermo>;
template class FGMTableThermo<rhoThermo>;
}
