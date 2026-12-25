// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMProgressSource_H
#define FGMProgressSource_H
#include "FGMCombustion.H"
#include "FGMProgressPdf.H"
#include "fvMatrices.H"
#include "turbulenceModel.H"
namespace Foam
{
//- omega_C of the last thermo/table update, with the enthalpy that went into
//  evaporating the fuel left out of the heat-loss coordinate of the source.
//
//  Spray fuel enters with the enthalpy of the liquid: L [J/kg] below the fuel
//  stream of the table. On the mixture-fraction line this deficit is Z*L. It is
//  carried by the fuel-rich gas, not by the burning mixture near Zst. The table
//  uses one eta for all Z of the PDF, so counting Z*L as heat loss would cool
//  the reacting gas too and wrongly put out a table whose source depends on eta
//  (generator option "heat_loss_source"). Only the source is read at h + Z*L;
//  T, rho and composition keep the transported enthalpy.
//
//  constant/fgmProperties:  evaporationEnthalpy  <L in J/kg>;   (default 0: off)
inline void fgmEvaporationCorrectedSource
(
    const FGMCombustion& reaction,
    const volScalarField& C,
    scalarField& omega
)
{
    const fvMesh& mesh = C.mesh();
    if (!mesh.foundObject<IOdictionary>("fgmProperties")) return;
    const scalar L = mesh.lookupObject<IOdictionary>("fgmProperties")
        .getOrDefault<scalar>("evaporationEnthalpy", 0);
    if (L == 0) return;
    if (L < 0)
        FatalErrorInFunction<<"evaporationEnthalpy must be >= 0 J/kg"<<exit(FatalError);
    const scalarField& Z = reaction.Z().primitiveField();
    const scalarField& var = reaction.variance().primitiveField();
    const scalarField& ha = mesh.lookupObject<volScalarField>("ha").primitiveField();
    const FGMTable& table = reaction.table();
    forAll(omega, i)
    {
        omega[i] = table.progressSource
        (
            table.coordinates(Z[i], var[i], C[i], ha[i] + Z[i]*L)
        );
    }
}

//- Variance of the normalised progress variable c: burnt and unburnt gas in one cell.
//
//  constant/fgmProperties:  progressVariance yes;              (default no)
//                           progressVarianceDissipation <C>;   (default 2)
//
//  Without it the table treats all gas of a cell as equally burnt. With it the
//  source is the mean over a beta PDF of c (FGMProgressPdf.H), and the variance v
//  is transported:
//
//    div(phi v) - div(D grad v) = 2 Dt |grad c|^2 + E + 2 rho (c omega_c)'' - C rho eps/k v
//
//  (c omega_c)'': covariance of c and its source, from the same PDF. It creates
//  variance below the c of the peak source and removes it above.
//  E: fuel vapour lowers the c of burnt gas; that part is taken as unburnt gas (c = 0).
//  T, rho and composition are still read at the mean c.
//  The field cVariance is created on the first use and written with the others.
inline bool fgmProgressVarianceOn(const fvMesh& mesh)
{
    return mesh.foundObject<IOdictionary>("fgmProperties")
        && mesh.lookupObject<IOdictionary>("fgmProperties")
           .getOrDefault<Switch>("progressVariance", false);
}

inline volScalarField& fgmProgressVarianceField(const word& name, const volScalarField& C)
{
    const fvMesh& mesh = C.mesh();
    if (!mesh.foundObject<volScalarField>(name))
    {
        const bool transported = name == "cVariance";
        // Zero where C is prescribed (inlets), zero gradient at walls and outlets
        wordList types(C.boundaryField().types());
        forAll(types, p)
        {
            if (isA<fixedValueFvPatchScalarField>(C.boundaryField()[p])) types[p] = "fixedValue";
            else if (!C.boundaryField()[p].coupled() && !polyPatch::constraintType(mesh.boundaryMesh()[p].type()))
                types[p] = "zeroGradient";
        }
        IOobject io
        (
            name, mesh.time().timeName(), mesh, IOobject::NO_READ,
            transported ? IOobject::AUTO_WRITE : IOobject::NO_WRITE
        );
        volScalarField* field = new volScalarField
        (
            io, mesh, dimensionedScalar(transported ? dimless : dimDensity/dimTime, 0), types
        );
        IOobject saved(io);
        saved.readOpt(IOobject::READ_IF_PRESENT);
        saved.registerObject(false);
        if (transported && saved.typeHeaderOk<volScalarField>(true))
        {
            saved.readOpt(IOobject::MUST_READ);
            const volScalarField old(saved, mesh);
            field->primitiveFieldRef() = old.primitiveField();
            field->correctBoundaryConditions();
        }
        field->store();
    }
    return mesh.lookupObjectRef<volScalarField>(name);
}

//- Replace omega by its mean over the PDF of c and store the covariance term.
inline void fgmProgressPdfSource
(
    const FGMCombustion& reaction,
    const volScalarField& C,
    scalarField& omega
)
{
    const fvMesh& mesh = C.mesh();
    const dictionary& dict = mesh.lookupObject<IOdictionary>("fgmProperties");
    if (dict.getOrDefault<scalar>("mixingRateConstant", 0) != 0)
        FatalErrorInFunction<<"progressVariance and mixingRateConstant both describe the mixing of burnt and "
            <<"unburnt gas: use one of them"<<exit(FatalError);
    const FGMTable& table = reaction.table();
    static autoPtr<FGMProgressPdf> pdf;
    if (!pdf.valid() || pdf->axis() != table.axis(2)) pdf.reset(new FGMProgressPdf(table.axis(2)));
    const scalarField& axis = table.axis(2);
    const label n = axis.size(), iOmega = table.omegaCField();
    const scalar L = dict.getOrDefault<scalar>("evaporationEnthalpy", 0);
    const scalarField& Z = reaction.Z().primitiveField();
    const scalarField& var = reaction.variance().primitiveField();
    const scalarField& ha = mesh.lookupObject<volScalarField>("ha").primitiveField();
    const scalarField& Cu = reaction.property("C_u").primitiveField();
    const scalarField& Cb = reaction.property("C_b").primitiveField();
    const scalarField& v = fgmProgressVarianceField("cVariance", C).primitiveField();
    scalarField& covariance = fgmProgressVarianceField("cVarianceSource", C).primitiveFieldRef();
    List<scalar> w(n);
    FGMTable::Stencil stencil;
    forAll(omega, i)
    {
        covariance[i] = 0;
        const auto q = table.coordinates(Z[i], var[i], C[i], ha[i] + Z[i]*L);
        const scalar room = q.c*(1 - q.c), span = Cb[i] - Cu[i];
        if (room < 1e-12 || span < 1e-9) continue;
        pdf->weights(q.c, v[i]/room, w.data());
        scalar mean = 0, moment = 0;
        for (label j = 1; j < n - 1; ++j)        // no source at c = 0 and c = 1
        {
            if (w[j] < 1e-14) continue;
            table.stencil(q.z, q.g, axis[j], q.eta, stencil);
            const scalar rate = w[j]*table.interpolate(stencil, iOmega);
            mean += rate;
            moment += rate*(axis[j] - q.c);
        }
        omega[i] = mean;
        covariance[i] = 2*moment/span;
    }
}

//- Transport of the variance of c. Call after the C equation. No effect when off.
//  ZSource: evaporated fuel [kg/m3/s], nullptr without spray.
inline void fgmSolveProgressVariance
(
    const FGMCombustion& reaction,
    const volScalarField& C,
    const volScalarField& rho,
    const surfaceScalarField& phi,
    const volScalarField& D,
    const volScalarField& Dt,
    const volScalarField& invTau,
    const scalarField* ZSource
)
{
    const fvMesh& mesh = C.mesh();
    if (!fgmProgressVarianceOn(mesh)) return;
    const scalar dissipation = mesh.lookupObject<IOdictionary>("fgmProperties")
        .getOrDefault<scalar>("progressVarianceDissipation", 2);
    if (dissipation <= 0)
        FatalErrorInFunction<<"progressVarianceDissipation must be > 0"<<exit(FatalError);
    volScalarField& v = fgmProgressVarianceField("cVariance", C);
    const scalarField& covariance = fgmProgressVarianceField("cVarianceSource", C).primitiveField();
    const FGMTable& table = reaction.table();
    const label iCu = table.field("C_u"), iCb = table.field("C_b");
    const scalarField& Z = reaction.Z().primitiveField();
    const scalarField& g = reaction.g().primitiveField();
    // Normalised progress of the C just solved, on the bounds of the last lookup
    volScalarField c("cMean", (C - reaction.property("C_u"))
        /max(reaction.property("C_b") - reaction.property("C_u"), dimensionedScalar(dimless, 1e-9)));
    c.max(0); c.min(1);

    fvScalarMatrix sources(v, dimMass/dimTime);
    scalarField& diag = sources.diag();
    scalarField& rhs = sources.source();
    const scalarField& V = mesh.V();
    forAll(diag, i)
    {
        const scalar room = c[i]*(1 - c[i]);
        // Bounded in both directions: v tends to c(1-c) when the chemistry
        // creates variance and to 0 when it removes it.
        scalar k = 0, target = 0;
        if (covariance[i] > 0)
        {
            k = covariance[i]/max(room - v[i], 1e-3*room + 1e-12);
            target = room;
        }
        else if (covariance[i] < 0) k = -covariance[i]/max(v[i], 1e-3*room + 1e-12);
        diag[i] = -V[i]*k;
        rhs[i] = -V[i]*k*target;
        if (ZSource && (*ZSource)[i] > 0 && c[i] > 1e-3)
        {
            const scalar z = min(max(Z[i], scalar(0)), scalar(1)), dz = 1e-4;
            const scalar z1 = z < 0.5 ? z + dz : z - dz;
            const auto normal = [&](scalar zz)
            {
                const scalar u = table.lookup(iCu, zz, g[i], 0, 0), b = table.lookup(iCb, zz, g[i], 0, 0);
                return b - u > 1e-9 ? (C[i] - u)/(b - u) : scalar(0);
            };
            const scalar u = table.lookup(iCu, z, g[i], 0, 0), b = table.lookup(iCb, z, g[i], 0, 0);
            if (b - u > 1e-6)
            {
                const scalar rate = (*ZSource)[i]*((1 - z)*(normal(z1) - normal(z))/(z1 - z) - C[i]/(b - u));
                if (rate < 0) rhs[i] += V[i]*rate*c[i];
            }
        }
    }
    fvScalarMatrix vEqn
    (
        fvm::ddt(rho, v) + fvm::div(phi, v, "div(" + phi.name() + "," + C.name() + ")") - fvm::laplacian(D, v)
      + fvm::Sp(dissipation*rho*invTau, v)
     == 2*Dt*magSqr(fvc::grad(c)) + sources
    );
    vEqn.relax(mesh.relaxEquation(C.name()) ? mesh.equationRelaxationFactor(C.name()) : 1);
    vEqn.solve(mesh.solver(C.name()));
    scalarField& vi = v.primitiveFieldRef();
    forAll(vi, i) vi[i] = min(max(vi[i], scalar(0)), c[i]*(1 - c[i]));
    v.correctBoundaryConditions();
}

//- Upper limit of k in omega_C = k*(C_b - C) [kg/m3/s]: rho*A*epsilon/k.
//
//  The table PDF is a delta function in c: every parcel of a cell is assumed to
//  be equally burnt. With strong chemistry the unburnt gas is consumed at the
//  chemical rate, far faster than turbulence can bring it to hot products, and
//  no fuel is ever left. The limit is the eddy-dissipation rate (Magnussen and
//  Hjertager, A = 4) applied to the unburnt remainder C_b - C.
//
//  constant/fgmProperties:  mixingRateConstant  <A>;   (default 0: off)
//  Empty field when off. Cells without turbulence (k = 0) are not limited.
inline tmp<scalarField> fgmMixingLimit(const volScalarField& C)
{
    const fvMesh& mesh = C.mesh();
    tmp<scalarField> tLimit(new scalarField());
    if (!mesh.foundObject<IOdictionary>("fgmProperties")) return tLimit;
    const scalar A = mesh.lookupObject<IOdictionary>("fgmProperties")
        .getOrDefault<scalar>("mixingRateConstant", 0);
    if (A == 0) return tLimit;
    if (A < 0)
        FatalErrorInFunction<<"mixingRateConstant must be >= 0"<<exit(FatalError);
    const turbulenceModel& turbulence =
        mesh.lookupObject<turbulenceModel>(turbulenceModel::propertiesName);
    const tmp<volScalarField> tk(turbulence.k());
    const tmp<volScalarField> tepsilon(turbulence.epsilon());
    const scalarField& k = tk().primitiveField();
    const scalarField& epsilon = tepsilon().primitiveField();
    const scalarField& rho = mesh.lookupObject<volScalarField>("rho").primitiveField();
    scalarField& limit = tLimit.ref();
    limit.setSize(k.size(), GREAT);
    forAll(limit, i)
    {
        if (k[i] > 1e-12) limit[i] = rho[i]*A*epsilon[i]/k[i];
    }
    return tLimit;
}

//- Chemistry term of the C equation, written implicitly.
//
//  omega_C >= 0:  omega_C = k*(C_b - C),  k = omega_C/(C_b - C)
//  omega_C <  0:  omega_C = k*(C_u - C),  k = omega_C/(C_u - C)
//
//  Same rate as the table at the C it was looked up with, so a converged
//  solution is unchanged. The explicit form let one iteration carry C far past
//  C_b, where the table source is zero and nothing brings C back.
//  C itself is not clipped and the table is not modified.
inline tmp<fvScalarMatrix> fgmProgressSource
(
    FGMCombustion& reaction,
    const volScalarField& C
)
{
    volScalarField& used = const_cast<volScalarField&>(reaction.captureProgressSource());
    if (fgmProgressVarianceOn(C.mesh())) fgmProgressPdfSource(reaction, C, used.primitiveFieldRef());
    else fgmEvaporationCorrectedSource(reaction, C, used.primitiveFieldRef());
    scalarField& w = used.primitiveFieldRef();
    const tmp<scalarField> tLimit(fgmMixingLimit(C));
    const scalarField& limit = tLimit();
    const scalarField& Cu = reaction.property("C_u").primitiveField();
    const scalarField& Cb = reaction.property("C_b").primitiveField();
    const scalarField& V = C.mesh().V();
    const scalar small = 1e-6;

    tmp<fvScalarMatrix> tSource(new fvScalarMatrix(C, dimMass/dimTime));
    fvScalarMatrix& source = tSource.ref();
    scalarField& diag = source.diag();
    scalarField& rhs = source.source();
    forAll(w, i)
    {
        const bool forward = w[i] >= 0;
        const scalar target = forward ? Cb[i] : Cu[i];
        const scalar distance = max(forward ? target - C[i] : C[i] - target, small);
        scalar k = mag(w[i])/distance;
        if (forward && limit.size() && k > limit[i])
        {
            k = limit[i];
            w[i] = k*distance;
        }
        // fvMatrix convention of fvm::Sp(-k, C) + fvm::Su(k*target, C)
        diag[i] = -V[i]*k;
        rhs[i] = -V[i]*k*target;
    }
    return tSource;
}
}
#endif
