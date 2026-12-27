// SPDX-License-Identifier: GPL-3.0-or-later
//
// Drag for the Madabhushi breakup model: 1.48 in the liquid column, sphere to
// disc (1.2 on the widened frontal area) while a droplet deforms, sphere else.
// Use only together with the cloud function madabhushiBreakup, which keeps the
// parcel state read here.
#ifndef MadabhushiDragForce_H
#define MadabhushiDragForce_H

#include "ParticleForce.H"

namespace Foam
{

template<class CloudType>
class MadabhushiDragForce
:
    public ParticleForce<CloudType>
{
    //- Drag coefficient in the liquid column
    const scalar CdColumn_;

    //- Drag coefficient of the disc
    const scalar CdDisc_;

    //- Use the frontal area of the deformed droplet
    const bool discArea_;

public:

    TypeName("madabhushiDrag");

    MadabhushiDragForce
    (
        CloudType& owner,
        const fvMesh& mesh,
        const dictionary& dict
    );

    MadabhushiDragForce(const MadabhushiDragForce<CloudType>& df) = default;

    virtual autoPtr<ParticleForce<CloudType>> clone() const
    {
        return autoPtr<ParticleForce<CloudType>>
        (
            new MadabhushiDragForce<CloudType>(*this)
        );
    }

    virtual ~MadabhushiDragForce() = default;

    virtual forceSuSp calcCoupled
    (
        const typename CloudType::parcelType& p,
        const typename CloudType::parcelType::trackingData& td,
        const scalar dt,
        const scalar mass,
        const scalar Re,
        const scalar muc
    ) const;
};

} // End namespace Foam

#ifdef NoRepository
    #include "MadabhushiDragForce.C"
#endif

#endif
