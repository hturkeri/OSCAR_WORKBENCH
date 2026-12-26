// SPDX-License-Identifier: GPL-3.0-or-later
// Adds madabhushiBreakup and madabhushiDrag to the spray cloud. Loaded with
// libs ("libmadabhushiBreakup") in system/controlDict.
#include "basicSprayCloud.H"
#include "MadabhushiBreakup.H"
#include "MadabhushiDragForce.H"

makeCloudFunctionObjectType(MadabhushiBreakup, basicSprayCloud);
makeParticleForceModelType(MadabhushiDragForce, basicSprayCloud);
