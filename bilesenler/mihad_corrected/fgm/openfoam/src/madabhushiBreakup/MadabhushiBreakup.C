// SPDX-License-Identifier: GPL-3.0-or-later
#include "MadabhushiBreakup.H"
#include "madabhushiRelations.H"
#include "mathematicalConstants.H"

template<class CloudType>
void Foam::MadabhushiBreakup<CloudType>::normals
(
    const vector& U,
    vector& t1,
    vector& t2
)
{
    const vector n = U/max(mag(U), VSMALL);
    // Start from the axis least aligned with U
    const vector a =
        mag(n.x()) < 0.6 ? vector(1, 0, 0) : vector(0, 1, 0);
    t1 = a - (a & n)*n;
    t1 /= mag(t1);
    t2 = n ^ t1;
}


template<class CloudType>
void Foam::MadabhushiBreakup<CloudType>::startDroplet
(
    parcelType& p,
    const scalar stage
)
{
    p.user() = stage;
    p.tc() = 0;
    p.y() = 0;
    p.yDot() = 0;
    p.tMom() = 0;
    p.KHindex() = 0;
    p.ms() = 0;
}


template<class CloudType>
void Foam::MadabhushiBreakup<CloudType>::addChild
(
    const parcelType& p,
    const scalar d,
    const scalar parcelMass,
    const vector& U
)
{
    parcelType* child = new parcelType(p);
    child->origId() = child->getNewParticleID();
    child->d() = d;
    child->d0() = d;
    child->mass0() = child->mass();
    child->nParticle() = parcelMass/child->mass();
    child->U() = U;
    child->age() = 0;
    startDroplet(*child, 200);
    this->owner().addParticle(child);
}


template<class CloudType>
void Foam::MadabhushiBreakup<CloudType>::column
(
    parcelType& p,
    const scalar dt
)
{
    const scalar rhoc = td_->rhoc();
    const scalar r = 0.5*p.d();
    const scalar slip = mag(p.U() - td_->Uc());

    // Droplets shed by surface waves
    if (slip > SMALL && B1_ > 0)
    {
        const madabhushi::Wave wave(r, slip, p.rho(), rhoc, p.mu(), p.sigma());
        const scalar dr = min(wave.stripping(r, B0_, B1_)*dt, 0.5*r);

        // The parent keeps its diameter until the shed mass is released
        const scalar mass = p.nParticle()*p.mass();
        p.ms() += mass*(1 - pow3(1 - dr/r));

        const scalar injected = mass*pow3(p.d0()/p.d());
        if (p.ms() > shedFraction_*injected)
        {
            const scalar shed = min(p.ms(), 0.9*mass);
            const scalar dc = 2*B0_*wave.lambda;

            if (dc < p.d())
            {
                vector t1, t2;
                normals(p.U(), t1, t2);
                const scalar angle =
                    constant::mathematical::twoPi
                   *this->owner().rndGen().template sample01<scalar>();
                const vector un =
                    A1_*wave.lambda*wave.omega
                   *(cos(angle)*t1 + sin(angle)*t2);

                addChild(p, dc, shed, p.U() + un);
                p.U() -= un*shed/(mass - shed);
                p.d() *= cbrt(1 - shed/mass);
                ++events_[1];
            }
            p.ms() = 0;
        }
    }

    // The local gas speed is used, so the column time is summed as a fraction
    p.tc() +=
        dt/(C0_*madabhushi::tStar(p.d0(), mag(td_->Uc()), p.rho(), rhoc));

    if (p.tc() >= 1)
    {
        startDroplet(p, 100);
        ++events_[0];
    }
}


template<class CloudType>
void Foam::MadabhushiBreakup<CloudType>::droplet
(
    parcelType& p,
    const scalar dt
)
{
    const scalar rhoc = td_->rhoc();
    const scalar slip = mag(p.U() - td_->Uc());
    const scalar We = rhoc*sqr(slip)*p.d()/p.sigma();

    const scalar Oh =
        madabhushi::ohnesorge(p.mu(), p.rho(), p.d(), p.sigma());

    if (We <= madabhushi::WeCritical(Oh))
    {
        // Surface tension holds the droplet together, also one that has
        // slowed down on the way: it becomes round again
        startDroplet(p, p.user() < 200 ? 100 : 200);
        return;
    }
    if (p.tMom() <= 0)
    {
        p.KHindex() =
            constant::mathematical::twoPi
           *this->owner().rndGen().template sample01<scalar>();
    }

    // The correlations are defined with the values at the start of the breakup;
    // a droplet that meets faster gas on the way breaks as from the higher
    // Weber number
    if (We > p.yDot())
    {
        p.yDot() = We;
        p.tMom() = madabhushi::tStar(p.d(), slip, p.rho(), rhoc);
    }
    const scalar We0 = p.yDot();
    p.tc() += dt/p.tMom();
    p.y() = min(p.tc()/madabhushi::Tdef, scalar(1));

    const bool first = p.user() < 200;
    const scalar stage = first ? 100 : 200;
    const scalar Tb = madabhushi::Tbreakup(We0);
    const scalar T1 = madabhushi::Tstart(We0);

    label released = label(p.user() - stage + 0.5);
    while
    (
        released < nChild_
     && p.tc() >= T1 + (Tb - T1)*scalar(released + 1)/nChild_
    )
    {
        const scalar SMD =
            madabhushi::childSMD(p.d(), We0, p.mu(), p.rho(), p.sigma())
           *(first ? ligamentFactor_ : 1);
        const scalar d = min
        (
            madabhushi::rootNormalDiameter
            (
                SMD,
                this->owner().rndGen().template GaussNormal<scalar>()
            ),
            p.d()
        );

        vector t1, t2;
        normals(p.U(), t1, t2);
        const scalar angle =
            p.KHindex()
          + constant::mathematical::twoPi*scalar(released)/nChild_;
        const vector U =
            p.U()
          + madabhushi::rimVelocity(Cn_, p.d(), We0, p.tMom())
           *(cos(angle)*t1 + sin(angle)*t2);

        const scalar mass = p.nParticle()*p.mass();
        const label left = nChild_ - released;
        ++released;
        ++events_[2];

        if (left == 1)
        {
            // The parent itself becomes the last child parcel
            p.nParticle() *= pow3(p.d()/d);
            p.d() = d;
            p.d0() = d;
            p.mass0() = p.mass();
            p.U() = U;
            p.age() = 0;
            startDroplet(p, 200);
            return;
        }

        addChild(p, d, mass/left, U);
        p.nParticle() *= scalar(left - 1)/left;
        p.user() = stage + released;
    }
}


template<class CloudType>
Foam::MadabhushiBreakup<CloudType>::MadabhushiBreakup
(
    const dictionary& dict,
    CloudType& owner,
    const word& modelName
)
:
    CloudFunctionObject<CloudType>(dict, owner, modelName, typeName),
    C0_(this->coeffDict().template getOrDefault<scalar>("C0", 3.44)),
    B0_(this->coeffDict().template getOrDefault<scalar>("B0", 2.44)),
    B1_(this->coeffDict().template getOrDefault<scalar>("B1", 10)),
    A1_(this->coeffDict().template getOrDefault<scalar>("A1", 0.188)),
    shedFraction_
    (
        this->coeffDict().template getOrDefault<scalar>("shedFraction", 0.05)
    ),
    ligamentFactor_
    (
        this->coeffDict().template getOrDefault<scalar>("ligamentFactor", 0.4)
    ),
    nChild_(this->coeffDict().template getOrDefault<label>("nChild", 5)),
    Cn_(this->coeffDict().template getOrDefault<scalar>("Cn", 5)),
    td_(nullptr),
    events_(Zero)
{
    if
    (
        C0_ <= 0 || B0_ <= 0 || B1_ < 0 || A1_ < 0 || shedFraction_ <= 0
     || ligamentFactor_ <= 0 || nChild_ < 1 || Cn_ < 0
    )
    {
        FatalIOErrorInFunction(this->coeffDict())
            << "C0, B0, shedFraction, ligamentFactor and nChild must be "
            << "positive, B1 (0 = no wave shedding), A1 and Cn not negative"
            << exit(FatalIOError);
    }

    // Two breakup models would both change the same parcels
    const dictionary& models = owner.subModelProperties();
    for (const word name : {"breakupModel", "atomizationModel"})
    {
        if (models.getOrDefault<word>(name, "none") != "none")
        {
            FatalIOErrorInFunction(models)
                << typeName << " needs " << name << " none"
                << exit(FatalIOError);
        }
    }
    if (!models.subDict("particleForces").found("madabhushiDrag"))
    {
        FatalIOErrorInFunction(models)
            << typeName << " needs the particle force madabhushiDrag"
            << exit(FatalIOError);
    }
}


template<class CloudType>
Foam::MadabhushiBreakup<CloudType>::MadabhushiBreakup
(
    const MadabhushiBreakup<CloudType>& ppm
)
:
    CloudFunctionObject<CloudType>(ppm),
    C0_(ppm.C0_),
    B0_(ppm.B0_),
    B1_(ppm.B1_),
    A1_(ppm.A1_),
    shedFraction_(ppm.shedFraction_),
    ligamentFactor_(ppm.ligamentFactor_),
    nChild_(ppm.nChild_),
    Cn_(ppm.Cn_),
    td_(nullptr),
    events_(Zero)
{}


template<class CloudType>
void Foam::MadabhushiBreakup<CloudType>::preEvolve
(
    const typename parcelType::trackingData& td
)
{
    td_ = &td;
    events_ = Zero;
}


template<class CloudType>
void Foam::MadabhushiBreakup<CloudType>::postEvolve
(
    const typename parcelType::trackingData& td
)
{
    td_ = nullptr;
    for (label& n : events_)
    {
        reduce(n, sumOp<label>());
    }
    Info<< "Madabhushi breakup: column breakups " << events_[0]
        << ", shed parcels " << events_[1]
        << ", child parcels " << events_[2] << nl;
}


template<class CloudType>
void Foam::MadabhushiBreakup<CloudType>::postMove
(
    parcelType& p,
    const scalar dt,
    const point&,
    bool& keepParticle
)
{
    // td_ holds the gas state of this parcel only if the step was calculated
    if (!keepParticle || !p.active() || !td_ || dt <= ROOTVSMALL)
    {
        return;
    }

    if (p.user() < 0.5)
    {
        column(p, dt);
    }
    else
    {
        droplet(p, dt);
    }
}
