// SPDX-License-Identifier: MIT
#pragma once

// Boundary Surface's Network continuing the faces beside its outer curves
// (app/COMMANDS.md "Networks and lofts that continue the faces beside
// them"): the first and the last curve of each way, of a network with
// crossing curves, have a continuity each (G0, G1 or G2) and the face beside
// an edge between two faces. The inputs are "<way>_<end>_continuity" and
// "<way>_<end>_face", with way "u" or "v" and end "first" or "last". Read by
// the unit test network_borders.

#include <QJsonArray>
#include <QJsonObject>
#include <QVector>

#include "../framework/Command.hpp"

namespace mitcad::cmd {

// The continuity and the face beside of the four outer curves, each shown
// while the network has crossing curves and has that curve.
QVector<InputDef> networkBorderInputs();

// Adds the chosen continuities and faces to the network's entries "u" and
// "v" of `def`, one entry for each pick, in pick order. False with `result`
// the failure naming the input to correct.
bool addNetworkBorders(QJsonObject& def, const CommandState& state, Built& result);

// Sets the inputs from a network's definition; its faces beside as items of
// the entry's body.
void loadNetworkBorders(const QJsonObject& feature, CommandState& state);

// The network's curves of one way without the continuity and the face beside
// of the first and the last, which the panel shows in inputs of their own;
// the curves between them keep theirs, which the panel does not show.
QJsonArray withoutNetworkBorders(const QJsonArray& curves);

} // namespace mitcad::cmd
