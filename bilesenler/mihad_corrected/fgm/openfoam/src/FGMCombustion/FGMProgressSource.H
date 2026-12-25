// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMProgressSource_H
#define FGMProgressSource_H
#include "FGMCombustion.H"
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
    fgmEvaporationCorrectedSource(reaction, C, used.primitiveFieldRef());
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
