// SPDX-License-Identifier: GPL-3.0-or-later
#include "fgmEmissions.H"
#include "addToRunTimeSelectionTable.H"
#include "convectionScheme.H"
#include "fvcDiv.H"
#include "fvcDdt.H"
#include "fvmDdt.H"
#include "fvmLaplacian.H"
#include "fvmSup.H"
#include "FGMProgressPdf.H"
#include "noxKinetics.H"
#include "steadyStateDdtScheme.H"
#include "inletOutletFvPatchField.H"
#include "SortableList.H"
namespace Foam
{
namespace
{
const scalar WNO = 30.0061, WNO2 = 46.0055, WHCN = 27.0253, WCO = 28.0101, WO2 = 31.9988, WH2O = 18.0153;
const scalar gasConstant = 8314.46;
const label limiterIterations = 20;

struct Species { const char* names[3]; scalar W; };
// Order of nox::State after T and M
const Species species[] =
{
    {{"O2"}, 31.9988}, {{"O"}, 15.9994}, {{"H"}, 1.00794}, {{"OH"}, 17.0073}, {{"H2"}, 2.01588},
    {{"H2O"}, 18.0153}, {{"CO"}, 28.0101}, {{"CO2"}, 44.0095}, {{"N2"}, 28.0134},
    {{"CH"}, 13.0186}, {{"CH2"}, 14.0266}, {{"CH2(S)", "CH2*", "CH2S"}, 14.0266},
    {{"CH3"}, 15.0345}, {{"CH4"}, 16.0425}, {{"HCCO"}, 41.0287}
};
const label nSpecies = 15;
}

const std::vector<scalar>& fgmEmissionTable::noLevels()
{
    static const std::vector<scalar> levels{0, 1e-5, 5e-5, 2e-4, 5e-4, 1.5e-3, 5e-3};
    return levels;
}

scalar fgmEmissionTable::Point::level(const label offset, const scalar Y) const
{
    const auto& L = noLevels();
    size_t k = 0;
    while (k + 2 < L.size() && Y > L[k+1]) ++k;
    const scalar t = min(max((Y - L[k])/(L[k+1] - L[k]), scalar(0)), scalar(1));
    return (1 - t)*(*this)(noFirst + nNoColumns*k + offset) + t*(*this)(noFirst + nNoColumns*(k + 1) + offset);
}

label fgmEmissionTable::bracket(const scalarField& axis, scalar x, scalar& t)
{
    x = min(max(x, axis.first()), axis.last());
    label low = 0, high = axis.size() - 1;
    while (high - low > 1) { const label mid = (low + high)/2; if (axis[mid] <= x) low = mid; else high = mid; }
    t = (x - axis[low])/(axis[low+1] - axis[low]);
    return low;
}

fgmEmissionTable::fgmEmissionTable(const fileName& path, const dictionary& routes, bool wantNO)
:
    n_(noFirst + (wantNO ? nNoColumns*label(noLevels().size()) : 0)), hasNO_(wantNO)
{
    // The ASCII table is read once and only the reduced columns are sent on
    if (Pstream::master()) build(path, routes, wantNO);
    label size = data_.size();
    for (auto& axis : axes_) Pstream::scatter(axis);
    Pstream::scatter(size);
    List<float> all(size);
    if (Pstream::master()) std::copy(data_.begin(), data_.end(), all.begin());
    Pstream::scatter(all);
    if (!Pstream::master()) data_.assign(all.begin(), all.end());
}

void fgmEmissionTable::build(const fileName& path, const dictionary& routes, bool wantNO)
{
    const FGMTable table(path);
    for (label a = 0; a < 4; ++a) axes_[a] = table.axis(a);
    const scalarField &Z = axes_[0], &G = axes_[1], &c = axes_[2], &eta = axes_[3];
    const label nZ = Z.size(), nG = G.size(), nC = c.size(), nE = eta.size();

    label index[nSpecies];
    for (label s = 0; s < nSpecies; ++s)
    {
        index[s] = -1;
        for (const char* name : species[s].names)
        {
            if (!name) continue;
            const string column = string("Y_") + name;
            forAll(table.names(), i) if (table.names()[i] == column) index[s] = i;
        }
    }
    const auto need = [&](label s)
    {
        if (index[s] < 0)
            FatalErrorInFunction << "The emission model needs " << species[s].names[0]
                << " in the FGM table" << exit(FatalError);
    };
    for (label s : {0, 3, 5, 6}) need(s);           // O2 OH H2O CO
    const nox::Routes on
    {
        routes.getOrDefault<bool>("thermal", true), routes.getOrDefault<bool>("prompt", true),
        routes.getOrDefault<bool>("n2o", true), routes.getOrDefault<bool>("nnh", true),
        routes.getOrDefault<bool>("reburn", true),
        routes.getOrDefault<word>("promptRate", "GRI211") == "GRI30"
    };
    if (wantNO)
    {
        for (label s : {1, 2, 8}) need(s);          // O H N2
        if (on.prompt && index[9] < 0 && index[10] < 0)
            WarningInFunction << "The table has neither CH nor CH2: no prompt NO" << endl;
    }
    const label iT = table.field("T_K"), iRho = table.field("rho_kg_m3"), iOmega = table.omegaCField(),
        iCu = table.field("C_u"), iCb = table.field("C_b"),
        iLambda = table.field("lambda_W_m_K"), iCp = table.field("cp_J_kg_K");

    // Unaveraged rates at the flamelet nodes, per unit mass where they are volumetric
    const label nL = wantNO ? noLevels().size() : 0, m = 6 + nNoColumns*nL;
    const label nState = nC*nE;
    std::vector<double> raw(size_t(nZ)*nState*m, 0);
    const auto look = [&](label f, label i, label k, label l)
    { return table.lookup(f, Z[i], 0, c[k], eta[l]); };
    // Radical rates of one Z, then replaced by yield*omega_C
    std::vector<double> prompt(nState), reburn(nState);
    const auto layer = [&](const label i)
    {
        std::vector<double> C(nC), omega(nC), D(nC), q0(nC), q1(nC);
        for (label l = 0; l < nE; ++l)
        {
            for (label k = 0; k < nC; ++k)
            {
                C[k] = look(iCu, i, 0, 0) + c[k]*(look(iCb, i, 0, 0) - look(iCu, i, 0, 0));
                omega[k] = k == 0 || k == nC - 1 ? 0 : max(look(iOmega, i, k, l), scalar(0));
                D[k] = look(iLambda, i, k, l)/look(iCp, i, k, l);
                q0[k] = prompt[k*nE + l]; q1[k] = reburn[k*nE + l];
            }
            const double* q[2] = {q0.data(), q1.data()};
            double yield[2];
            nox::layerYield(nC, C.data(), omega.data(), D.data(), 2, q, yield);
            for (label k = 0; k < nC; ++k)
            {
                double* r = &raw[(size_t(i)*nState + k*nE + l)*m];
                const scalar perMass = omega[k]/look(iRho, i, k, l);
                r[3] = yield[0]*perMass; r[4] = yield[1]*perMass;
                for (label q = 0; q < nL; ++q) r[6 + nNoColumns*q + noPrompt] *= r[3];
            }
        }
    };
    for (label i = 0; i < nZ; ++i)
    {
    for (label k = 0; k < nC; ++k) for (label l = 0; l < nE; ++l)
    {
        double* r = &raw[(size_t(i)*nState + k*nE + l)*m];
        const scalar T = look(iT, i, k, l), rho = look(iRho, i, k, l);
        scalar x[nSpecies];
        for (label s = 0; s < nSpecies; ++s)
            x[s] = index[s] < 0 ? 0 : rho*max(look(index[s], i, k, l), scalar(0))/species[s].W;
        if (index[9] < 0) x[9] = -1;

        // CO made while C grows: dY_CO/dC along the flamelet times omega_C
        const scalar span = look(iCb, i, 0, 0) - look(iCu, i, 0, 0);
        if (span > 1e-6 && k > 0 && k < nC - 1)
        {
            const scalar slope = (look(index[6], i, k + 1, l) - look(index[6], i, k - 1, l))/(c[k+1] - c[k-1])/span;
            r[0] = slope*look(iOmega, i, k, l)/rho;
        }
        // Return to the CO of the flamelet by CO + OH = CO2 + H
        // (GRI-Mech 3.0; reverse rate from the equilibrium constant)
        const scalar kf = nox::arrhenius(4.76e4, 1.228, 35.2, T);
        const scalar kr = kf/nox::arrhenius(1.44607e-7, 1.30675, -13198.5, T);
        r[1] = kf*x[3] + kr*x[2];
        r[2] = r[1]*max(look(index[6], i, k, l), scalar(0));
        if (!wantNO) continue;
        const nox::State s
        {
            T, table.referencePressure()/(gasConstant*T), x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7],
            x[8], x[9], x[10], x[11], x[12], x[13], x[14]
        };
        const nox::Radicals radical = nox::radicals(s, on);
        prompt[k*nE + l] = radical.prompt*WHCN; reburn[k*nE + l] = radical.reburn*rho*WHCN/WNO;
        for (label q = 0; q < nL; ++q)
        {
            const nox::Rates rate = nox::rates(s, rho*noLevels()[q]/WNO, on);
            double* no = r + 6 + nNoColumns*q;
            r[5] = rate.oxidation;
            no[noRate] = rate.NO*WNO/rho;
            no[noOxidation] = rate.yield*rate.oxidation*WNO/WHCN;
            no[noPrompt] = rate.yield*WNO/WHCN;             // times the prompt rate below
        }
    }
    if (wantNO) layer(i);
    }

    const label iColumn[] =
    {
        iCu, iCb, table.field("h_min_J_kg"), table.field("h_ad_J_kg"), table.field("h_max_J_kg"), iRho,
        -1, index[0], index[5], table.field("R_J_kg_K"), index[6]
    };
    const FGMProgressPdf pdf(Z);
    data_.resize(size_t(nZ)*nG*nState*n_);
    std::vector<double> mean(size_t(nState)*m);
    scalarList w(nZ);
    for (label i = 0; i < nZ; ++i) for (label j = 0; j < nG; ++j)
    {
        pdf.weights(Z[i], G[j], w.data());
        std::fill(mean.begin(), mean.end(), 0);
        for (label z = 0; z < nZ; ++z)
        {
            if (w[z] == 0) continue;
            const double* r = &raw[size_t(z)*nState*m];
            for (size_t q = 0; q < mean.size(); ++q) mean[q] += w[z]*r[q];
        }
        for (label k = 0; k < nC; ++k) for (label l = 0; l < nE; ++l)
        {
            float* out = &data_[(((size_t(i)*nG + j)*nC + k)*nE + l)*n_];
            const double* r = &mean[(size_t(k)*nE + l)*m];
            for (label q = 0; q <= YCO; ++q)
                if (iColumn[q] >= 0) out[q] = table.lookup(iColumn[q], Z[i], G[j], c[k], eta[l]);
            out[gamma] = table.lookup(iLambda, Z[i], G[j], c[k], eta[l])/table.lookup(iCp, Z[i], G[j], c[k], eta[l]);
            const scalar rho = out[density];
            out[coRate] = r[0]*rho; out[coBack] = r[1]; out[coBackY] = r[2];
            out[hcnRate] = r[3]*rho; out[hcnReburn] = r[4]; out[hcnLoss] = r[5];
            for (label q = 0; q < nL; ++q)
            {
                const double* no = r + 6 + nNoColumns*q;
                float* to = out + noFirst + nNoColumns*q;
                to[noRate] = no[noRate]*rho; to[noOxidation] = no[noOxidation]; to[noPrompt] = no[noPrompt]*rho;
            }
        }
    }
}

fgmEmissionTable::Point fgmEmissionTable::at(scalar Z, scalar variance, scalar C, scalar h) const
{
    // Same coordinates as FGMTable::coordinates()
    Z = min(max(Z, scalar(0)), scalar(1));
    const scalar room = Z*(1 - Z);
    const scalar g = room > 1e-14 ? min(max(variance, scalar(0)), room)/room : 0;
    label left[4]; scalar t[4];
    left[0] = bracket(axes_[0], Z, t[0]);
    left[1] = bracket(axes_[1], g, t[1]);
    Point p;
    const auto place = [&]()
    {
        for (label corner = 0; corner < 16; ++corner)
        {
            size_t node = 0; scalar w = 1;
            for (label a = 0; a < 4; ++a)
            {
                const label b = (corner >> a) & 1;
                node = node*axes_[a].size() + left[a] + b;
                w *= b ? t[a] : 1 - t[a];
            }
            p.row_[corner] = &data_[node*n_];
            p.w_[corner] = w;
        }
    };
    left[2] = bracket(axes_[2], 0, t[2]);
    left[3] = bracket(axes_[3], 0, t[3]);
    place();
    const scalar u = p(cU), b = p(cB);
    left[2] = bracket(axes_[2], b > u ? (C - u)/(b - u) : 0, t[2]);
    place();
    const scalar ad = p(hAd), span = h < ad ? ad - p(hMin) : p(hMax) - ad;
    left[3] = bracket(axes_[3], span > 1e-6 ? (h - ad)/span : 0, t[3]);
    place();
    return p;
}

namespace functionObjects
{
defineTypeNameAndDebug(fgmEmissions, 0);
addToRunTimeSelectionTable(functionObject, fgmEmissions, dictionary);

fgmEmissions::fgmEmissions(const word& name, const Time& runTime, const dictionary& dict)
:
    fvMeshFunctionObject(name, runTime, dict),
    writeFile(mesh_, name, typeName, dict)
{
    read(dict);
}

bool fgmEmissions::read(const dictionary& dict)
{
    if (!fvMeshFunctionObject::read(dict) || !writeFile::read(dict)) return false;
    NO_ = dict.getOrDefault<bool>("NO", true);
    CO_ = dict.getOrDefault<bool>("CO", true);
    routes_ = dict.subOrEmptyDict("routes");
    inlets_ = dict.subOrEmptyDict("inlets");
    convection_ = dict.getOrDefault<string>("convection", "Gauss limitedLinear 1");
    maxIter_ = dict.getOrDefault<label>("maxIter", 200);
    tolerance_ = dict.getOrDefault<scalar>("tolerance", 1e-5);
    solver_.clear();
    solver_.add("solver", word("PBiCGStab"));
    solver_.add("preconditioner", word("DILU"));
    solver_.add("tolerance", 1e-14);
    solver_.add("relTol", 1e-3);
    dictionary options;
    if (mesh_.foundObject<IOdictionary>("fgmProperties")) options = mesh_.lookupObject<IOdictionary>("fgmProperties");
    Sct_ = dict.getOrDefault<scalar>("Sct", options.getOrDefault<scalar>("Sct", 0.7));
    tablePath_ = dict.getOrDefault<fileName>("table", options.getOrDefault<fileName>("table", "constant/fgmTable"));
    if (!tablePath_.isAbsolute()) tablePath_ = time_.globalPath()/tablePath_;
    table_.clear();                                  // read at the first execution
    return true;
}

const volScalarField& fgmEmissions::field(const word& name) const
{
    if (!mesh_.foundObject<volScalarField>(name))
        FatalErrorInFunction << "fgmEmissions needs the field " << name << " of an FGM solver in region "
            << mesh_.name() << exit(FatalError);
    return mesh_.lookupObject<volScalarField>(name);
}

volScalarField* fgmEmissions::newField(const word& name) const
{
    if (auto* old = mesh_.getObjectPtr<volScalarField>(name)) return old;
    const volScalarField& Z = field("Zmean");
    wordList types(Z.boundaryField().types());
    forAll(types, p)
    {
        if (Z.boundaryField()[p].coupled() || polyPatch::constraintType(mesh_.boundaryMesh()[p].type())) continue;
        types[p] = isA<inletOutletFvPatchField<scalar>>(Z.boundaryField()[p]) ? "inletOutlet"
          : Z.boundaryField()[p].fixesValue() ? "fixedValue" : "zeroGradient";
    }
    IOobject io(name, time_.timeName(), mesh_, IOobject::NO_READ, IOobject::AUTO_WRITE);
    auto* result = new volScalarField(io, mesh_, dimensionedScalar(dimless, 0), types);
    regIOobject::store(result);
    IOobject saved(name, time_.timeName(), mesh_, IOobject::MUST_READ, IOobject::NO_WRITE, false);
    if (saved.typeHeaderOk<volScalarField>(true))
    {
        const volScalarField old(saved, mesh_);
        result->primitiveFieldRef() = old.primitiveField();
        result->correctBoundaryConditions();
    }
    return result;
}

void fgmEmissions::setInlets(volScalarField& Y, const word& name, const label tableColumn) const
{
    label start = mesh_.nCells();
    forAll(Y.boundaryField(), p)
    {
        fvPatchScalarField& Yp = Y.boundaryFieldRef()[p];
        scalarField value(Yp.size(), Zero);
        if (tableColumn >= 0) forAll(value, i) value[i] = point_[start + i](tableColumn);
        const word& patch = mesh_.boundary()[p].name();
        if (inlets_.found(patch))
            value = inlets_.subDict(patch).getOrDefault<scalar>(name, tableColumn >= 0 ? gAverage(value) : 0);
        if (isA<inletOutletFvPatchField<scalar>>(Yp))
            refCast<inletOutletFvPatchField<scalar>>(Yp).refValue() = value;
        else if (Yp.type() == "fixedValue") Yp == value;
        start += Yp.size();
    }
    Y.correctBoundaryConditions();
}

tmp<volScalarField> fgmEmissions::tableField(const word& name, const dimensionSet& dims, const label column) const
{
    tmp<volScalarField> tf
    (
        new volScalarField
        (
            IOobject(name, time_.timeName(), mesh_, IOobject::NO_READ, IOobject::NO_WRITE, false),
            mesh_, dimensionedScalar(dims, 0)
        )
    );
    volScalarField& f = tf.ref();
    label point = 0;
    forAll(f, i) f.primitiveFieldRef()[i] = point_[point++](column);
    forAll(f.boundaryField(), p)
        forAll(f.boundaryField()[p], i) f.boundaryFieldRef()[p][i] = point_[point++](column);
    return tf;
}

tmp<fvScalarMatrix> fgmEmissions::transport
(
    volScalarField& Y, const volScalarField& D, const volScalarField& error
) const
{
    const volScalarField& rho = field("rho");
    const surfaceScalarField& phi = mesh_.lookupObject<surfaceScalarField>("phi");
    ITstream stream("convection", ITstream::parse(convection_));
    return
        fvm::ddt(rho, Y)
      + fv::convectionScheme<scalar>::New(mesh_, phi, stream)().fvmDiv(phi, Y)
      - fvm::laplacian(D, Y)
        // Imbalance of the flow solution must not make or destroy species
      - fvm::Sp(error, Y);
}

void fgmEmissions::solve(fvScalarMatrix& eqn) const
{
    // Only the summary of all iterations is printed
    const int level = SolverPerformance<scalar>::debug;
    SolverPerformance<scalar>::debug = 0;
    eqn.solve(solver_);
    SolverPerformance<scalar>::debug = level;
}

tmp<scalarField> fgmEmissions::progressShare() const
{
    // Options of the progress source (PDF of c, mixing limit) act on the rates tied to omega_C as well
    tmp<scalarField> tshare(new scalarField(mesh_.nCells(), 1));
    const auto* used = mesh_.findObject<volScalarField>("FGM_omegaCUsed");
    const auto* omega = mesh_.findObject<volScalarField>("fgm_omega_C_kg_m3_s");
    if (used && omega)
    {
        scalarField& share = tshare.ref();
        forAll(share, i)
            if ((*omega)[i] > 1e-6) share[i] = min(max((*used)[i]/(*omega)[i], scalar(0)), scalar(1));
    }
    return tshare;
}

void fgmEmissions::solveNO(const volScalarField& D, const volScalarField& error)
{
    volScalarField &NO = *YNO_, &HCN = *YHCN_;
    setInlets(NO, "NO", -1);
    setInlets(HCN, "HCN", -1);
    const tmp<scalarField> tshare(progressShare());
    const scalarField& share = tshare();
    const scalarField& rho = field("rho").primitiveField();
    const scalarField& V = mesh_.V();
    const bool steady = word(mesh_.ddtScheme("default")) == "steadyState";
    label iter = 0;
    scalar change = 0;
    autoPtr<fvScalarMatrix> flowHCN, flowNO;
    do
    {
        // The limiter of the convection scheme is frozen after a few iterations:
        // it would otherwise switch on and off for ever
        if (iter < limiterIterations)
        {
            flowHCN.reset(transport(HCN, D, error).ptr());
            flowNO.reset(transport(NO, D, error).ptr());
        }
        const scalarField before(NO.primitiveField());
        {
            fvScalarMatrix chemistry(HCN, dimMass/dimTime);
            forAll(rho, i)
            {
                const auto& p = point_[i];
                chemistry.diag()[i] = -V[i]*rho[i]*p(fgmEmissionTable::hcnLoss);
                chemistry.source()[i] = -V[i]
                   *share[i]*(p(fgmEmissionTable::hcnRate) + rho[i]*p(fgmEmissionTable::hcnReburn)*NO[i]);
            }
            fvScalarMatrix eqn(*flowHCN == chemistry);
            solve(eqn);
            HCN.max(0);
        }
        {
            fvScalarMatrix chemistry(NO, dimMass/dimTime);
            forAll(rho, i)
            {
                const auto& p = point_[i];
                const scalar lost = rho[i]*p(fgmEmissionTable::hcnReburn)*WNO/WHCN;
                const auto rate = [&](scalar Y)
                {
                    return p.level(fgmEmissionTable::noRate, Y) + rho[i]*p.level(fgmEmissionTable::noOxidation, Y)*HCN[i]
                      + share[i]*(p.level(fgmEmissionTable::noPrompt, Y) - lost*Y);
                };
                const scalar r = rate(NO[i]), d = 1e-2*NO[i] + 1e-8;
                // Newton step where the rate falls with NO, explicit where it does not
                const scalar slope = min((rate(NO[i] + d) - r)/d, scalar(0));
                chemistry.diag()[i] = V[i]*slope;
                chemistry.source()[i] = -V[i]*(r - slope*NO[i]);
            }
            fvScalarMatrix eqn(*flowNO == chemistry);
            solve(eqn);
            NO.max(0);
        }
        change = gMax(mag(NO.primitiveField() - before))/max(gMax(NO.primitiveField()), scalar(1e-12));
    } while (steady && ++iter < maxIter_ && change > tolerance_);
    if (steady)
        Info << "    NO: " << iter << " iterations, last change " << change
            << (change > tolerance_ ? " (NOT CONVERGED)" : "") << nl;
}

void fgmEmissions::solveCO(const volScalarField& D, const volScalarField& error)
{
    volScalarField& CO = *YCO_;
    setInlets(CO, "CO", fgmEmissionTable::YCO);
    const scalarField& rho = field("rho").primitiveField();
    const scalarField& V = mesh_.V();
    const bool steady = word(mesh_.ddtScheme("default")) == "steadyState";
    const tmp<scalarField> tshare(progressShare());
    const scalarField& share = tshare();
    label iter = 0;
    scalar change = 0;
    autoPtr<fvScalarMatrix> flow;
    do
    {
        if (iter < limiterIterations) flow.reset(transport(CO, D, error).ptr());
        const scalarField before(CO.primitiveField());
        fvScalarMatrix chemistry(CO, dimMass/dimTime);
        forAll(rho, i)
        {
            const auto& p = point_[i];
            const scalar made = share[i]*p(fgmEmissionTable::coRate);
            const scalar back = p(fgmEmissionTable::coBack);
            // CO used up along the flamelet is taken in proportion to the CO present
            const scalar table = max(p(fgmEmissionTable::YCO), scalar(1e-10));
            const scalar loss = rho[i]*back + max(-made, scalar(0))/table;
            chemistry.diag()[i] = -V[i]*loss;
            chemistry.source()[i] = -V[i]*(max(made, scalar(0)) + rho[i]*p(fgmEmissionTable::coBackY));
        }
        fvScalarMatrix eqn(*flow == chemistry);
        solve(eqn);
        CO.max(0);
        change = gMax(mag(CO.primitiveField() - before))/max(gMax(CO.primitiveField()), scalar(1e-12));
    } while (steady && ++iter < maxIter_ && change > tolerance_);
    if (steady)
        Info << "    CO: " << iter << " iterations, last change " << change
            << (change > tolerance_ ? " (NOT CONVERGED)" : "") << nl;
}

bool fgmEmissions::execute()
{
    if (!table_)
    {
        Info << type() << ' ' << name() << ": reading " << tablePath_ << endl;
        table_.reset(new fgmEmissionTable(tablePath_, routes_, NO_));
        if (NO_) { YNO_ = newField("YNO_emis"); YHCN_ = newField("YHCN_emis"); }
        if (CO_) YCO_ = newField("YCO_emis");
    }
    const volScalarField &Z = field("Zmean"), &var = field("Zvar"), &C = field("C"), &ha = field("ha");
    point_.clear();
    forAll(Z, i) point_.push_back(table_->at(Z[i], var[i], C[i], ha[i]));
    forAll(Z.boundaryField(), p) forAll(Z.boundaryField()[p], i)
        point_.push_back
        (
            table_->at(Z.boundaryField()[p][i], var.boundaryField()[p][i], C.boundaryField()[p][i], ha.boundaryField()[p][i])
        );
    const volScalarField& rho = field("rho");
    const surfaceScalarField& phi = mesh_.lookupObject<surfaceScalarField>("phi");
    const volScalarField D("DYemis", tableField("gammaEmis", dimDynamicViscosity, fgmEmissionTable::gamma) + rho*field("nut")/Sct_);
    volScalarField error("massErrorEmis", fvc::ddt(rho) + fvc::div(phi));
    // Evaporated fuel is a true mass source: it dilutes, it is not an error
    if (const auto* evaporated = mesh_.findObject<volScalarField>("massSource"))
        error.primitiveFieldRef() -= evaporated->primitiveField();
    else if (const auto* evaporated = mesh_.findObject<volScalarField::Internal>("massSource"))
        error.primitiveFieldRef() -= evaporated->field();
    Info << type() << ' ' << name() << ':' << nl;
    if (NO_) solveNO(D, error);
    if (CO_) solveCO(D, error);
    report();
    point_.clear(); point_.shrink_to_fit();
    return true;
}

void fgmEmissions::report()
{
    const surfaceScalarField& phi = mesh_.lookupObject<surfaceScalarField>("phi");
    const volScalarField& Z = field("Zmean");
    // Fuel fed: with the gas through the boundary and from the spray
    scalar fuel = 0;
    forAll(phi.boundaryField(), p)
        if (!phi.boundaryField()[p].coupled())
            fuel -= sum(min(phi.boundaryField()[p], scalar(0))*Z.boundaryField()[p]);
    if (const auto* spray = mesh_.findObject<volScalarField>("ZSource"))
        fuel += sum(spray->primitiveField()*mesh_.V());
    else if (const auto* spray = mesh_.findObject<volScalarField::Internal>("ZSource"))
        fuel += sum(spray->field()*mesh_.V());
    reduce(fuel, sumOp<scalar>());

    if (Pstream::master() && !writtenHeader_)
    {
        writeHeader(file(), "Emissions. EINOx as NO2. ppm: dry, 15 % O2");
        writeCommented(file(), "Time");
        for (const char* column : {"patch", "flow[kg/s]", "fuel[kg/s]", "EINOx[g/kg]", "EICO[g/kg]", "NO[ppm]", "CO[ppm]", "O2dry[%]"})
            writeTabbed(file(), column);
        file() << endl;
        writtenHeader_ = true;
    }
    label start = mesh_.nCells();
    forAll(phi.boundaryField(), p)
    {
        const scalarField& f = phi.boundaryField()[p];
        const label first = start;
        start += f.size();
        if (phi.boundaryField()[p].coupled() || polyPatch::constraintType(mesh_.boundaryMesh()[p].type())) continue;
        scalarList s(7, Zero);      // out, net, NO, CO [kg/s]; O2, H2O, all [kmol/s]
        forAll(f, i)
        {
            const auto& q = point_[first + i];
            s[0] += max(f[i], scalar(0)); s[1] += f[i];
            if (NO_) s[2] += f[i]*YNO_->boundaryField()[p][i];
            if (CO_) s[3] += f[i]*YCO_->boundaryField()[p][i];
            s[4] += f[i]*q(fgmEmissionTable::YO2)/WO2;
            s[5] += f[i]*q(fgmEmissionTable::YH2O)/WH2O;
            s[6] += f[i]*q(fgmEmissionTable::R)/gasConstant;
        }
        for (scalar& x : s) reduce(x, sumOp<scalar>());
        if (s[1] <= 1e-6*s[0] || s[0] <= SMALL) continue;          // not an outlet
        const scalar dry = max(s[6] - s[5], SMALL), O2 = s[4]/dry;
        const scalar to15 = O2 < 0.2085 ? (0.2095 - 0.15)/(0.2095 - O2) : 0;
        const scalar EINOx = fuel > SMALL ? 1e3*s[2]*WNO2/WNO/fuel : 0, EICO = fuel > SMALL ? 1e3*s[3]/fuel : 0;
        const scalar ppmNO = 1e6*s[2]/WNO/dry*to15, ppmCO = 1e6*s[3]/WCO/dry*to15;
        Info << "    outlet " << mesh_.boundary()[p].name() << ": EINOx " << EINOx << " g/kg, EICO " << EICO
            << " g/kg, NO " << ppmNO << " ppm, CO " << ppmCO << " ppm (dry, 15 % O2)" << nl;
        if (Pstream::master())
        {
            writeCurrentTime(file());
            file() << tab << mesh_.boundary()[p].name();
            for (scalar x : {s[1], fuel, EINOx, EICO, ppmNO, ppmCO, 100*O2}) file() << tab << x;
            file() << endl;
        }
    }
    Info << endl;
}

bool fgmEmissions::write()
{
    if (YNO_) { YNO_->write(); YHCN_->write(); }
    if (YCO_) YCO_->write();
    return true;
}
}
}
