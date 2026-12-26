// SPDX-License-Identifier: GPL-3.0-or-later
// Non-gray P1 radiation: one P1 equation per gas of the Smith (1982) WSGG
// model. Usage and validation: README.md.
#ifndef wsggP1_H
#define wsggP1_H
#include "radiationModel.H"
#include "volFields.H"
#include "wsggWeights.H"
namespace Foam
{
namespace radiation
{
class wsggP1 : public radiationModel
{
    //- Total incident radiation [W/m2]. Its patch types configure all gases.
    volScalarField G_;
    //- Wall radiative heat flux [W/m2]
    volScalarField qr_;
    //- Emission-weighted (Planck mean) absorption coefficient [1/m]
    volScalarField a_;
    //- pH2O/pCO2
    volScalarField ratio_;
    PtrList<volScalarField> gasG_, gasA_, gasWeight_;
    //- Absorption floor of every gas [1/m]. P1 is singular at zero.
    scalar minAbsorption_;
    //- soot_: add the soot of fgmSoot to the absorption
    bool report_, soot_, solved_;

    void readCoeffs();
    void makeGases();
    //- Mole fraction from the FGM table fields or from the species of the thermo
    tmp<volScalarField> moleFraction(const word& name, const scalar W) const;
    void updateGases();
    void updateWalls(const label gas, const volScalarField& gamma);
    //- Sources may be requested before the first correct()
    void ensureSolved() const;

    wsggP1(const wsggP1&) = delete;
    void operator=(const wsggP1&) = delete;

public:
    TypeName("wsggP1");
    wsggP1(const volScalarField& T);
    wsggP1(const dictionary& dict, const volScalarField& T);
    virtual ~wsggP1() = default;

    void calculate();
    bool read();
    virtual tmp<volScalarField> Rp() const;
    virtual tmp<volScalarField::Internal> Ru() const;
    label nBands() const { return 1; }
};
}
}
#endif
