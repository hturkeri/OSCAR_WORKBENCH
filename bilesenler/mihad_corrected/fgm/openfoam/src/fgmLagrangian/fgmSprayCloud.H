// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmSprayCloud_H
#define fgmSprayCloud_H
#include "basicSprayCloud.H"
#include "FGMSprayThermo.H"
#include "fgmWallFilm.H"
namespace Foam
{
// Native spray physics with conservative projections onto FGM coordinates.
class fgmSprayCloud : public basicSprayCloud
{
    const FGMCarrier& fgmThermo_;
    fgmWallFilm* film_;                 // owned by the surfaceFilmModel
    void evolveFilm();
public:
    volScalarField massSource, ZSource, CSource, formationSource, varianceSource;
    // Positive source is power absorbed by droplets [W/m3].
    volScalarField parcelRadiationSource, parcelRadiationCorrection;
    fgmSprayCloud(const word&,const volScalarField&,const volVectorField&,
                  const dimensionedVector&,const SLGThermo&,const FGMCarrier&,bool transient=false);
    void updateFGMSources(const volScalarField& Z);
    void evolve();
    void correctRadiationCoupling();
    tmp<fvScalarMatrix> Sha(volScalarField& ha) const;
};
}
#endif
