// SPDX-License-Identifier: GPL-3.0-or-later
#include "MadabhushiDragForce.H"
#include "madabhushiRelations.H"

template<class CloudType>
Foam::MadabhushiDragForce<CloudType>::MadabhushiDragForce
(
    CloudType& owner,
    const fvMesh& mesh,
    const dictionary& dict
)
:
    ParticleForce<CloudType>(owner, mesh, dict, typeName, true),
    CdColumn_(this->coeffs().template getOrDefault<scalar>("CdColumn", 1.48)),
    CdDisc_(this->coeffs().template getOrDefault<scalar>("CdDisc", 1.2)),
    discArea_(this->coeffs().template getOrDefault<bool>("discArea", true))
{}


template<class CloudType>
Foam::forceSuSp Foam::MadabhushiDragForce<CloudType>::calcCoupled
(
    const typename CloudType::parcelType& p,
    const typename CloudType::parcelType::trackingData& td,
    const scalar dt,
    const scalar mass,
    const scalar Re,
    const scalar muc
) const
{
    // Sphere, same law as sphereDrag
    scalar CdRe =
        Re > 1000 ? 0.424*Re : 24*(1 + (1.0/6.0)*pow(Re, 2.0/3.0));

    if (p.user() < 0.5)
    {
        CdRe = CdColumn_*Re;
    }
    else if (p.y() > 0)
    {
        const scalar y = min(p.y(), scalar(1));
        const scalar width =
            discArea_ ? 1 + y*(madabhushi::discRatio(p.yDot()) - 1) : 1;
        CdRe = ((1 - y)*CdRe + y*CdDisc_*Re)*sqr(width);
    }

    return forceSuSp(Zero, mass*0.75*muc*CdRe/(p.rho()*sqr(p.d())));
}
