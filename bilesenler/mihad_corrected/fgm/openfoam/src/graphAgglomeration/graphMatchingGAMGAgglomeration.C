/*---------------------------------------------------------------------------*\
  =========                 |
  \\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox
   \\    /   O peration     |
    \\  /    A nd           | OSCAR — libOSCARgraphAgglomeration
     \\/     M anipulation  |
-------------------------------------------------------------------------------
License
    GNU General Public License v3 (OpenFOAM ile aynı).

\*---------------------------------------------------------------------------*/

#include "graphMatchingGAMGAgglomeration.H"
#include "oscar_case_lduMatrix.H"
#include "lduAddressing.H"
#include "addToRunTimeSelectionTable.H"
#include "DynamicList.H"

#include <algorithm>
#include <cmath>

// * * * * * * * * * * * * * * Static Data Members * * * * * * * * * * * * * //

namespace Foam
{
    defineTypeNameAndDebug(graphMatchingGAMGAgglomeration, 0);

    addToRunTimeSelectionTable
    (
        GAMGAgglomeration,
        graphMatchingGAMGAgglomeration,
        lduMatrix
    );
}


// * * * * * * * * * * * * * Static Member Functions * * * * * * * * * * * * //

Foam::tmp<Foam::labelField>
Foam::graphMatchingGAMGAgglomeration::matchLevel
(
    label& nCoarseCells,
    const lduAddressing& addr,
    const scalarField& faceCoeffs,
    const scalarField& diag,
    const scalar strongThreshold,
    const label maxClusterSize
)
{
    const label nFineCells = addr.size();
    const labelUList& lower = addr.lowerAddr();
    const labelUList& upper = addr.upperAddr();
    const label nFaces = lower.size();

    // 1. Bağlantı gücü ve hücre başına en büyük güç
    scalarField s(nFaces);
    scalarField smax(nFineCells, Zero);

    for (label facei = 0; facei < nFaces; ++facei)
    {
        const label l = lower[facei];
        const label u = upper[facei];
        const scalar dd = max(diag[l]*diag[u], VSMALL);
        const scalar sf = mag(faceCoeffs[facei])/std::sqrt(dd);
        s[facei] = sf;
        if (sf > smax[l]) smax[l] = sf;
        if (sf > smax[u]) smax[u] = sf;
    }

    // 2. Güçlü kenarlar
    DynamicList<label> strong(nFaces);
    for (label facei = 0; facei < nFaces; ++facei)
    {
        const scalar sf = s[facei];
        if
        (
            sf > 0
         && sf >= strongThreshold*smax[lower[facei]]
         && sf >= strongThreshold*smax[upper[facei]]
        )
        {
            strong.append(facei);
        }
    }

    // 3. Güce göre azalan sıralama (eşitlikte yüz sırası korunur)
    std::stable_sort
    (
        strong.begin(),
        strong.end(),
        [&s](const label a, const label b) { return s[a] > s[b]; }
    );

    tmp<labelField> tcoarseCellMap(new labelField(nFineCells, -1));
    labelField& coarseCellMap = tcoarseCellMap.ref();

    DynamicList<label> clusterSize(nFineCells/2 + 1);
    nCoarseCells = 0;

    for (const label facei : strong)
    {
        const label l = lower[facei];
        const label u = upper[facei];

        if (coarseCellMap[l] < 0 && coarseCellMap[u] < 0)
        {
            coarseCellMap[l] = nCoarseCells;
            coarseCellMap[u] = nCoarseCells;
            clusterSize.append(2);
            ++nCoarseCells;
        }
    }

    // 4. Eşleşmeyen hücreler: en güçlü bağlı komşu kümeye (boyut sınırlı)
    const labelUList& ownStart = addr.ownerStartAddr();
    const labelUList& losort = addr.losortAddr();
    const labelUList& losortStart = addr.losortStartAddr();

    for (label celli = 0; celli < nFineCells; ++celli)
    {
        if (coarseCellMap[celli] >= 0)
        {
            continue;
        }

        label bestCluster = -1;
        scalar bestS = -GREAT;

        // Hücrenin alt (lower) olduğu yüzler: komşu = upper
        for (label fi = ownStart[celli]; fi < ownStart[celli+1]; ++fi)
        {
            const label nbrCluster = coarseCellMap[upper[fi]];
            if
            (
                nbrCluster >= 0
             && clusterSize[nbrCluster] < maxClusterSize
             && s[fi] > bestS
            )
            {
                bestS = s[fi];
                bestCluster = nbrCluster;
            }
        }

        // Hücrenin üst (upper) olduğu yüzler: komşu = lower
        for (label k = losortStart[celli]; k < losortStart[celli+1]; ++k)
        {
            const label fi = losort[k];
            const label nbrCluster = coarseCellMap[lower[fi]];
            if
            (
                nbrCluster >= 0
             && clusterSize[nbrCluster] < maxClusterSize
             && s[fi] > bestS
            )
            {
                bestS = s[fi];
                bestCluster = nbrCluster;
            }
        }

        if (bestCluster >= 0)
        {
            coarseCellMap[celli] = bestCluster;
            ++clusterSize[bestCluster];
        }
        else
        {
            coarseCellMap[celli] = nCoarseCells;
            clusterSize.append(1);
            ++nCoarseCells;
        }
    }

    return tcoarseCellMap;
}


// * * * * * * * * * * * * Private Member Functions  * * * * * * * * * * * * //

void Foam::graphMatchingGAMGAgglomeration::agglomerate
(
    const lduMesh& mesh,
    const scalarField& faceCoeffs,
    const scalarField& diag
)
{
    // Düzey alanları: yüz katsayı büyüklüğü ve köşegen fazlası
    // (köşegen - iç bağlantılar toplamı = sınır + işlemci arayüzü katkısı).
    // Kaba köşegen = dış kaba bağlantılar + toplanmış fazla (Galerkin, sabit P).
    scalarField a(mag(faceCoeffs));
    scalarField excess(diag);
    {
        const lduAddressing& addr0 = mesh.lduAddr();
        const labelUList& l0 = addr0.lowerAddr();
        const labelUList& u0 = addr0.upperAddr();
        forAll(a, facei)
        {
            excess[l0[facei]] -= a[facei];
            excess[u0[facei]] -= a[facei];
        }
    }

    label nCreatedLevels = 0;
    label nPasses = 0;
    bool levelOpen = false;
    label nLevelStartGlobal = 0;

    while (nCreatedLevels < maxLevels_ - 1)
    {
        const lduAddressing& addr = meshLevel(nCreatedLevels).lduAddr();
        const label nFine = addr.size();
        const labelUList& lower = addr.lowerAddr();
        const labelUList& upper = addr.upperAddr();

        // Bu düzeyin köşegeni
        scalarField d(excess);
        forAll(a, facei)
        {
            d[lower[facei]] += a[facei];
            d[upper[facei]] += a[facei];
        }
        forAll(d, celli)
        {
            d[celli] = max(d[celli], VSMALL);
        }

        label nCoarse = -1;
        tmp<labelField> tmap = matchLevel
        (
            nCoarse, addr, a, d, strongThreshold_, maxClusterSize_
        );

        if (strongThreshold_ > 0 && nCoarse > stallRatio_*nFine)
        {
            tmap = matchLevel(nCoarse, addr, a, d, 0, maxClusterSize_);
        }

        if (!continueAgglomerating(tmap().size(), nCoarse))
        {
            break;
        }

        const label nFineGlobal = returnReduce(nFine, sumOp<label>());

        nCells_[nCreatedLevels] = nCoarse;
        restrictAddressing_.set(nCreatedLevels, tmap);

        agglomerateLduAddressing(nCreatedLevels);

        // Katsayı ve fazla alanlarını kaba düzeye taşı
        scalarField ca(meshLevels_[nCreatedLevels].upperAddr().size(), Zero);
        restrictFaceField(ca, a, nCreatedLevels);

        scalarField cexcess(nCoarse, Zero);
        restrictField(cexcess, excess, nCreatedLevels, false);

        // Düzey kararı (global sayılarla; tüm işlemcilerde aynı)
        bool combine = false;
        if (levelOpen)
        {
            if (targetRatio_ > 0)
            {
                combine = (nLevelStartGlobal < targetRatio_*nFineGlobal);
            }
            else
            {
                combine = (nPasses % mergeLevels_) != 0;
            }
        }

        if (combine)
        {
            combineLevels(nCreatedLevels);
        }
        else
        {
            ++nCreatedLevels;
            levelOpen = true;
            nLevelStartGlobal = nFineGlobal;
        }

        a.transfer(ca);
        excess.transfer(cexcess);
        ++nPasses;
    }

    compactLevels(nCreatedLevels);
}


// * * * * * * * * * * * * * * * * Constructors  * * * * * * * * * * * * * * //

Foam::graphMatchingGAMGAgglomeration::graphMatchingGAMGAgglomeration
(
    const lduMatrix& matrix,
    const dictionary& controlDict
)
:
    GAMGAgglomeration(matrix.mesh(), controlDict),
    strongThreshold_
    (
        controlDict.getOrDefault<scalar>("strongThreshold", 0.2)
    ),
    maxClusterSize_
    (
        max(2, controlDict.getOrDefault<label>("maxClusterSize", 4))
    ),
    mergeLevels_
    (
        max(1, controlDict.getOrDefault<label>("mergeLevels", 1))
    ),
    targetRatio_(controlDict.getOrDefault<scalar>("targetRatio", 0)),
    stallRatio_(controlDict.getOrDefault<scalar>("stallRatio", 0.6))
{
    const lduMesh& mesh = matrix.mesh();

    if (debug)
    {
        Info<< "graphMatchingGAMGAgglomeration: strongThreshold "
            << strongThreshold_ << " maxClusterSize " << maxClusterSize_
            << " mergeLevels " << mergeLevels_
            << " targetRatio " << targetRatio_
            << " stallRatio " << stallRatio_ << endl;
    }

    if (matrix.hasLower())
    {
        agglomerate
        (
            mesh,
            max(mag(matrix.upper()), mag(matrix.lower())),
            mag(matrix.diag())
        );
    }
    else
    {
        agglomerate(mesh, mag(matrix.upper()), mag(matrix.diag()));
    }
}


// ************************************************************************* //
