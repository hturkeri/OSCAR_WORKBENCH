// SPDX-License-Identifier: GPL-3.0-or-later
// Register the same two-layer closures for ordinary incompressible solvers.
#include "turbulentTransportModels.H"
#include "fgmEWTKEpsilon.H"
#include "fgmEWTRealizableKEpsilon.H"
makeRASModel(fgmEWTKEpsilon);
makeRASModel(fgmEWTRealizableKEpsilon);
