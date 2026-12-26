// SPDX-License-Identifier: GPL-3.0-or-later
#include "fgmWallFilm.H"
#include "syncTools.H"
#include "wallPolyPatch.H"
#include "calculatedFvPatchFields.H"
#include "turbulentFluidThermoModel.H"
#include "wordRes.H"
#include <cmath>
namespace Foam
{
namespace
{
const scalar kappaVK = 0.41, E0 = 9.793;

// Law of the wall. Returns u+; ks+ = 0 is the smooth wall. The factor 0.3
// gives the fully rough limit u+ = ln(y/ks)/kappa + 8.5.
scalar uPlus(const scalar yp, const scalar ksp)
{
    return min(yp, max(std::log(max(E0*yp/(1 + 0.3*ksp), 1 + SMALL))/kappaVK, scalar(1)));
}

// Friction velocity for relative velocity Ur at distance y
scalar frictionVelocity(const scalar Ur, const scalar y, const scalar nu, const scalar ks)
{
    scalar lo = 0, hi = max(Ur, scalar(1e-12));     // u+ >= 1
    for (label i = 0; i < 40; ++i)
    {
        const scalar u = 0.5*(lo + hi);
        (u*uPlus(u*y/nu, u*ks/nu) < Ur ? lo : hi) = u;
    }
    return 0.5*(lo + hi);
}

// Transfer velocity of heat or vapour, u*/T+, smooth wall, molecular number s
scalar transferVelocity(const scalar u, const scalar y, const scalar nu, const scalar s)
{
    const scalar st = 0.85, yp = u*y/nu;
    const scalar molecular = nu/(s*y);
    if (yp < SMALL) return molecular;
    const scalar P = 9.24*(std::pow(s/st, 0.75) - 1)*(1 + 0.28*std::exp(-0.007*s/st));
    return max(molecular, u/max(st*(uPlus(yp, 0) + P), scalar(0.1)));
}
}

fgmWallFilm::fgmWallFilm
(const dictionary& coeffs, const fvMesh& mesh, const SLGThermo& slg, const vector& g, dictionary& totals)
:
    mesh_(mesh), slg_(slg), g_(g),
    liquid_(slg.liquids().properties()[0]),
    gid_(slg.carrier().species().find(slg.liquids().components()[0])),
    minThickness_(coeffs.getOrDefault<scalar>("minThickness", 1e-6)),
    wavySurface_(coeffs.getOrDefault<Switch>("wavySurface", true)),
    evaporation_(coeffs.getOrDefault<Switch>("evaporation", true)),
    timeScale_(coeffs.getOrDefault<scalar>("timeScale", 1)),
    leidenfrost_(coeffs.getOrDefault<scalar>("criticalTemperatureFactor", 1.1)),
    start_(mesh.boundary().size(), -1),
#define FILM_FIELD(member, name, dims) member(IOobject(name, mesh.time().timeName(), mesh, IOobject::READ_IF_PRESENT, IOobject::AUTO_WRITE), mesh, dims, calculatedFvPatchField<scalar>::typeName)
    FILM_FIELD(mass_, "wallFilmMass", dimensionedScalar(dimMass/dimArea, Zero)),
    FILM_FIELD(thickness_, "wallFilmThickness", dimensionedScalar(dimLength, Zero)),
    FILM_FIELD(U_, "wallFilmVelocity", dimensionedVector(dimVelocity, Zero)),
    FILM_FIELD(T_, "wallFilmTemperature", dimensionedScalar(dimTemperature, Zero)),
    FILM_FIELD(evaporationRate_, "wallFilmEvaporation", dimensionedScalar(dimMass/dimArea/dimTime, Zero)),
#undef FILM_FIELD
    totals_(totals), splashed_(0), impinged_(0)
{
    if (slg.liquids().components().size() != 1 || gid_ < 0)
        FatalErrorInFunction << "The wall film needs one pure liquid whose vapour is a carrier species"
            << exit(FatalError);
    if (minThickness_ <= 0 || timeScale_ < 1 || leidenfrost_ < 1)
        FatalIOErrorInFunction(coeffs) << "minThickness must be positive, timeScale and "
            << "criticalTemperatureFactor at least 1" << exit(FatalIOError);

    const dictionary& walls = coeffs.subDict("patches");
    DynamicList<label> patches;
    DynamicList<wallHeat> heat;
    DynamicList<scalar> Twall;
    label n = 0;
    for (const polyPatch& pp : mesh.boundaryMesh())
    {
        const entry* e = walls.findEntry(pp.name(), keyType::REGEX);
        if (!e || !e->isDict()) continue;
        if (!isA<wallPolyPatch>(pp))
            FatalIOErrorInFunction(coeffs) << "Film patch " << pp.name() << " is not a wall"
                << exit(FatalIOError);
        const token t(e->dict().lookup("wallTemperature"));
        if (t.isNumber()) {heat.append(FIXED); Twall.append(t.number());}
        else if (t.isWord("adiabatic")) {heat.append(ADIABATIC); Twall.append(0);}
        else if (t.isWord("patch")) {heat.append(PATCH); Twall.append(0);}
        else FatalIOErrorInFunction(coeffs) << "wallTemperature of " << pp.name()
            << " must be adiabatic, patch or a temperature in K" << exit(FatalIOError);
        start_[pp.index()] = n;
        n += pp.size();
        patches.append(pp.index());
    }
    if (patches.empty())
        FatalIOErrorInFunction(coeffs) << "No wall patch has a film" << exit(FatalIOError);
    patches_.transfer(patches); heat_.transfer(heat); Twall_.transfer(Twall);
    impactMass_.setSize(n, Zero); impactMomentum_.setSize(n, Zero); impactHeat_.setSize(n, Zero);
    findEdges();

    label nFaces = n, nOpen = 0;
    for (const label s : edgeState_) if (s == 0) ++nOpen;
    reduce(nFaces, sumOp<label>()); reduce(nOpen, sumOp<label>());
    Info<< "    Wall film on " << patches_.size() << " wall zone(s), " << nFaces
        << " faces, open edges " << nOpen << ", film time scale " << timeScale_ << endl;
}

void fgmWallFilm::findEdges()
{
    const polyBoundaryMesh& pbm = mesh_.boundaryMesh();
    // 0 no film, 1 film; second list marks edges on an opening
    labelList sides(mesh_.nEdges(), Zero), open(mesh_.nEdges(), Zero);
    for (const polyPatch& pp : pbm)
    {
        const bool film = isFilm(pp.index());
        const bool opening = !film && !pp.coupled() && !isA<wallPolyPatch>(pp)
            && !polyPatch::constraintType(pp.type());
        if (!film && !opening) continue;
        const labelList& me = pp.meshEdges();
        for (const labelList& fe : pp.faceEdges())
            for (const label e : fe)
                if (film) ++sides[me[e]]; else open[me[e]] = 1;
    }
    labelList allSides(sides);
    syncTools::syncEdgeList(mesh_, allSides, plusEqOp<label>(), label(0));
    syncTools::syncEdgeList(mesh_, open, maxEqOp<label>(), label(0));

    labelList index(mesh_.nEdges(), -1);
    DynamicList<label> used, state;
    faceEdges_.setSize(impactMass_.size());
    edgeOut_.setSize(impactMass_.size());
    for (const label patchi : patches_)
    {
        const polyPatch& pp = pbm[patchi];
        const labelList& me = pp.meshEdges();
        forAll(pp, i)
        {
            const label f = start_[patchi] + i;
            const labelList& fe = pp.faceEdges()[i];
            const vector nf = normalised(pp.faceAreas()[i]);
            faceEdges_[f].setSize(fe.size());
            edgeOut_[f].setSize(fe.size());
            forAll(fe, j)
            {
                const label e = me[fe[j]];
                if (index[e] < 0)
                {
                    index[e] = used.size();
                    used.append(e);
                    // More than two film faces on an edge: no exchange
                    state.append(allSides[e] == 2 ? 2 : (allSides[e] == 1 && open[e]) ? 0 : 1);
                }
                faceEdges_[f][j] = index[e];
                const edge& ed = mesh_.edges()[e];
                vector out = ed.vec(mesh_.points()) ^ nf;
                if ((out & (ed.centre(mesh_.points()) - pp.faceCentres()[i])) < 0) out = -out;
                edgeOut_[f][j] = out;
            }
        }
    }
    meshEdges_.transfer(used);
    edgeState_.transfer(state);
}

template<class Type>
Field<Type> fgmWallFilm::gather(const GeometricField<Type,fvPatchField,volMesh>& vf) const
{
    Field<Type> f(impactMass_.size());
    for (const label patchi : patches_)
        SubList<Type>(f, mesh_.boundary()[patchi].size(), start_[patchi]) = vf.boundaryField()[patchi];
    return f;
}

template<class Type>
void fgmWallFilm::scatter(const Field<Type>& f, GeometricField<Type,fvPatchField,volMesh>& vf) const
{
    for (const label patchi : patches_)
        vf.boundaryFieldRef()[patchi] == SubField<Type>(f, mesh_.boundary()[patchi].size(), start_[patchi]);
}

scalar fgmWallFilm::saturationTemperature(const scalar p) const
{
    return p < 0.99*liquid_.Pc() ? liquid_.pvInvert(p) : 0.99*liquid_.Tc();
}

bool fgmWallFilm::hot(const label patchi, const label facei, const scalar p) const
{
    const label i = patches_.find(patchi);
    if (heat_[i] == ADIABATIC) return false;
    const scalar Tw = heat_[i] == FIXED ? Twall_[i]
        : slg_.thermo().T().boundaryField()[patchi][facei];
    return Tw > leidenfrost_*saturationTemperature(p);
}

void fgmWallFilm::impinge
(const label patchi, const label facei, const scalar mass, const vector& momentum, const scalar T)
{
    const label f = start_[patchi] + facei;
    impactMass_[f] += mass;
    impactMomentum_[f] += momentum;
    impactHeat_[f] += mass*T;
}

void fgmWallFilm::evolve
(const scalar dt, const volScalarField& rhoGas, const volVectorField& UGas, gasSources& gas)
{
    const label n = impactMass_.size();
    const scalar dtFilm = timeScale_*dt;
    const fluidThermo& thermo = slg_.thermo();
    const basicSpecieMixture& carrier = slg_.carrier();
    const volScalarField CpGas(thermo.Cp()), kappaGas(thermo.kappa()), muGas(thermo.mu());
    const volScalarField& pGas = thermo.p();
    const volScalarField& TGas = thermo.T();
    const volScalarField* kPtr = mesh_.findObject<volScalarField>("k");
    const auto* turbulence = mesh_.findObject<compressible::turbulenceModel>(turbulenceModel::propertiesName);

    scalarField m(gather(mass_)), T(gather(T_)), evaporated(n, Zero);
    vectorField U(gather(U_));

    // --- Geometry and the cell next to each film face
    scalarField area(n), y(n), tauWall(n, Zero), heatWall(n, Zero);
    vectorField nf(n);
    labelList cells(n);
    for (const label patchi : patches_)
    {
        const fvPatch& p = mesh_.boundary()[patchi];
        const vectorField pn(p.nf());
        const scalarField pd(p.nf() & p.delta());
        // What the gas equations already exchange with the bare wall
        tmp<scalarField> muEff, flux;
        if (turbulence && p.size())
        {
            muEff = turbulence->muEff(patchi);
            const fvPatchScalarField& he = thermo.he().boundaryField()[patchi];
            flux = -turbulence->alphaEff(patchi)*he.snGrad();
        }
        forAll(p, i)
        {
            const label f = start_[patchi] + i;
            area[f] = p.magSf()[i]; y[f] = max(pd[i], VSMALL); nf[f] = pn[i];
            cells[f] = p.faceCells()[i];
            if (muEff.valid()) {tauWall[f] = muEff()[i]/y[f]; heatWall[f] = flux()[i];}
        }
    }

    // --- Impact
    scalar landed = 0, before = 0;
    forAll(m, f)
    {
        before += m[f]*area[f];
        const scalar dm = timeScale_*impactMass_[f]/area[f];
        if (dm <= 0) continue;
        landed += dm*area[f];
        const scalar m1 = m[f] + dm;
        const vector Pt = impactMomentum_[f] - nf[f]*(nf[f] & impactMomentum_[f]);
        U[f] = (m[f]*U[f] + timeScale_*Pt/area[f])/m1;
        T[f] = (m[f]*T[f] + timeScale_*impactHeat_[f]/area[f])/m1;
        m[f] = m1;
    }
    impactMass_ = Zero; impactMomentum_ = Zero; impactHeat_ = Zero;

    // --- Local film and gas-side transfer coefficients
    const scalar mMin = 1e-9;                           // [kg/m2] below: no motion
    scalarField rho(n, 1000), mu(n, 1e-3), delta(n, Zero), wet(n, Zero), drag(n, Zero), uStar(n, Zero);
    vectorField Ut(n);
    forAll(m, f)
    {
        const label c = cells[f];
        Ut[f] = UGas[c] - nf[f]*(nf[f] & UGas[c]);
        if (m[f] <= 0) {U[f] = Zero; continue;}
        const scalar Tp = min(max(T[f], liquid_.Tt()), 0.99*liquid_.Tc());
        rho[f] = liquid_.rho(pGas[c], Tp);
        mu[f] = liquid_.mu(pGas[c], Tp);
        const scalar d = m[f]/rho[f];
        wet[f] = min(d/minThickness_, scalar(1));
        delta[f] = max(d, minThickness_);
        const scalar nu = muGas[c]/rhoGas[c], Ur = mag(Ut[f] - U[f]);
        scalar u = frictionVelocity(Ur, y[f], nu, 0);
        // Heat and vapour follow the smooth-wall law: measured rates on wavy
        // water films equal those of a smooth pipe (Schneiter 1966), because
        // waves add form drag but no matching heat transfer.
        uStar[f] = kPtr ? max(u, 0.5477*sqrt(max((*kPtr)[c], scalar(0)))) : u;
        if (wavySurface_)
        {
            for (label i = 0; i < 20; ++i)
            {
                const scalar tau = rhoGas[c]*sqr(u);
                const scalar ks = min(2*(0.735 + 0.009255*tau)*delta[f]*wet[f], 2*y[f]);
                const scalar u1 = frictionVelocity(Ur, y[f], nu, ks);
                if (mag(u1 - u) < 1e-4*u1) {u = u1; break;}
                u = 0.5*(u + u1);
            }
        }
        drag[f] = rhoGas[c]*sqr(u)/max(Ur, SMALL);
    }

    // --- Transport, explicit upwind with sub-steps, implicit wall friction
    const label nEdge = meshEdges_.size();
    scalar left = 0, t = 0;
    label steps = 0;
    while (t < dtFilm*(1 - 1e-9))
    {
        // Edge sums: neighbour value = sum - own value
        scalarField flux(nEdge, Zero), mE(nEdge, Zero), hE(nEdge, Zero), pE(nEdge, Zero);
        vectorField qE(nEdge, Zero);
        scalarField head(n, Zero);
        forAll(m, f)
        {
            if (m[f] <= mMin) U[f] = Zero;
            head[f] = m[f]*max(g_ & nf[f], scalar(0));
            forAll(faceEdges_[f], j)
            {
                const label e = faceEdges_[f][j];
                flux[e] += U[f] & edgeOut_[f][j];
                mE[e] += m[f]; hE[e] += m[f]*T[f]; qE[e] += m[f]*U[f]; pE[e] += head[f];
            }
        }
        syncTools::syncEdgeList(mesh_, meshEdges_, flux, plusEqOp<scalar>(), scalar(0));
        syncTools::syncEdgeList(mesh_, meshEdges_, mE, plusEqOp<scalar>(), scalar(0));
        syncTools::syncEdgeList(mesh_, meshEdges_, hE, plusEqOp<scalar>(), scalar(0));
        syncTools::syncEdgeList(mesh_, meshEdges_, pE, plusEqOp<scalar>(), scalar(0));
        syncTools::syncEdgeList(mesh_, meshEdges_, qE, plusEqOp<vector>(), vector(Zero));

        const auto outflow = [&](const label f, const label j)
        {
            const label e = faceEdges_[f][j];
            const scalar own = U[f] & edgeOut_[f][j];
            if (edgeState_[e] == 1) return scalar(0);
            if (edgeState_[e] == 0) return max(own, scalar(0));
            return own - 0.5*flux[e];                   // (own - neighbour)/2
        };
        scalar rate = 0;
        forAll(m, f)
        {
            scalar out = 0;
            forAll(faceEdges_[f], j) out += max(outflow(f, j), scalar(0));
            rate = max(rate, out/area[f]);
        }
        reduce(rate, maxOp<scalar>());
        const scalar h = min(dtFilm - t, 0.5/max(rate, VSMALL));

        scalarField m1(m), mT(m*T);
        vectorField mU(m*U);
        forAll(m, f)
        {
            vector slope(Zero);
            forAll(faceEdges_[f], j)
            {
                const label e = faceEdges_[f][j];
                const vector& out = edgeOut_[f][j];
                const scalar pe = edgeState_[e] == 2 ? 0.5*pE[e] : head[f];
                slope += (pe - head[f])*out/area[f];
                const scalar phi = outflow(f, j)*h/area[f];
                if (phi > 0)
                {
                    m1[f] -= phi*m[f]; mT[f] -= phi*m[f]*T[f]; mU[f] -= phi*m[f]*U[f];
                    if (edgeState_[e] == 0) left += phi*m[f]*area[f];
                }
                else if (phi < 0)
                {
                    m1[f] -= phi*(mE[e] - m[f]);
                    mT[f] -= phi*(hE[e] - m[f]*T[f]);
                    // Momentum follows the wall around a corner
                    const vector q = qE[e] - m[f]*U[f];
                    const vector qt = q - nf[f]*(nf[f] & q);
                    mU[f] -= phi*qt*(mag(qt) > VSMALL ? mag(q)/mag(qt) : 0);
                }
            }
            if (m1[f] <= VSMALL) {m1[f] = 0; U[f] = Zero; m[f] = 0; continue;}
            const scalar d = max(m1[f]/rho[f], minThickness_);
            const vector gt = g_ - nf[f]*(nf[f] & g_);
            // Parabolic profile: wall shear = 3 mu U/delta - half of the gas shear
            const scalar gasDrag = 1.5*drag[f]*wet[f], wallDrag = 3*mu[f]/d*max(wet[f], SMALL);
            U[f] = (mU[f] + h*(gasDrag*Ut[f] + m1[f]*gt - m1[f]/rho[f]*slope))
                /(m1[f] + h*(gasDrag + wallDrag));
            T[f] = mT[f]/m1[f];
            m[f] = m1[f];
        }
        t += h;
        ++steps;
    }

    // --- Heat, evaporation and transfer to the gas
    scalar vapour = 0, fromWall = 0;
    forAll(m, f)
    {
        const label c = cells[f];
        if (m[f] <= 0) continue;
        const scalar p = pGas[c], Tg = TGas[c], rhog = rhoGas[c], cpg = CpGas[c];
        const scalar nu = muGas[c]/rhog;
        const scalar Tsat = saturationTemperature(p);
        const scalar d = m[f]/rho[f];
        wet[f] = min(d/minThickness_, scalar(1));
        const scalar dLocal = max(d, minThickness_), mLocal = dLocal*rho[f];
        const scalar Tp = min(max(T[f], liquid_.Tt()), Tsat);
        const scalar cpl = liquid_.Cp(p, Tp), kl = liquid_.kappa(p, Tp);
        const scalar cpv = carrier.Cp(gid_, p, Tp);
        const scalar hc = rhog*cpg*transferVelocity(uStar[f], y[f], nu, cpg*muGas[c]/kappaGas[c]);

        // Vapour: Stefan flow with the bulk vapour fraction of the cell
        const scalar Yb = min(max(carrier.Y(gid_)[c], scalar(0)), scalar(1));
        scalar dryMoles = 0;
        forAll(carrier.Y(), i) if (i != gid_) dryMoles += max(carrier.Y(i)[c], scalar(0))/carrier.W(i);
        const scalar Wdry = dryMoles > VSMALL ? (1 - Yb)/dryMoles : 28.0, Wv = carrier.W(gid_);
        const auto evaporation = [&](const scalar Ts)
        {
            if (!evaporation_ || Yb >= 1 - SMALL) return scalar(0);
            const scalar Xs = min(liquid_.pv(p, Ts)/p, scalar(1) - 1e-8);
            const scalar Ys = Xs*Wv/(Xs*Wv + (1 - Xs)*Wdry);
            if (Ys <= Yb) return scalar(0);
            const scalar Tref = (2*Ts + max(Tg, Ts))/3;
            const scalar Dv = liquid_.D(p, Tref);
            return rhog*transferVelocity(uStar[f], y[f], nu, nu/Dv)*std::log1p((Ys - Yb)/(1 - Ys));
        };
        // Convection to the surface with outgoing vapour (Ackermann)
        const auto convection = [&](const scalar Ts, const scalar mv)
        {
            const scalar a = mv*cpv/hc;
            return hc*(Tg - Ts)*(a > 1e-6 ? a/std::expm1(min(a, scalar(50))) : 1);
        };

        label ip = 0;
        while (ip + 1 < patches_.size() && f >= start_[patches_[ip + 1]]) ++ip;
        const bool conducting = heat_[ip] != ADIABATIC;
        const scalar Tw = heat_[ip] == FIXED ? Twall_[ip]
            : TGas.boundaryField()[patches_[ip]][f - start_[patches_[ip]]];

        // Backward Euler for the mean temperature with a parabolic profile.
        // Unknown: surface temperature. The residual rises with it.
        scalar mv = 0, q = 0, qw = 0, Tm = T[f], latent = 0;
        const auto residual = [&](const scalar Ts)
        {
            mv = evaporation(Ts);
            latent = liquid_.hl(p, min(Ts, 0.99*liquid_.Tc()));
            q = convection(Ts, mv);
            const scalar qs = q - mv*latent;
            Tm = conducting ? (Ts + 0.5*Tw - 0.25*qs*dLocal/kl)/1.5 : Ts - qs*dLocal/(3*kl);
            qw = conducting ? 3*kl*(Tw - Tm)/dLocal - 0.5*qs : 0;
            return mLocal*cpl*(Tm - T[f])/dtFilm - qs - qw;
        };
        scalar lo = max(liquid_.Tt(), 0.5*min(T[f], Tg)), hi = Tsat - 1e-3;
        const scalar excess = -residual(hi);
        if (excess > 0) mv += excess/latent;            // boiling
        else
        {
            for (label i = 0; i < 50 && hi - lo > 1e-6; ++i)
            {
                const scalar Ts = 0.5*(lo + hi);
                (residual(Ts) < 0 ? lo : hi) = Ts;
            }
            residual(0.5*(lo + hi));
        }
        const scalar Ts = hi;

        scalar dm = mv*wet[f]*dtFilm;
        scalar share = 1;                               // of the step until the face is dry
        if (dm >= m[f]) {share = m[f]/dm; dm = m[f];}
        m[f] -= dm;
        T[f] = m[f] > 0 ? Tm : 0;
        evaporated[f] = dm/dtFilm;
        vapour += dm*area[f];

        const scalar A = area[f]*wet[f]*share*dt;       // gas time
        fromWall += A*qw/dt;
        gas.mass[c] += dm*area[f]/timeScale_;
        gas.heat[c] += dm*area[f]/timeScale_*carrier.Hs(gid_, p, Ts) + A*(heatWall[f] - q);
        gas.heatCoeff[c] += A*hc;
        // Replace the drag of the bare wall by the drag of the film
        gas.momentum[c] += dm*area[f]/timeScale_*U[f] + A*(tauWall[f]*Ut[f] - drag[f]*(Ut[f] - U[f]));
        gas.momentumCoeff[c] += A*drag[f];
        if (m[f] <= 0) U[f] = Zero;
    }

    scalarField d(n);
    scalar after = 0, wetArea = 0, thickest = 0;
    forAll(m, f)
    {
        d[f] = m[f]/rho[f];
        after += m[f]*area[f];
        wetArea += m[f] > 0 ? area[f]*min(d[f]/minThickness_, scalar(1)) : 0;
        thickest = max(thickest, d[f]);
    }
    scatter(m, mass_); scatter(d, thickness_); scatter(U, U_); scatter(T, T_); scatter(evaporated, evaporationRate_);

    // --- Balance, film time
    scalarList step({before, after, landed, vapour, left, timeScale_*impinged_, timeScale_*splashed_, wetArea, fromWall});
    forAll(step, i) reduce(step[i], sumOp<scalar>());
    reduce(thickest, maxOp<scalar>());
    splashed_ = impinged_ = 0;
    const char* names[] = {"landed", "evaporated", "left", "impinged", "splashed"};
    scalarList total(5);
    for (label i = 0; i < 5; ++i)
    {
        total[i] = totals_.getOrDefault<scalar>(names[i], 0) + step[i + 2];
        totals_.set(names[i], total[i]);
    }
    Info<< "Wall film: mass [kg] " << step[1] << ", wet area [m2] " << step[7]
        << ", max thickness [m] " << thickest << ", sub-steps " << steps << nl
        << "    rates [kg/s] impinging " << step[5]/dtFilm << ", splashed " << step[6]/dtFilm
        << ", to film " << step[2]/dtFilm << ", evaporated " << step[3]/dtFilm
        << ", left at openings " << step[4]/dtFilm
        << ", heat from wall [W] " << step[8]
        << ", balance " << (step[1] - step[0] - step[2] + step[3] + step[4])/dtFilm << nl
        << "    totals [kg] impinged " << total[3] << ", splashed " << total[4] << ", to film " << total[0]
        << ", evaporated " << total[1] << ", left " << total[2] << endl;
}
}
