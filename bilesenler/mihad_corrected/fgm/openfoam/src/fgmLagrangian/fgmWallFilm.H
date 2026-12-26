// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmWallFilm_H
#define fgmWallFilm_H
#include "volFields.H"
#include "SLGThermo.H"
#include "Switch.H"
namespace Foam
{
// Thin liquid film on wall patches, fed by spray parcels.
//
// The film lives on the faces of the wall patches (no film mesh). One layer
// per face with mean velocity and mean temperature:
//   mass      dm/dt = impact - evaporation - div(m U)
//   momentum  shear of the gas, wall friction 3 mu U/delta, gravity, impact
//   energy    impact, wall conduction, gas convection, latent heat
// The gas shear uses a rough wall law. The equivalent roughness of the wavy
// surface is ks = 2 psi delta, psi = 0.735 + 0.009255 tau (tau in Pa).
// Heat and vapour transfer use the smooth wall law.
// Edges shared by two film faces exchange mass, also across processor and
// cyclic patches; at an opening the film leaves; at any other wall it stops.
class fgmWallFilm
{
public:
    // Transfer from film to gas during one gas time step, per cell
    struct gasSources
    {
        scalarField mass;       // evaporated liquid [kg]
        scalarField heat;       // sensible energy [J]
        scalarField heatCoeff;  // [J/K]
        vectorField momentum;   // [kg m/s]
        scalarField momentumCoeff; // [kg]
        gasSources(const label n)
        : mass(n,Zero), heat(n,Zero), heatCoeff(n,Zero), momentum(n,Zero), momentumCoeff(n,Zero) {}
    };

private:
    enum wallHeat { ADIABATIC, PATCH, FIXED };

    const fvMesh& mesh_;
    const SLGThermo& slg_;
    const vector g_;
    const liquidProperties& liquid_;
    const label gid_;                   // vapour in the carrier

    // Input
    const scalar minThickness_;         // thinner deposits wet part of a face
    const bool wavySurface_;
    const bool evaporation_;
    const scalar timeScale_;            // film time / gas time (steady carrier)
    const scalar leidenfrost_;          // critical wall temperature / saturation temperature

    // Film faces: patches concatenated
    labelList patches_;
    labelList start_;                   // patch -> first film face, -1 if none
    List<wallHeat> heat_;               // per film patch
    scalarList Twall_;

    // Film edges
    labelList meshEdges_;
    labelListList faceEdges_;           // film face -> index in meshEdges_
    List<vectorField> edgeOut_;         // outward edge normal * length
    labelList edgeState_;               // 2 inner, 1 closed, 0 open

    // State (boundary values of the film patches)
    volScalarField mass_;               // [kg/m2]
    volScalarField thickness_;          // [m]
    volVectorField U_;
    volScalarField T_;
    volScalarField evaporationRate_;    // [kg/m2/s]

    // Impact since the last evolve, per film face
    scalarField impactMass_;            // [kg]
    vectorField impactMomentum_;
    scalarField impactHeat_;            // mass*T

    // Sums since the start of the calculation, film time [kg]
    dictionary& totals_;
    scalar splashed_, impinged_;

    void findEdges();
    scalar saturationTemperature(const scalar p) const;
    template<class Type> Field<Type> gather(const GeometricField<Type,fvPatchField,volMesh>&) const;
    template<class Type> void scatter(const Field<Type>&, GeometricField<Type,fvPatchField,volMesh>&) const;

public:
    fgmWallFilm(const dictionary& coeffs, const fvMesh&, const SLGThermo&, const vector& g, dictionary& totals);

    bool isFilm(const label patchi) const {return start_[patchi] >= 0;}
    scalar thickness(const label patchi, const label facei) const
        {return thickness_.boundaryField()[patchi][facei];}
    // Droplets bounce on a wall above this temperature
    bool hot(const label patchi, const label facei, const scalar p) const;

    void impinge(const label patchi, const label facei, const scalar mass,
                 const vector& momentum, const scalar T);
    void addSplash(const scalar incident, const scalar splashed)
        {impinged_ += incident; splashed_ += splashed;}

    // Advance over one gas time step; adds the transfer to the gas
    void evolve(const scalar dt, const volScalarField& rho, const volVectorField& U, gasSources&);

    label vapour() const {return gid_;}
};
}
#endif
