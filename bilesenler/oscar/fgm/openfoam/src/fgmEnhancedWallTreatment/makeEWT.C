// SPDX-License-Identifier: GPL-3.0-or-later
#include "turbulentFluidThermoModels.H"
#include "fgmEWTKEpsilon.H"
makeRASModel(fgmEWTKEpsilon);
#include "fgmEWTRealizableKEpsilon.H"
makeRASModel(fgmEWTRealizableKEpsilon);
