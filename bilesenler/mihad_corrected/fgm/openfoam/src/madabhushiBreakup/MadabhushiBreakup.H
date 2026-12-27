// SPDX-License-Identifier: GPL-3.0-or-later
//
// Madabhushi breakup model for a liquid jet in crossflow, as a cloud function.
//
// OpenFOAM's BreakupModel can add one child parcel per call and cannot give it a
// velocity of its own. A cloud function sees the whole parcel after every
// tracking step, so the model lives here and the solver libraries stay as they
// are. Select breakupModel none and the particle force madabhushiDrag with it.
//
// Injected parcels are the liquid column: the droplet diameter at injection must
// be the hole diameter.
//
//     1 column   Wave shedding; ends at C0*D0/ug*sqrt(rhoL/rhoG)
//     2 droplet  We > We_crit: deforms to a disc, then turns into nChild parcels
//                of equal mass with root-normal diameters and a rim velocity in
//                the plane normal to the parent velocity
//     First breakup after the column: child diameters times ligamentFactor.
//
// The state is kept in SprayParcel fields that no other model uses when
// breakupModel and atomizationModel are none; they are written, read and sent
// between processors with the parcel:
//
//     user     0 column, 100+n first breakup, 200+n later breakups,
//              n = child parcels already released
//     tc       column: fraction of the column time; droplet: time / tStar
//     y        droplet shape, 0 sphere to 1 disc
//     yDot     Weber number at the start of the breakup
//     tMom     tStar at the start of the breakup
//     KHindex  angle of the first child parcel
//     ms       mass shed by waves and not yet released as a parcel
#ifndef MadabhushiBreakup_H
#define MadabhushiBreakup_H

#include "CloudFunctionObject.H"

namespace Foam
{

template<class CloudType>
class MadabhushiBreakup
:
    public CloudFunctionObject<CloudType>
{
    typedef typename CloudType::parcelType parcelType;

    //- Column breakup time constant
    const scalar C0_;

    //- Wave model constants of the shedding from the column
    const scalar B0_, B1_, A1_;

    //- Mass shed before a parcel is released / injected parcel mass
    const scalar shedFraction_;

    //- Factor on the child diameters of the first breakup after the column
    const scalar ligamentFactor_;

    //- Child parcels per breakup
    const label nChild_;

    //- Rim velocity constant
    const scalar Cn_;

    //- Gas state at the parcel, valid during the evolution
    const typename parcelType::trackingData* td_;

    //- Events of this step: column breakups, shed parcels, breakup children
    FixedList<label, 3> events_;


    //- Unit vectors normal to U
    static void normals(const vector& U, vector& t1, vector& t2);

    //- Parcel with the state of p, a new diameter, mass and velocity
    void addChild
    (
        const parcelType& p,
        const scalar d,
        const scalar parcelMass,
        const vector& U
    );

    void column(parcelType& p, const scalar dt);

    void droplet(parcelType& p, const scalar dt);

    static void startDroplet(parcelType& p, const scalar stage);

public:

    TypeName("madabhushiBreakup");

    MadabhushiBreakup
    (
        const dictionary& dict,
        CloudType& owner,
        const word& modelName
    );

    MadabhushiBreakup(const MadabhushiBreakup<CloudType>& ppm);

    virtual autoPtr<CloudFunctionObject<CloudType>> clone() const
    {
        return autoPtr<CloudFunctionObject<CloudType>>
        (
            new MadabhushiBreakup<CloudType>(*this)
        );
    }

    virtual ~MadabhushiBreakup() = default;

    virtual void preEvolve(const typename parcelType::trackingData& td);

    virtual void postEvolve(const typename parcelType::trackingData& td);

    virtual void postMove
    (
        parcelType& p,
        const scalar dt,
        const point& position0,
        bool& keepParticle
    );
};

} // End namespace Foam

#ifdef NoRepository
    #include "MadabhushiBreakup.C"
#endif

#endif
