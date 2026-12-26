// SPDX-License-Identifier: GPL-3.0-or-later
#include "basicSprayCloud.H"
#include "FgmWallFilmModel.H"
#include "meshTools.H"
#include <cmath>
namespace Foam
{
template<class CloudType>
FgmWallFilmModel<CloudType>::FgmWallFilmModel(const dictionary& dict, CloudType& cloud)
:
    SurfaceFilmModel<CloudType>(dict, cloud, typeName),
    liquid_(cloud.mesh().template lookupObject<SLGThermo>("SLGThermo").liquids().properties()[0]),
    splash_(this->coeffDict().template getOrDefault<Switch>("splash", true)),
    filmDamping_(this->coeffDict().template getOrDefault<Switch>("filmDamping", true)),
    nSplash_(this->coeffDict().template getOrDefault<label>("parcelsPerSplash", 4)),
    maxSplash_(this->coeffDict().template getOrDefault<scalar>("maxSplashFraction", 0.75))
{
    if (nSplash_ < 1 || maxSplash_ < 0 || maxSplash_ > 1)
        FatalIOErrorInFunction(this->coeffDict())
            << "parcelsPerSplash must be at least 1 and maxSplashFraction in [0, 1]" << exit(FatalIOError);
    film_.reset(new fgmWallFilm(this->coeffDict(), cloud.mesh(),
        cloud.mesh().template lookupObject<SLGThermo>("SLGThermo"), cloud.g().value(),
        cloud.outputProperties().subDictOrAdd("oscarWallFilm", keyType::LITERAL)));
}

template<class CloudType>
FgmWallFilmModel<CloudType>::FgmWallFilmModel(const FgmWallFilmModel<CloudType>& other)
:
    SurfaceFilmModel<CloudType>(other), liquid_(other.liquid_), splash_(other.splash_),
    filmDamping_(other.filmDamping_), nSplash_(other.nSplash_),
    maxSplash_(other.maxSplash_)
{
    FatalErrorInFunction << "A cloud with a wall film cannot be copied" << exit(FatalError);
}

template<class CloudType>
scalar FgmWallFilmModel<CloudType>::gaussian()
{
    return this->owner().rndGen().template GaussNormal<scalar>();
}

template<class CloudType>
bool FgmWallFilmModel<CloudType>::transferParcel(parcelType& p, const polyPatch& pp, bool& keepParticle)
{
    using constant::mathematical::pi;
    const label patchi = pp.index();
    fgmWallFilm& film = film_();
    if (!film.isFilm(patchi)) return false;

    CloudType& cloud = this->owner();
    Random& rnd = cloud.rndGen();
    const label facei = pp.whichFace(p.face());
    const vector nw = -pp.faceNormals()[facei];         // into the gas
    const vector& Uw = cloud.U().boundaryField()[patchi][facei];
    const scalar pc = cloud.mesh().template lookupObject<SLGThermo>("SLGThermo")
        .thermo().p()[p.cell()];

    const vector Ur = p.U() - Uw;
    const scalar w0 = max(-(Ur & nw), scalar(0));
    const vector Ut = Ur - nw*(Ur & nw);
    const scalar d0 = p.d(), rho = p.rho(), mass = p.nParticle()*p.mass();
    const scalar Tl = min(max(p.T(), liquid_.Tt()), 0.99*liquid_.Tc());
    const scalar sigma = max(liquid_.sigma(pc, Tl), scalar(1e-6)), mu = liquid_.mu(pc, Tl);

    const scalar We = rho*sqr(w0)*d0/sigma, Re = rho*w0*d0/mu;
    const scalar h = filmDamping_ ? film.thickness(patchi, facei) : 0;
    const scalar E2 = Re > SMALL ? We/(min(h/d0, scalar(1)) + 1/std::sqrt(Re)) : 0;
    const scalar Ecrit2 = sqr(57.7);
    const bool hot = film.hot(patchi, facei, pc);

    if (hot && (E2 < Ecrit2 || !splash_))
    {
        // Vapour cushion: rebound
        const scalar a = std::atan2(w0, mag(Ut));
        const scalar e = 0.993 - a*(1.76 - a*(1.56 - a*0.49));
        p.U() = Uw + 5.0/7.0*Ut + e*w0*nw;
        film.addSplash(mass, mass);
        keepParticle = true;
        return true;
    }

    scalar ys = 0;
    if (splash_ && E2 > Ecrit2) ys = min(1.8e-4*(E2 - Ecrit2), maxSplash_);
    if (ys > 0)
    {
        const vector et = mag(Ut) > SMALL ? Ut/mag(Ut) : normalised(nw ^ (mag(nw.x()) < 0.7 ? vector(1,0,0) : vector(0,1,0)));
        const vector ep = nw ^ et;
        // Direction in the wall plane: Naber and Reitz wall jet
        const scalar s = min(mag(Ut)/max(mag(Ur), SMALL), scalar(0.999));
        scalar lo = 1e-6, hi = 200;
        for (label i = 0; i < 50; ++i)
        {
            const scalar o = 0.5*(lo + hi);
            ((1/std::tanh(0.5*o))/(1 + sqr(pi/o)) < s ? lo : hi) = o;
        }
        const scalar omega = 0.5*(lo + hi);

        const scalar D = max(max(Ecrit2/E2, 6.4/max(We, SMALL)), scalar(0.06))*d0/std::sqrt(2.0);
        scalarList d(nSplash_);
        scalar volume = 0;
        for (scalar& di : d)
        {
            di = min(max(D*std::sqrt(-std::log(1 - 0.999*rnd.sample01<scalar>())), 0.02*d0), d0);
            volume += pi/6*pow3(di);
        }
        const scalar number = ys*mass/(rho*volume);
        const fvMesh& mesh = cloud.mesh();
        const vector inwards = mesh.C()[p.cell()] - mesh.Cf().boundaryField()[patchi][facei];
        vector carried(Zero);
        for (const scalar di : d)
        {
            const scalar psi = (rnd.sample01<scalar>() < 0.5 ? -1 : 1)
                *min(-pi/omega*std::log(1 - rnd.sample01<scalar>()*(1 - std::exp(-omega))), pi);
            // Normal speed: Nukiyama-Tanasawa (x^2 exp(-x^2)), peak 0.2 w0
            const scalar wn = 0.2*w0*std::sqrt(0.5*(sqr(gaussian()) + sqr(gaussian()) + sqr(gaussian())));
            const vector radial = std::cos(psi)*et + std::sin(psi)*ep;
            vector Us = wn*nw + (0.12*w0 + 0.1*w0*gaussian())*radial + 0.8*Ut;
            if (mag(Us) > mag(Ur)) Us *= mag(Ur)/mag(Us);

            parcelType* q = new parcelType(p);
            q->origId() = q->getNewParticleID();
            q->origProc() = Pstream::myProcNo();
            q->track(0.02*rnd.sample01<scalar>()*inwards, 0);
            q->d() = di;
            q->nParticle() = number;
            q->mass0() = rho*pi/6*pow3(di);
            q->U() = Uw + Us;
            meshTools::constrainDirection(mesh, mesh.solutionD(), q->U());
            carried += Us/scalar(nSplash_);
            cloud.addParticle(q);
        }
        film.impinge(patchi, facei, (1 - ys)*mass, (1 - ys)*mass*0.8*Ut, p.T());
    }
    else film.impinge(patchi, facei, mass, mass*Ut, p.T());
    film.addSplash(mass, ys*mass);
    keepParticle = false;
    return true;
}
}
makeSurfaceFilmModelType(FgmWallFilmModel, basicSprayCloud);
