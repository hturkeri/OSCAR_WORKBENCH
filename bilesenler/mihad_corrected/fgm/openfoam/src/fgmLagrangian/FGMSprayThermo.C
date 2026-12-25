// SPDX-License-Identifier: GPL-3.0-or-later
#include "FGMSprayThermo.H"
namespace Foam
{
namespace
{
dictionary carrierWithMatchingGasConstant(const dictionary& input)
{
    dictionary output(input);
    const scalar ratio=input.get<scalar>("mechanismGasConstant")/constant::thermodynamic::RR;
    const wordList names(input.lookup("species"));
    for(const word& name : names)
    {
        dictionary& td=output.subDict(name).subDict("thermodynamics");
        for(const word& key : wordList({"highCpCoeffs","lowCpCoeffs"}))
        {
            FixedList<scalar,7> coeffs(td.lookup(key));
            for(scalar& a : coeffs) a*=ratio;
            td.set(key,coeffs);
        }
    }
    return output;
}
}
template<class Thermo>
FGMSprayModel<Thermo>::FGMSprayModel
(const fvMesh& mesh,FGMCombustion& reaction,volScalarField& ha,const dictionary& carrier)
: Thermo(mesh,reaction,ha), FGMCarrier(carrierWithMatchingGasConstant(carrier),mesh,"carrier"),
  reaction_(reaction), tableFields_(carrier.lookup("tableFields")),
  zWeights_(carrier.lookup("Zweights")), cWeights_(carrier.lookup("Cweights")),
  compatibleVapors_(carrier.lookup("compatibleVapors"))
{
    if(tableFields_.size()!=species().size() || zWeights_.size()!=species().size()
       || cWeights_.size()!=species().size())
        FatalErrorInFunction<<"Carrier field/weight counts differ"<<exit(FatalError);
    syncSpecies();
    // Match the formation-enthalpy reference actually used by the PDF table.
    scalarField hc(mesh.nCells(),Zero);
    forAll(Y(),i) hc+=Y()[i].primitiveField()*FGMCarrierMixture::Hc(i);
    if(gMax(mag(hc-reaction_.property("hc_J_kg").primitiveField()))>2.)
        FatalErrorInFunction<<"Carrier/PDF formation enthalpy mismatch"<<exit(FatalError);
}
template<class Thermo>
void FGMSprayModel<Thermo>::syncSpecies()
{
    forAll(Y(),i)
    {
        const auto& source=reaction_.property(tableFields_[i]);
        Y()[i].primitiveFieldRef()=source.primitiveField();
        forAll(Y()[i].boundaryField(),p)
            Y()[i].boundaryFieldRef()[p]==source.boundaryField()[p];
        Y()[i].writeOpt()=IOobject::NO_WRITE;
    }
}
template<class Thermo>
void FGMSprayModel<Thermo>::correct()
{
    Thermo::correct();
    syncSpecies();
}
template class FGMSprayModel<FGMThermo>;
template class FGMSprayModel<FGMRhoThermo>;
}
