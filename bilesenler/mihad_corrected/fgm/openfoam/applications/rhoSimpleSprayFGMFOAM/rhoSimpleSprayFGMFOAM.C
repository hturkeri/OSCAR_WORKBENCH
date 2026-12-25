// SPDX-License-Identifier: GPL-3.0-or-later
// simpleSprayFGMFOAM with rhoThermo density storage. The loop, the equations
// and every fix are the same source; FGM_RHO_THERMO selects the thermo class in
// createFields.H and the correctRho step in pEqn.H.
#define FGM_RHO_THERMO
#include "../simpleSprayFGMFOAM/simpleSprayFGMFOAM.C"
