// SPDX-License-Identifier: MIT
// Deform Body (the SURFACE tab's MODIFY group; commands.md "Face Blend and
// Deform Body", app/COMMANDS.md the same): a surface or solid body with
// points pulled, or bent, twisted, tapered or stretched along an axis;
// boxes of it may be kept as they are.
#include <array>
#include <cmath>
#include <cstddef>
#include <optional>

#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QString>

#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>

#include "../framework/CommandRegistry.hpp"
#include "CommandSupport.hpp"
#include "Commands.hpp"

// The labels of this file's fixed choices for the catalogues: the panel
// looks them up in the context Choice (mitcad#2737).
[[maybe_unused]] static const char* const kDeformChoiceNames[] = {
    QT_TRANSLATE_NOOP("Choice", "Pull Points"), QT_TRANSLATE_NOOP("Choice", "Bend"),
    QT_TRANSLATE_NOOP("Choice", "Twist"),       QT_TRANSLATE_NOOP("Choice", "Taper"),
    QT_TRANSLATE_NOOP("Choice", "Stretch"),     QT_TRANSLATE_NOOP("Choice", "Smooth"),
    QT_TRANSLATE_NOOP("Choice", "Round"),       QT_TRANSLATE_NOOP("Choice", "Sharp"),
};

namespace mitcad {
namespace cmd {
namespace {

const QString kBody = QStringLiteral("body");
const QString kShape = QStringLiteral("shape");
const QString kPull = QStringLiteral("pull");
const QString kBend = QStringLiteral("bend");
const QString kTwist = QStringLiteral("twist");
const QString kTaper = QStringLiteral("taper");
const QString kStretch = QStringLiteral("stretch");
const QString kPoints = QStringLiteral("points");
const QString kPoint = QStringLiteral("point");
const QString kExact = QStringLiteral("exact");
const QString kDistance = QStringLiteral("distance");
const QString kRadius = QStringLiteral("radius");
const QString kFalloff = QStringLiteral("falloff");
const QString kSmooth = QStringLiteral("smooth");
const QString kAxis = QStringLiteral("axis");
const QString kToward = QStringLiteral("toward");
const QString kAngle = QStringLiteral("angle");
const QString kScale = QStringLiteral("scale");
const QString kLimited = QStringLiteral("limited");
const QString kFrom = QStringLiteral("from");
const QString kTo = QStringLiteral("to");
const QString kKeep = QStringLiteral("keep");
const QString kTransition = QStringLiteral("transition");
const std::array<QString, 3> kOffsets{QStringLiteral("x"), QStringLiteral("y"), QStringLiteral("z")};
const std::array<QString, 3> kLow{QStringLiteral("low_x"), QStringLiteral("low_y"), QStringLiteral("low_z")};
const std::array<QString, 3> kHigh{QStringLiteral("high_x"), QStringLiteral("high_y"), QStringLiteral("high_z")};

constexpr SelectFilter kPointKinds = SelectKind::Vertex | SelectKind::Point | SelectKind::SketchPoint;
constexpr SelectFilter kLineKinds = SelectKind::Axis | SelectKind::Edge | SelectKind::SketchCurve;

QString rowKey(const QString& list, int row, const QString& id) { return CommandState::rowKey(list, row, id); }

bool isShape(const CommandState& state, const QString& shape) { return state.choice(kShape) == shape; }

QJsonArray lengths(const CommandState& state, const QString& list, int row, const std::array<QString, 3>& ids) {
  QJsonArray out;
  for (const QString& id : ids) {
    out.append(state.value(rowKey(list, row, id)));
  }
  return out;
}

void loadLengths(CommandState& state, const QString& list, int row, const std::array<QString, 3>& ids,
                 const QJsonValue& from) {
  const QJsonArray values = from.toArray();
  for (std::size_t k = 0; k < ids.size(); ++k) {
    state.setText(rowKey(list, row, ids[k]), number(values.at(static_cast<int>(k)).toDouble()) + QStringLiteral(" mm"));
  }
}

InputDef offsetInput(std::size_t axis, const QString& label) {
  return valueInput(kOffsets[axis], label, ValueKind::Length,
                    axis == 2 ? QStringLiteral("5 mm") : QStringLiteral("0 mm"))
      .withManipulator([axis](const CommandState& row, const CommandContext& context) -> std::optional<Manipulator> {
        const std::optional<gp_Pnt> at = centerOf(row.items(kPoint), context);
        if (!at) {
          return std::nullopt;
        }
        // Each arrow from where the other two lengths put the point.
        std::array<double, 3> from{at->X(), at->Y(), at->Z()};
        for (std::size_t k = 0; k < 3; ++k) {
          const double by = row.value(kOffsets[k]);
          from[k] += k == axis || !std::isfinite(by) ? 0.0 : by;
        }
        Manipulator handle =
            arrow(gp_Pnt(from[0], from[1], from[2]), gp_Dir(axis == 0 ? 1 : 0, axis == 1 ? 1 : 0, axis == 2 ? 1 : 0));
        handle.color = axis == 0 ? ColorRole::AxisX : axis == 1 ? ColorRole::AxisY : ColorRole::AxisZ;
        return handle;
      });
}

InputDef cornerInput(const QString& id, const QString& label, const QString& value) {
  return valueInput(id, label, ValueKind::Length, value);
}

// {"type": "pull", "points"}; empty with why in `error`.
QJsonObject pullOf(const CommandState& state, Built& error) {
  QJsonArray points;
  for (int i = 0; i < state.rows(kPoints); ++i) {
    const CommandState row = state.row(kPoints, i);
    if (row.items(kPoint).isEmpty()) {
      error = Built::failure(QObject::tr("Select the point %1 pulls.").arg(i + 1), rowKey(kPoints, i, kPoint));
      return {};
    }
    const QJsonArray offset = lengths(state, kPoints, i, kOffsets);
    if (offset == QJsonArray{0.0, 0.0, 0.0}) {
      error = Built::failure(QObject::tr("Point %1 is pulled nowhere; give it a length along X, Y or Z.").arg(i + 1),
                             rowKey(kPoints, i, kOffsets[2]));
      return {};
    }
    QJsonObject point{{kPoint, row.items(kPoint).first().reference()},
                      {QStringLiteral("offset"), offset},
                      {kRadius, row.expression(kRadius)}};
    if (row.checked(kExact)) {
      point.insert(kDistance, row.expression(kDistance));
    }
    if (row.choice(kFalloff) != kSmooth) {
      point.insert(kFalloff, row.choice(kFalloff));
    }
    points.append(point);
  }
  if (points.isEmpty()) {
    error = Built::failure(QObject::tr("Add a point to pull."), kPoints);
    return {};
  }
  return {{QStringLiteral("type"), kPull}, {kPoints, points}};
}

// The shape of a deformation along an axis; empty with why in `error`.
QJsonObject alongOf(const CommandState& state, Built& error) {
  const QString type = state.choice(kShape);
  if (state.items(kAxis).isEmpty()) {
    error = Built::failure(QObject::tr("Select the axis the body is deformed along."), kAxis);
    return {};
  }
  QJsonObject shape{{QStringLiteral("type"), type}, {kAxis, axisReference(state.items(kAxis).first())}};
  if (type == kBend) {
    if (state.items(kToward).isEmpty()) {
      error = Built::failure(QObject::tr("Select the direction the body bends toward."), kToward);
      return {};
    }
    shape.insert(kToward, state.items(kToward).first().reference());
  }
  const QString amount = type == kBend || type == kTwist ? kAngle : kScale;
  shape.insert(amount, state.expression(amount));
  if (state.checked(kLimited)) {
    shape.insert(kFrom, state.expression(kFrom));
    shape.insert(kTo, state.expression(kTo));
  }
  if (state.checked(kSmooth)) {
    shape.insert(kSmooth, true);
  }
  return shape;
}

CommandDef deformBodyCommand(const CommandContext& context) {
  CommandDef def;
  def.id = QStringLiteral("surface.deform_body");
  def.name = QObject::tr("Deform Body");
  def.icon = QStringLiteral("deform-body");
  def.tooltip = QObject::tr("Pulls points of a body, or bends, twists, tapers or stretches it along an axis");
  def.featureType = QStringLiteral("deform_body");
  def.keywords = {QStringLiteral("surface"), QStringLiteral("solid"), QStringLiteral("flex"),
                  QStringLiteral("bend"),    QStringLiteral("twist"), QStringLiteral("taper"),
                  QStringLiteral("stretch"), QStringLiteral("morph"), QStringLiteral("sculpt")};
  const auto along = [](const CommandState& state) { return !isShape(state, kPull); };
  const auto limited = [along](const CommandState& state) { return along(state) && state.checked(kLimited); };
  def.inputs = {
      selectionInput(kBody, QObject::tr("Body"), SelectKind::Body, 1, 1)
          .withoutMeshes()
          .withTooltip(QObject::tr("A surface or a solid body; it keeps its faces' names")),
      choiceInput(kShape, QObject::tr("Deformation"),
                  {{kPull, QStringLiteral("Pull Points")},
                   {kBend, QStringLiteral("Bend")},
                   {kTwist, QStringLiteral("Twist")},
                   {kTaper, QStringLiteral("Taper")},
                   {kStretch, QStringLiteral("Stretch")}},
                  kBend),
      listInput(kPoints, QObject::tr("Points"),
                {selectionInput(kPoint, QObject::tr("Point"), kPointKinds, 1, 1)
                     .withTooltip(QObject::tr("A corner of the body, a sketch point or a construction point")),
                 offsetInput(0, QObject::tr("X Distance")), offsetInput(1, QObject::tr("Y Distance")),
                 offsetInput(2, QObject::tr("Z Distance")),
                 checkInput(kExact, QObject::tr("Set Total Distance"), false)
                     .withTooltip(QObject::tr("Moves the point this far in the direction of the three distances; "
                                              "it may be an expression with parameters")),
                 valueInput(kDistance, QObject::tr("Total Distance"), ValueKind::Length, QStringLiteral("5 mm"))
                     .withVisible([](const CommandState& row) { return row.checked(kExact); }),
                 valueInput(kRadius, QObject::tr("Radius"), ValueKind::Length, QStringLiteral("20 mm"))
                     .withStepMinimum(0.0, true)
                     .withTooltip(QObject::tr("What lies this near the point follows, less the farther it is")),
                 choiceInput(kFalloff, QObject::tr("Falloff"),
                             {{kSmooth, QStringLiteral("Smooth")},
                              {QStringLiteral("round"), QStringLiteral("Round")},
                              {QStringLiteral("sharp"), QStringLiteral("Sharp")}},
                             kSmooth)},
                QObject::tr("Add Point"), QObject::tr("Point %1"))
          .withVisible([](const CommandState& state) { return isShape(state, kPull); }),
      selectionInput(kAxis, QObject::tr("Axis"), kLineKinds | SelectKind::Face, 1, 1)
          .withTooltip(QObject::tr("The deformation runs along it: an axis, a straight or circular edge, a sketch "
                                   "line or a cylindrical face"))
          .withAccepts(isAxial)
          .withVisible(along),
      selectionInput(kToward, QObject::tr("Toward"), kLineKinds, 1, 1)
          .withTooltip(QObject::tr("The direction the body bends to: an axis, a straight edge or a sketch line; a "
                                   "negative angle bends it the other way"))
          .withAccepts(isStraightLine)
          .withVisible([](const CommandState& state) { return isShape(state, kBend); }),
      valueInput(kAngle, QObject::tr("Angle"), ValueKind::Angle, QStringLiteral("30 deg"))
          .withVisible([](const CommandState& state) { return isShape(state, kBend) || isShape(state, kTwist); }),
      valueInput(kScale, QObject::tr("Scale"), ValueKind::Unitless, QStringLiteral("1.5"))
          .withStepMinimum(0.0, true)
          .withTooltip(QObject::tr("Taper: the size across the axis at the end; Stretch: the length, each times what "
                                   "it was"))
          .withVisible([](const CommandState& state) { return isShape(state, kTaper) || isShape(state, kStretch); }),
      checkInput(kLimited, QObject::tr("Limit the Range"), false)
          .withTooltip(QObject::tr("Deforms a part along the axis only; what lies before it stays, what lies behind "
                                   "it moves as its end does"))
          .withVisible(along),
      valueInput(kFrom, QObject::tr("From"), ValueKind::Length, QStringLiteral("0 mm"))
          .withTooltip(QObject::tr("Along the axis, from its point"))
          .withVisible(limited),
      valueInput(kTo, QObject::tr("To"), ValueKind::Length, QStringLiteral("10 mm"))
          .withTooltip(QObject::tr("Along the axis, from its point"))
          .withVisible(limited),
      checkInput(kSmooth, QObject::tr("Smooth"), false)
          .withTooltip(QObject::tr("Sets in and out softly; needed where a twist, taper or stretch begins or ends "
                                   "inside the body"))
          .withVisible(along),
      listInput(kKeep, QObject::tr("Kept Boxes"),
                {cornerInput(kLow[0], QObject::tr("X From"), QStringLiteral("0 mm")),
                 cornerInput(kHigh[0], QObject::tr("X To"), QStringLiteral("10 mm")),
                 cornerInput(kLow[1], QObject::tr("Y From"), QStringLiteral("0 mm")),
                 cornerInput(kHigh[1], QObject::tr("Y To"), QStringLiteral("10 mm")),
                 cornerInput(kLow[2], QObject::tr("Z From"), QStringLiteral("0 mm")),
                 cornerInput(kHigh[2], QObject::tr("Z To"), QStringLiteral("10 mm")),
                 valueInput(kTransition, QObject::tr("Transition"), ValueKind::Length, QStringLiteral("5 mm"))
                     .withStepMinimum(0.0, true)
                     .withTooltip(QObject::tr("How far round the box the deformation sets in"))},
                QObject::tr("Add Kept Box"), QObject::tr("Kept Box %1"), 0)
          .withTooltip(QObject::tr("Nothing in such a box moves")),
  };
  def.enabled = [&context] { return hasBodies(context); };
  def.build = [](const CommandState& state, const CommandContext&) {
    Built result;
    const QString body = oneBody(state.items(kBody), result, kBody);
    if (body.isEmpty()) {
      return result.error.isEmpty() ? Built::failure(QObject::tr("Select a body."), kBody) : result;
    }
    const QJsonObject shape = isShape(state, kPull) ? pullOf(state, result) : alongOf(state, result);
    if (shape.isEmpty()) {
      return result;
    }
    QJsonObject definition{
        {QStringLiteral("type"), QStringLiteral("deform_body")}, {kBody, body}, {kShape, shape}};
    QJsonArray keep;
    for (int i = 0; i < state.rows(kKeep); ++i) {
      for (std::size_t k = 0; k < 3; ++k) {
        if (!(state.value(rowKey(kKeep, i, kLow[k])) <= state.value(rowKey(kKeep, i, kHigh[k])))) {
          return Built::failure(QObject::tr("Kept box %1 ends before it starts.").arg(i + 1),
                                rowKey(kKeep, i, kHigh[k]));
        }
      }
      keep.append(QJsonObject{{QStringLiteral("low"), lengths(state, kKeep, i, kLow)},
                              {QStringLiteral("high"), lengths(state, kKeep, i, kHigh)},
                              {kTransition, state.expression(rowKey(kKeep, i, kTransition))}});
    }
    if (!keep.isEmpty()) {
      definition.insert(kKeep, keep);
    }
    return Built::of(definition);
  };
  def.load = [](const QJsonObject& feature, CommandState& state, const CommandContext& model) {
    state.setItems(kBody, bodiesOf({feature.value(kBody)}));
    const QJsonObject shape = feature.value(kShape).toObject();
    const QString type = shape.value(QStringLiteral("type")).toString();
    state.setChoice(kShape, type);
    if (type == kPull) {
      const QJsonArray points = shape.value(kPoints).toArray();
      state.setRows(kPoints, static_cast<int>(points.size()));
      for (int i = 0; i < static_cast<int>(points.size()); ++i) {
        const QJsonObject point = points.at(i).toObject();
        const SelectionItem item = itemOf(point.value(kPoint), model);
        if (item.isValid()) {
          state.setItems(rowKey(kPoints, i, kPoint), {item});
        }
        loadLengths(state, kPoints, i, kOffsets, point.value(QStringLiteral("offset")));
        state.setChecked(rowKey(kPoints, i, kExact), point.contains(kDistance));
        if (point.contains(kDistance)) {
          loadValue(state, rowKey(kPoints, i, kDistance), point.value(kDistance), feature, model);
        }
        loadValue(state, rowKey(kPoints, i, kRadius), point.value(kRadius), feature, model);
        state.setChoice(rowKey(kPoints, i, kFalloff), point.value(kFalloff).toString(kSmooth));
      }
    } else {
      const SelectionItem axis = axisItem(shape.value(kAxis), model);
      if (axis.isValid()) {
        state.setItems(kAxis, {axis});
      }
      if (type == kBend) {
        const SelectionItem toward = itemOf(shape.value(kToward), model);
        if (toward.isValid()) {
          state.setItems(kToward, {toward});
        }
      }
      if (type == kBend || type == kTwist) {
        loadValue(state, kAngle, shape.value(kAngle), feature, model);
      } else {
        loadCount(state, kScale, shape.value(kScale), feature, model);
      }
      state.setChecked(kLimited, shape.contains(kFrom));
      if (shape.contains(kFrom)) {
        loadValue(state, kFrom, shape.value(kFrom), feature, model);
        loadValue(state, kTo, shape.value(kTo), feature, model);
      }
      state.setChecked(kSmooth, shape.value(kSmooth).toBool());
    }
    const QJsonArray keep = feature.value(kKeep).toArray();
    state.setRows(kKeep, static_cast<int>(keep.size()));
    for (int i = 0; i < static_cast<int>(keep.size()); ++i) {
      const QJsonObject box = keep.at(i).toObject();
      loadLengths(state, kKeep, i, kLow, box.value(QStringLiteral("low")));
      loadLengths(state, kKeep, i, kHigh, box.value(QStringLiteral("high")));
      loadValue(state, rowKey(kKeep, i, kTransition), box.value(kTransition), feature, model);
    }
  };
  // A fixed point, axis or direction comes from the command interface.
  def.canEdit = [&context](const QJsonObject& feature) {
    const QJsonObject shape = feature.value(kShape).toObject();
    if (shape.value(QStringLiteral("type")).toString() == kPull) {
      for (const QJsonValue& point : shape.value(kPoints).toArray()) {
        if (!isShowable(point.toObject().value(kPoint), context)) {
          return false;
        }
      }
      return true;
    }
    return isShowableAxis(shape.value(kAxis), context) &&
           (!shape.contains(kToward) || isShowable(shape.value(kToward), context));
  };
  def.editRefusal = [](const QJsonObject&) {
    return QObject::tr("It uses a fixed point or axis, which the panel cannot show; edit it through the command "
                       "interface.");
  };
  def.describe = [](const CommandState& state, const CommandContext&) {
    return QStringLiteral("Added deform body (%1)").arg(state.choice(kShape));
  };
  return def;
}

} // namespace
} // namespace cmd

void registerDeformBodyCommands(CommandRegistry& registry, const CommandContext& context) {
  registry.add(cmd::deformBodyCommand(context));
}

} // namespace mitcad
