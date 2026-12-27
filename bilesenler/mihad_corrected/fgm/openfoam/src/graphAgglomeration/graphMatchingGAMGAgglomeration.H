/*---------------------------------------------------------------------------*\
  =========                 |
  \\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox
   \\    /   O peration     |
    \\  /    A nd           | OSCAR — libOSCARgraphAgglomeration
     \\/     M anipulation  |
-------------------------------------------------------------------------------
License
    GNU General Public License v3 (OpenFOAM ile aynı).

Class
    Foam::graphMatchingGAMGAgglomeration

Description
    GAMG için güç-bağlantılı, anizotropiye duyarlı graf eşleştirmeli birleştirici.

    Her geçişte:
      1. Bağlantı gücü  s_f = |a_f| / sqrt(D_i D_j)  (a_f: yüz katsayısı,
         asimetrikte max(|upper|,|lower|); D: düzeyin köşegeni, kaba düzeyde
         Galerkin köşegeni = dış bağlantılar + sınır/işlemci fazlası).
      2. Güçlü kenar:  s_f >= strongThreshold * max_k s_ik  (iki uçta da).
         Yüksek en-boy oranlı BL prizmalarında zayıf yanal bağlantılar elenir,
         birleştirme güçlü (duvar-normali) yön boyunca yapılır.
      3. Ağır-kenar eşleştirmesi: güçlü kenarlar s'ye göre azalan sırada (eşitlikte
         yüz sırası; deterministik) açgözlü eşlenir (en ağır eşlemenin 1/2-yaklaşığı).
      4. Eşleşmeyen hücre, en güçlü bağlı komşu kümeye (boyutu < maxClusterSize)
         katılır; yoksa tekil kalır.
      5. Kaba/ince oranı stallRatio'yu aşarsa (zayıf kabalaşma) geçiş eşiksiz
         (strongThreshold = 0) yinelenir.

    Geçişler düzeylere mergeLevels (sabit) ya da targetRatio (genel hücre
    sayısıyla, tüm işlemcilerde aynı karar) ile toplanır.

    İşlemci sınırı: birleştirme yalnız yerel iç yüzlerle yapılır; kaba işlemci
    arayüzleri GAMGAgglomeration::agglomerateLduAddressing tarafından iki tarafın
    kısıtlama adreslemesinden kurulur. Düzey sayısı ve birleştirme kararları
    global indirgenmiş sayılarla verildiğinden tüm işlemciler aynı hiyerarşi
    derinliğine sahip olur. processorAgglomerator ile birlikte kullanılabilir.

    Birleştirme ilk basınç matrisinden bir kez kurulur ve ağ nesnesi olarak
    önbelleğe alınır (algebraicPair ile aynı davranış).

Usage
    system/controlDict:
        libs (OSCARgraphAgglomeration);

    system/fvSolution:
        p
        {
            solver          GAMG;
            agglomerator    graphMatching;
            strongThreshold 0.2;     // isteğe bağlı (varsayılan 0.2)
            maxClusterSize  4;       // isteğe bağlı (varsayılan 4)
            mergeLevels     1;       // isteğe bağlı (varsayılan 1)
            targetRatio     0;       // >0 ise mergeLevels yerine (ör. 4)
            stallRatio      0.6;     // isteğe bağlı
            ...
        }

SourceFiles
    graphMatchingGAMGAgglomeration.C

\*---------------------------------------------------------------------------*/

#ifndef graphMatchingGAMGAgglomeration_H
#define graphMatchingGAMGAgglomeration_H

#include "GAMGAgglomeration.H"

// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

namespace Foam
{

class lduMatrix;

/*---------------------------------------------------------------------------*\
                Class graphMatchingGAMGAgglomeration Declaration
\*---------------------------------------------------------------------------*/

class graphMatchingGAMGAgglomeration
:
    public GAMGAgglomeration
{
    // Private data

        //- Güçlü kenar eşiği (0: tüm kenarlar)
        scalar strongThreshold_;

        //- Eşleşmeyen hücrenin katılabileceği en büyük küme boyutu
        label maxClusterSize_;

        //- Düzey başına sabit geçiş sayısı (targetRatio <= 0 iken)
        label mergeLevels_;

        //- Düzey başına hedef ince/kaba oranı (> 0 ise etkin)
        scalar targetRatio_;

        //- Zayıf kabalaşma eşiği (nCoarse > stallRatio*nFine)
        scalar stallRatio_;


    // Private Member Functions

        //- Tüm düzeyleri kur
        void agglomerate
        (
            const lduMesh& mesh,
            const scalarField& faceCoeffs,
            const scalarField& diag
        );

        //- No copy construct
        graphMatchingGAMGAgglomeration
        (
            const graphMatchingGAMGAgglomeration&
        ) = delete;

        //- No copy assignment
        void operator=(const graphMatchingGAMGAgglomeration&) = delete;


public:

    //- Runtime type information
    TypeName("graphMatching");


    // Constructors

        //- Construct given matrix and controls
        graphMatchingGAMGAgglomeration
        (
            const lduMatrix& matrix,
            const dictionary& controlDict
        );


    // Static Member Functions

        //- Tek geçiş: ince düzeyden kaba hücre eşlemesi
        static tmp<labelField> matchLevel
        (
            label& nCoarseCells,
            const lduAddressing& addr,
            const scalarField& faceCoeffs,
            const scalarField& diag,
            const scalar strongThreshold,
            const label maxClusterSize
        );
};


// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

} // End namespace Foam

// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

#endif

// ************************************************************************* //
