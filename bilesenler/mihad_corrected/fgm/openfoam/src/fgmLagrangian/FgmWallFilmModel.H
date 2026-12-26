// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FgmWallFilmModel_H
#define FgmWallFilmModel_H
#include "SurfaceFilmModel.H"
#include "fgmWallFilm.H"
namespace Foam
{
// Droplet impact on a film wall: rebound, spread or splash after the impact
// energy E^2 = We/(min(h/d,1) + Re^-0.5) with the splash limit E = 57.7.
// filmDamping off leaves the film thickness h out (Mundo's K = 57.7); splashed share, size and velocity after O'Rourke and Amsden.
// Patches without a film keep their patchInteractionModel.
template<class CloudType>
class FgmWallFilmModel : public SurfaceFilmModel<CloudType>
{
    typedef typename CloudType::parcelType parcelType;
    autoPtr<fgmWallFilm> film_;
    const liquidProperties& liquid_;
    const bool splash_, filmDamping_;
    const label nSplash_;
    const scalar maxSplash_;
    scalar gaussian();
public:
    TypeName("fgmWallFilm");
    FgmWallFilmModel(const dictionary&, CloudType&);
    FgmWallFilmModel(const FgmWallFilmModel<CloudType>&);
    virtual autoPtr<SurfaceFilmModel<CloudType>> clone() const
        {return autoPtr<SurfaceFilmModel<CloudType>>(new FgmWallFilmModel<CloudType>(*this));}
    // The base class would look for an OpenFOAM film region
    virtual bool active() const {return false;}
    virtual bool transferParcel(parcelType&, const polyPatch&, bool& keepParticle);
    virtual void info(Ostream&) {}
    fgmWallFilm& film() {return film_();}
};
}
#endif
