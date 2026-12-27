// SPDX-License-Identifier: GPL-3.0-or-later
// Function object: Moss-Brookes soot (mass fraction and particle number) in
// the FGM solvers. Usage, equations and validation: README.md.
#ifndef fgmSoot_H
#define fgmSoot_H
#include "fvMeshFunctionObject.H"
#include "volFields.H"
#include "surfaceFields.H"
#include "FGMTable.H"
#include "sootRates.H"
#include "convectionScheme.H"
namespace Foam
{
namespace functionObjects
{
class fgmSoot : public fvMeshFunctionObject
{
    enum { INCEPTION, GROWTH, OXIDATION, nRates };

    soot::Constants k_;
    word pdf_;
    //- Turbulent Schmidt number of both equations
    scalar Sct_;
    //- Implicit relaxation (steady state) and equation sweeps per call
    scalar relax_;
    label sweeps_;
    bool report_;
    tokenList scheme_;
    dictionary solver_;

    //- Axes (Zmean, Zseg, c, eta) of the FGM table and the PDF-averaged rates
    //  on its nodes: rates_[node*nRates + rate]
    List<scalarField> axes_;
    scalarList rates_;

    // The mesh registry owns the fields: function objects are deleted with
    // Time, after the mesh, so their own fields would outlive the registry.

    //- Soot mass fraction, particle number per kg of gas / Nnorm
    volScalarField &Y_, &n_;
    //- Volume fraction, diameter of the mean particle [m]
    volScalarField &fv_, &d_;
    //- Averaged rates in the cells
    UPtrList<volScalarField::Internal> cellRates_;

    wordList patchTypes() const;
    void makeRates();
    const volScalarField& segregation() const;
    void updateCellRates();
    void solve();
    void updateDerived();
    void report() const;

    fgmSoot(const fgmSoot&) = delete;
    void operator=(const fgmSoot&) = delete;

public:
    TypeName("fgmSoot");
    fgmSoot(const word& name, const Time& runTime, const dictionary& dict);
    virtual ~fgmSoot() = default;
    virtual bool read(const dictionary& dict);
    virtual bool execute();
    virtual bool write();
};
}
}
#endif
