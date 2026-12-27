// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMIgnition_H
#define FGMIgnition_H
#include "FGMCombustion.H"
#include "cellZoneMesh.H"

namespace Foam
{
// Fixed-mesh, prescribed-state ignition. No persistent latch: restarts use time.
class FGMIgnition
{
    const fvMesh& mesh_;
    const FGMTable& table_;
    IOdictionary dict_;
    bool enabled_, active_;
    scalar start_, end_, z_, variance_, C_, h_;
    scalar cNormTarget_;
    // Optional rise of the imposed state from unburnt to the target. A transient
    // solver needs it: the gas of the kernel expands about six times, and one
    // time step is too short for that. Zero (default) imposes the state at once.
    scalar ramp_, fraction_;
    labelList cells_;
    // Cells whose Zmean or progress was raised in the current iteration; only
    // these receive the ignition enthalpy.
    boolList raised_;
    bool adiabatic_;
    volScalarField mask_;

    static bool finite(scalar x) { return std::isfinite(x); }
public:
    FGMIgnition(const fvMesh& mesh, const FGMTable& table)
    : mesh_(mesh), table_(table),
      dict_(IOobject("fgmIgnitionProperties", mesh.time().constant(), mesh,
          IOobject::READ_IF_PRESENT, IOobject::NO_WRITE)),
      enabled_(dict_.getOrDefault<bool>("enabled", false)), active_(false),
      start_(0), end_(0), z_(0), variance_(0), C_(0), h_(0),
      cNormTarget_(0), ramp_(0), fraction_(1), raised_(mesh.nCells(),false), adiabatic_(true),
      mask_(IOobject("ignitionMask", mesh.time().timeName(), mesh,
          IOobject::NO_READ, enabled_ ? IOobject::AUTO_WRITE : IOobject::NO_WRITE),
          mesh, dimensionedScalar("zero", dimless, 0))
    {
        if (!enabled_) return;
        start_=dict_.get<scalar>("startTime");
        const scalar duration=dict_.get<scalar>("duration");
        end_=start_+duration;
        z_=dict_.get<scalar>("mixtureFraction");
        variance_=dict_.get<scalar>("variance");
        const scalar c=dict_.get<scalar>("normalizedProgress");
        cNormTarget_=c;
        ramp_=dict_.getOrDefault<scalar>("rampTime",0);
        if (!finite(ramp_) || ramp_<0 || ramp_>duration)
            FatalErrorInFunction<<"Ignition rampTime must be between 0 and duration"
                <<exit(FatalError);
        if (!finite(start_) || !finite(duration) || !finite(end_) || duration<=0
         || !finite(z_) || z_<0 || z_>1 || !finite(variance_)
         || variance_<0 || variance_>z_*(1-z_) || !finite(c) || c<0 || c>1)
            FatalErrorInFunction<<"Invalid ignition time/state: duration>0, Z/c in [0,1], "
                <<"0<=variance<=Z*(1-Z), all inputs finite"<<exit(FatalError);
        const scalar g=z_*(1-z_)>1e-14 ? variance_/(z_*(1-z_)) : 0;
        if (!table.contains(z_,g,c,0))
            FatalErrorInFunction<<"Ignition coordinates outside available table axes"<<exit(FatalError);
        const scalar cu=table.lookup(table.field("C_u"),z_,g,0,0);
        const scalar cb=table.lookup(table.field("C_b"),z_,g,0,0);
        if (cb-cu<=1e-12)
            FatalErrorInFunction<<"Ignition target has degenerate Cu/Cb; choose a combustible mixture"
                <<exit(FatalError);
        C_=cu+c*(cb-cu);
        const dictionary& energy=dict_.subDict("energy");
        const word mode=energy.get<word>("mode");
        if (mode=="adiabatic") h_=table.lookup(table.field("h_J_kg"),z_,g,c,0);
        else if (mode=="temperature")
        {
            const scalar T=energy.get<scalar>("value");
            if (!finite(T) || T<=0)
                FatalErrorInFunction<<"Ignition temperature must be finite and positive"<<exit(FatalError);
            h_=table.enthalpyAtTemperature(z_,variance_,C_,T);
            adiabatic_=false;
        }
        else FatalErrorInFunction<<"Unknown ignition energy mode "<<mode
            <<"; use adiabatic or temperature"<<exit(FatalError);
        const auto q=table.coordinates(z_,variance_,C_,h_);
        if (q.clipped || mag(q.c-c)>1e-8)
            FatalErrorInFunction<<"Ignition target is inconsistent with the FGM table"<<exit(FatalError);

        const dictionary& region=dict_.subDict("region");
        const word type=region.get<word>("type");
        DynamicList<label> selected;
        if (type=="cellZone")
        {
            const word name=region.get<word>("name");
            const label id=mesh.cellZones().findZoneID(name);
            if (id<0) FatalErrorInFunction<<"Unknown ignition cellZone "<<name<<exit(FatalError);
            for (const label cell : mesh.cellZones()[id]) selected.append(cell);
        }
        else
        {
            vector a(Zero), b(Zero);
            scalar radius=0;
            if (type=="box") { a=region.get<vector>("min"); b=region.get<vector>("max"); }
            else if (type=="sphere") { a=region.get<vector>("centre"); radius=region.get<scalar>("radius"); }
            else if (type=="cylinder")
            { a=region.get<vector>("point1"); b=region.get<vector>("point2"); radius=region.get<scalar>("radius"); }
            else FatalErrorInFunction<<"Unknown ignition region "<<type
                <<"; use box, sphere, cylinder or cellZone"<<exit(FatalError);
            for (direction d=0; d<3; ++d)
                if (!finite(a[d]) || !finite(b[d]) || (type=="box" && a[d]>=b[d]))
                    FatalErrorInFunction<<"Invalid ignition region coordinates"<<exit(FatalError);
            if (type!="box" && (!finite(radius) || radius<=0))
                FatalErrorInFunction<<"Ignition radius must be finite and positive"<<exit(FatalError);
            const vector axis=b-a;
            if (type=="cylinder" && magSqr(axis)<=VSMALL)
                FatalErrorInFunction<<"Ignition cylinder endpoints must differ"<<exit(FatalError);
            forAll(mesh.C(), cell)
            {
                const vector x=mesh.C()[cell];
                bool inside=false;
                if (type=="box")
                    inside=x.x()>=a.x() && x.x()<=b.x() && x.y()>=a.y()
                        && x.y()<=b.y() && x.z()>=a.z() && x.z()<=b.z();
                else if (type=="sphere") inside=magSqr(x-a)<=sqr(radius);
                else
                {
                    const scalar t=((x-a)&axis)/magSqr(axis);
                    inside=t>=0 && t<=1 && magSqr(x-a-t*axis)<=sqr(radius);
                }
                if (inside) selected.append(cell);
            }
        }
        cells_=selected;
        const label count=returnReduce(cells_.size(),sumOp<label>());
        scalar volume=0;
        for (const label cell : cells_) volume+=mesh.V()[cell];
        reduce(volume,sumOp<scalar>());
        if (!count) FatalErrorInFunction<<"Ignition region selects no cell centres"<<exit(FatalError);
        Info<<"FGM ignition configured: cells="<<count<<" volume="<<volume
            <<" window=["<<start_<<","<<end_<<") Zmin="<<z_<<" variance="<<variance_
            <<" reference C="<<C_<<" cNorm="<<c<<" ha="<<h_
            <<" T="<<table.lookup(table.field("T_K"),q.z,q.g,q.c,q.eta)<<nl;
        if (ramp_>0) Info<<"FGM ignition state rises linearly over "<<ramp_<<" s"<<nl;
        Info<<"FGM ignition imposes composition and energy externally; not a chemical source."<<nl;
    }
    bool enabled() const { return enabled_; }
    bool active() const { return active_; }
    void update()
    {
        const scalar t=mesh_.time().value();
        const bool next=enabled_ && t>=start_ && t<end_;
        if (next!=active_) Info<<"FGM ignition "<<(next?"ON":"OFF")<<" at time "<<t<<nl;
        active_=next;
        fraction_=ramp_>0
            ? max(scalar(0),min(scalar(1),(t-start_+mesh_.time().deltaTValue())/ramp_)) : 1;
        raised_=false;
        mask_.primitiveFieldRef()=0;
        if (active_) for (const label cell : cells_) mask_.primitiveFieldRef()[cell]=1;
    }
    void constrain(fvScalarMatrix& eqn) const
    {
        if (!active_) return;
        // Composition floors are applied after solving so transport can raise
        // Z, Zvar or C. Only ha is fixed, and only in cells raised this iteration.
        if (eqn.psi().name()!="ha") return;
        DynamicList<label> cells(cells_.size());
        DynamicList<scalar> values(cells_.size());
        for (const label cell : cells_)
            if (raised_[cell])
            {
                cells.append(cell);
                values.append(targetH(cell));
            }
        eqn.setValues(cells,values);
    }
    // Adiabatic (eta=0) table enthalpy at the current local Z, variance and C.
    scalar targetH(const label cell) const
    {
        if (!adiabatic_ && fraction_>=1) return h_;
        const auto& Z=mesh_.lookupObject<volScalarField>("Zmean");
        const auto& V=mesh_.lookupObject<volScalarField>("Zvar");
        const auto& C=mesh_.lookupObject<volScalarField>("C");
        // z, g and c do not depend on the enthalpy argument.
        const auto q=table_.coordinates(Z[cell],V[cell],C[cell],h_);
        const scalar hAdiabatic=table_.lookup(table_.field("h_J_kg"),q.z,q.g,q.c,0);
        return adiabatic_ ? hAdiabatic : (1-fraction_)*hAdiabatic+fraction_*h_;
    }
    scalar targetC(const label cell) const
    {
        const auto& Z=mesh_.lookupObject<volScalarField>("Zmean");
        const auto& V=mesh_.lookupObject<volScalarField>("Zvar");
        const auto& C=mesh_.lookupObject<volScalarField>("C");
        if (!finite(Z[cell]) || !finite(V[cell]) || !finite(C[cell]))
            FatalErrorInFunction<<"Nonfinite ignition state in cell "<<cell
                <<exit(FatalError);
        // Match FGMTable::coordinates without altering the transported fields.
        const scalar z=min(max(Z[cell],scalar(0)),scalar(1));
        const scalar vmax=z*(1-z);
        const scalar variance=min(max(V[cell],scalar(0)),vmax);
        const scalar g=vmax>1e-14 ? variance/vmax : 0;
        if (!table_.contains(z,g,cNormTarget_,0))
            FatalErrorInFunction<<"Ignition state outside table in cell "<<cell
                <<": Z="<<z<<", g="<<g<<exit(FatalError);
        const scalar cu=table_.lookup(table_.field("C_u"),z,g,0,0);
        const scalar cb=table_.lookup(table_.field("C_b"),z,g,0,0);
        if (!finite(cu) || !finite(cb) || cb<cu)
            FatalErrorInFunction<<"Invalid ignition progress bounds in cell "
                <<cell<<", Z="<<z<<", g="<<g<<exit(FatalError);
        // A cNorm floor is a physical C floor at the current local Z and variance.
        // Preserve higher progress, including when Cu == Cb at pure streams.
        return max(C[cell],cu+fraction_*cNormTarget_*(cb-cu));
    }
    void correct(volScalarField& field)
    {
        if (!active_) return;
        const word& name=field.name();
        auto& values=field.primitiveFieldRef();
        const scalar zFloor=fraction_*z_, varianceFloor=fraction_*variance_;
        for (const label cell : cells_)
        {
            if (name=="Zmean")
            {
                if (values[cell]<zFloor) { values[cell]=zFloor; raised_[cell]=true; }
            }
            else if (name=="Zvar") values[cell]=max(values[cell],varianceFloor);
            else if (name=="C")
            {
                const scalar floor=targetC(cell);
                if (values[cell]<floor) { values[cell]=floor; raised_[cell]=true; }
            }
            else if (name=="ha")
            {
                if (raised_[cell]) values[cell]=targetH(cell);
            }
            else FatalErrorInFunction<<"Unknown ignition field "<<name<<exit(FatalError);
        }
    }
    void apply(volScalarField& z, volScalarField& v, volScalarField& C, volScalarField& h)
    {
        // Local progress targets require the corrected composition first.
        correct(z); correct(v); correct(C); correct(h);
    }
    void report(const FGMCombustion& reaction) const
    {
        if (!active_) return;
        scalar cError=0,hError=0;
        for (const label cell : cells_)
        {
            cError=max(cError,mag(reaction.cResidual()[cell]));
            hError=max(hError,mag(reaction.hResidual()[cell]));
        }
        reduce(cError,maxOp<scalar>()); reduce(hError,maxOp<scalar>());
        Info<<"FGM ignition active: max |C residual|="<<cError
            <<" max |h residual|="<<hError<<nl;
    }
};
}
#endif
