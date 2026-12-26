// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmEmissions_H
#define fgmEmissions_H
#include "fvMeshFunctionObject.H"
#include "writeFile.H"
#include "volFields.H"
#include "surfaceFields.H"
#include "fvMatrices.H"
#include "fgmEmissionTable.H"
namespace Foam
{
namespace functionObjects
{
//- NO and CO emission of an FGM solution. See README.md.
//
//  Passive transport equations on the frozen flow of the solver: nothing is fed
//  back. Steady solvers (ddtSchemes steadyState): solved to convergence at each
//  execution. Transient solvers: advanced by one time step per execution.
class fgmEmissions : public fvMeshFunctionObject, public writeFile
{
    fileName tablePath_;
    dictionary routes_, inlets_, solver_;
    bool NO_, CO_;
    string convection_;
    label maxIter_;
    scalar tolerance_, Sct_;
    autoPtr<fgmEmissionTable> table_;
    std::vector<fgmEmissionTable::Point> point_;
    // Owned by the mesh registry: the mesh is deleted before the function objects
    volScalarField *YNO_ = nullptr, *YHCN_ = nullptr, *YCO_ = nullptr;

    const volScalarField& field(const word& name) const;
    volScalarField* newField(const word& name) const;
    void setInlets(volScalarField&, const word& species, label tableColumn) const;
    tmp<volScalarField> tableField(const word&, const dimensionSet&, label column) const;
    //- Transport operator without chemistry
    tmp<fvScalarMatrix> transport(volScalarField&, const volScalarField& D, const volScalarField& error) const;
    //- Used / tabulated omega_C
    tmp<scalarField> progressShare() const;
    void solve(fvScalarMatrix&) const;
    void solveNO(const volScalarField& D, const volScalarField& error);
    void solveCO(const volScalarField& D, const volScalarField& error);
    void report();
public:
    TypeName("fgmEmissions");
    fgmEmissions(const word& name, const Time&, const dictionary&);
    virtual ~fgmEmissions() = default;
    virtual bool read(const dictionary&);
    virtual bool execute();
    virtual bool write();
};
}
}
#endif
