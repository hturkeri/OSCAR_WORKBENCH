// SPDX-License-Identifier: MIT
#pragma once

// A value that changes along something, in a panel (app/COMMANDS.md "Laws,
// Variable Offset and Section Surface"): a list of positions from 0 to 1,
// each with its value, and how the value runs between them; the model's
// `{"points": [{"at", "value"}], "between"}`. The list is "<prefix>_points"
// and the choice "<prefix>_between".

#include <functional>
#include <optional>

#include <QJsonObject>
#include <QVector>

#include "../framework/Command.hpp"

namespace mitcad::cmd {

// The list, two rows at least, and the choice, shown while `shown` holds.
QVector<InputDef> lawInputs(const QString& prefix, const QString& label, const QString& valueLabel, ValueKind kind,
                            const QString& defaultText, const QString& positionTip,
                            const std::function<bool(const CommandState&)>& shown);

// A new law's rows at the start and at the end (CommandDef::init).
void startLaw(CommandState& state, const QString& prefix);

// The law of the inputs, its rows in the order of their positions; none
// with `error` the failure naming the input to correct.
std::optional<QJsonObject> lawOf(const CommandState& state, const QString& prefix, Built& error);

// Sets the inputs from a law of `feature`.
void loadLaw(CommandState& state, const QString& prefix, const QJsonObject& law, const QJsonObject& feature,
             const CommandContext& context);

// Ruled Surface's laws: the width and the angle changing along the edges
// and the second strip. The inputs after its angle and after its corners.
bool ruledWidthChanges(const CommandState& state);
bool ruledAngleChanges(const CommandState& state);
QVector<InputDef> ruledWidthInputs();
QVector<InputDef> ruledAngleInputs(const std::function<bool(const CommandState&)>& angled);
QVector<InputDef> ruledSideInputs(const std::function<bool(const CommandState&)>& angled);
void startRuledLaws(CommandState& state);
// Adds them to the definition; false with `error` why not.
bool addRuledLaws(QJsonObject& definition, const CommandState& state, bool angled, Built& error);
void loadRuledLaws(const QJsonObject& feature, CommandState& state, const CommandContext& context);

} // namespace mitcad::cmd
