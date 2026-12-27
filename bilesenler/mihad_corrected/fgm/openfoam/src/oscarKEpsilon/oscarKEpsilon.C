/*---------------------------------------------------------------------------*\
  =========                 |
  \\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox
   \\    /   O peration     |
    \\  /    A nd           | www.openfoam.com
     \\/     M anipulation  |
-------------------------------------------------------------------------------
    Copyright (C) 2011-2017 OpenFOAM Foundation
    Copyright (C) 2019-2020 OpenCFD Ltd.
-------------------------------------------------------------------------------
License
    This file is part of OpenFOAM.

    OpenFOAM is free software: you can redistribute it and/or modify it
    under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    OpenFOAM is distributed in the hope that it will be useful, but WITHOUT
    ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
    FITNESS FOR A PARTICULAR PURPOSE.  See the GNU General Public License
    for more details.

    You should have received a copy of the GNU General Public License
    along with OpenFOAM.  If not, see <http://www.gnu.org/licenses/>.

\*---------------------------------------------------------------------------*/

// OpenCFD v2106 kEpsilon::correct with an explicit processor refresh.
// The original kEpsilonCoeffs dictionary and physical wall laws are retained.
#include "turbulentFluidThermoModels.H"
#include "kEpsilon.H"
#include "processorFvPatch.H"
#include "fvOptions.H"
#include "bound.H"

namespace Foam
{
namespace RASModels
{
template<class BasicTurbulenceModel>
class oscarKEpsilon : public kEpsilon<BasicTurbulenceModel>
{
    bool reportSync_;
public:
    typedef typename BasicTurbulenceModel::alphaField alphaField;
    typedef typename BasicTurbulenceModel::rhoField rhoField;
    typedef typename BasicTurbulenceModel::transportModel transportModel;
    TypeName("oscarKEpsilon");

    oscarKEpsilon
    (
        const alphaField& a, const rhoField& rho, const volVectorField& U,
        const surfaceScalarField& arphi, const surfaceScalarField& phi,
        const transportModel& transport,
        const word& pn = turbulenceModel::propertiesName
    )
    :
        kEpsilon<BasicTurbulenceModel>
        (
            a, rho, U, arphi, phi, transport, pn, "kEpsilon"
        ),
        reportSync_(this->coeffDict_.template getOrDefault<bool>("reportEpsilonSync",false))
    {}

    virtual void correct() override;
};

template<class BasicTurbulenceModel>
void oscarKEpsilon<BasicTurbulenceModel>::correct()
{
    if (!this->turbulence_)
    {
        return;
    }

    // Local references
    const alphaField& alpha = this->alpha_;
    const rhoField& rho = this->rho_;
    const surfaceScalarField& alphaRhoPhi = this->alphaRhoPhi_;
    const volVectorField& U = this->U_;
    const volScalarField& nut = this->nut_;

    fv::options& fvOptions(fv::options::New(this->mesh_));

    eddyViscosity<RASModel<BasicTurbulenceModel>>::correct();

    const volScalarField::Internal divU
    (
        fvc::div(fvc::absolute(this->phi(), U))().v()
    );

    tmp<volTensorField> tgradU = fvc::grad(U);
    const volScalarField::Internal GbyNu
    (
        this->type() + ":GbyNu",
        tgradU().v() && dev(twoSymm(tgradU().v()))
    );
    const volScalarField::Internal G(this->GName(), nut()*GbyNu);
    tgradU.clear();

    // Update epsilon and G at the wall
    this->epsilon_.boundaryFieldRef().updateCoeffs();
    // epsilonWallFunction modifies internal wall-cell values. The corrected
    // Laplacian uses processor neighbour values before it assembles its matrix.
    // Post every processor exchange before waiting, including on wall-free ranks.
    if (Pstream::parRun())
    {
        auto& b = this->epsilon_.boundaryFieldRef();
        const auto mode = Pstream::commsTypes::nonBlocking;
        List<scalarField> before(reportSync_ ? b.size() : 0);
        const label start = Pstream::nRequests();
        forAll(b, patchi)
        {
            if (isA<processorFvPatch>(b[patchi].patch()))
            {
                if (reportSync_) before[patchi] = b[patchi];
                b[patchi].initEvaluate(mode);
            }
        }
        Pstream::waitRequests(start);
        scalar maxDelta = 0;
        forAll(b, patchi)
        {
            if (isA<processorFvPatch>(b[patchi].patch()))
            {
                b[patchi].evaluate(mode);
                if (reportSync_)
                {
                    forAll(b[patchi], facei)
                    {
                        maxDelta = max
                        (
                            maxDelta,
                            mag(b[patchi][facei] - before[patchi][facei])
                        );
                    }
                }
            }
        }
        if (reportSync_)
        {
            reduce(maxDelta,maxOp<scalar>());
            Info<< "D23 max epsilon neighbour refresh [m2/s3] = " << maxDelta << nl;
        }
    }


    // Dissipation equation
    tmp<fvScalarMatrix> epsEqn
    (
        fvm::ddt(alpha, rho, this->epsilon_)
      + fvm::div(alphaRhoPhi, this->epsilon_)
      - fvm::laplacian(alpha*rho*this->DepsilonEff(), this->epsilon_)
     ==
        this->C1_*alpha()*rho()*GbyNu*this->Cmu_*this->k_()
      - fvm::SuSp(((2.0/3.0)*this->C1_ - this->C3_)*alpha()*rho()*divU, this->epsilon_)
      - fvm::Sp(this->C2_*alpha()*rho()*this->epsilon_()/this->k_(), this->epsilon_)
      + this->epsilonSource()
      + fvOptions(alpha, rho, this->epsilon_)
    );

    epsEqn.ref().relax();
    fvOptions.constrain(epsEqn.ref());
    epsEqn.ref().boundaryManipulate(this->epsilon_.boundaryFieldRef());
    solve(epsEqn);
    fvOptions.correct(this->epsilon_);
    bound(this->epsilon_, this->epsilonMin_);

    // Turbulent kinetic energy equation
    tmp<fvScalarMatrix> kEqn
    (
        fvm::ddt(alpha, rho, this->k_)
      + fvm::div(alphaRhoPhi, this->k_)
      - fvm::laplacian(alpha*rho*this->DkEff(), this->k_)
     ==
        alpha()*rho()*G
      - fvm::SuSp((2.0/3.0)*alpha()*rho()*divU, this->k_)
      - fvm::Sp(alpha()*rho()*this->epsilon_()/this->k_(), this->k_)
      + this->kSource()
      + fvOptions(alpha, rho, this->k_)
    );

    kEqn.ref().relax();
    fvOptions.constrain(kEqn.ref());
    solve(kEqn);
    fvOptions.correct(this->k_);
    bound(this->k_, this->kMin_);

    this->correctNut();
}
} // namespace RASModels
} // namespace Foam

makeRASModel(oscarKEpsilon);
