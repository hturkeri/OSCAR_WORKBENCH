// SPDX-License-Identifier: MIT
// Values that change along something (SurfaceLaws.hpp), and the commands
// made with them or along a spine (the SURFACE tab's CREATE group;
// mihad-additions.md and app/command-notes/mihad-additions.md "Laws, Variable Offset and Section
// Surface"):
//
// - Ruled Surface's width and angle along its edges (its panel is
//   SurfaceCommands.cpp's);
// - Variable Offset: a face offset by a distance that changes over it;
// - Section Surface: lines, arcs, conics or cubics square to a spine
//   between guides.
#include <algorithm>
#include <array>
#include <cmath>
#include <optional>
#include <utility>
#include <vector>

#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QString>

#include "../framework/CommandRegistry.hpp"
#include "CommandSupport.hpp"
#include "Commands.hpp"
#include "SurfaceLaws.hpp"

// The labels of this file's fixed choices for the catalogues: the panel
// looks them up in the context Choice (mitcad#2737).
[[maybe_unused]] static const char* const kSurfaceLawChoiceNames[] = {
    QT_TRANSLATE_NOOP("Choice", "Linear"),
    QT_TRANSLATE_NOOP("Choice", "Smooth"),
    QT_TRANSLATE_NOOP("Choice", "At the Corners"),
    QT_TRANSLATE_NOOP("Choice", "Along U"),
    QT_TRANSLATE_NOOP("Choice", "Along V"),
    QT_TRANSLATE_NOOP("Choice", "Lines"),
    QT_TRANSLATE_NOOP("Choice", "Arcs"),
    QT_TRANSLATE_NOOP("Choice", "Conics"),
    QT_TRANSLATE_NOOP("Choice", "Cubics"),
    QT_TRANSLATE_NOOP("Choice", "Middle Guide"),
    QT_TRANSLATE_NOOP("Choice", "Radius"),
    QT_TRANSLATE_NOOP("Choice", "Apex and Rho"),
    QT_TRANSLATE_NOOP("Choice", "Apex and Shoulder"),
    QT_TRANSLATE_NOOP("Choice", "Shoulder and Rho"),
};

namespace mitcad {
namespace cmd {
namespace {

const QString kAt = QStringLiteral("at");
const QString kValue = QStringLiteral("value");
const QString kPoints = QStringLiteral("points");
const QString kBetween = QStringLiteral("between");
const QString kLinear = QStringLiteral("linear");
const QString kSmooth = QStringLiteral("smooth");
const QString kType = QStringLiteral("type");
const QString kFace = QStringLiteral("face");
const QString kBody = QStringLiteral("body");

const QString kWidthChanges = QStringLiteral("distance_changes");
const QString kAngleChanges = QStringLiteral("angle_changes");
const QString kReverseLaws = QStringLiteral("reverse_laws");
const QString kBothSides = QStringLiteral("both_sides");
const QString kDistanceLaw = QStringLiteral("distance_law");
const QString kAngleLaw = QStringLiteral("angle_law");

const Choices kHowBetween = {{QStringLiteral("linear"), QStringLiteral("Linear")},
                             {QStringLiteral("smooth"), QStringLiteral("Smooth")}};

QString pointsOf(const QString& prefix) { return prefix + QStringLiteral("_points"); }
QString betweenOf(const QString& prefix) { return prefix + QStringLiteral("_between"); }

InputDef betweenInput(const QString& id, const QString& tip, std::function<bool(const CommandState&)> shown) {
  return choiceInput(id, QObject::tr("Between"), kHowBetween, kLinear).withTooltip(tip).withVisible(std::move(shown));
}

std::function<bool(const CommandState&)> isChoice(const QString& id, const QString& value) {
  return [id, value](const CommandState& state) { return state.choice(id) == value; };
}

// The pick of an object's `face` of its `body`; none when it is gone.
Selection faceItems(const QJsonObject& of, const CommandContext& context) {
  if (!of.contains(kFace)) {
    return {};
  }
  const SelectionItem item = itemOf(QJsonObject{{kBody, of.value(kBody)}, {kFace, of.value(kFace)}}, context);
  return item.isValid() ? Selection{item} : Selection{};
}

// Where a row added to a law starts: between the two ends the law starts
// with, not on one of them.
const QString kNewRowAt = QStringLiteral("0.5");

} // namespace

QVector<InputDef> lawInputs(const QString& prefix, const QString& label, const QString& valueLabel, ValueKind kind,
                            const QString& defaultText, const QString& positionTip,
                            const std::function<bool(const CommandState&)>& shown) {
  return {
      listInput(pointsOf(prefix), label,
                {valueInput(kAt, QObject::tr("Position"), ValueKind::Unitless, kNewRowAt)
                     .withStepMinimum(0.0)
                     .withTooltip(positionTip),
                 valueInput(kValue, valueLabel, kind, defaultText)},
                QObject::tr("Add Position"), QObject::tr("Position %1"), 2)
          .withVisible(shown),
      betweenInput(betweenOf(prefix),
                   QObject::tr("Linear: in proportion between two positions. Smooth: level at each position"), shown),
  };
}

void startLaw(CommandState& state, const QString& prefix) {
  const QString list = pointsOf(prefix);
  const QString first = CommandState::rowKey(list, 0, kAt);
  const QString second = CommandState::rowKey(list, 1, kAt);
  if (state.rows(list) == 2 && state.text(second) == state.text(first)) {
    state.setText(first, QStringLiteral("0"));
    state.setText(second, QStringLiteral("1"));
  }
}

std::optional<QJsonObject> lawOf(const CommandState& state, const QString& prefix, Built& error) {
  const QString list = pointsOf(prefix);
  std::vector<std::pair<double, QString>> points;
  for (int row = 0; row < state.rows(list); ++row) {
    const QString atKey = CommandState::rowKey(list, row, kAt);
    const double at = state.value(atKey);
    if (!(at >= 0.0 && at <= 1.0)) {
      error = Built::failure(QObject::tr("Position %1 must be from 0 (the start) to 1 (the end).").arg(row + 1), atKey);
      return std::nullopt;
    }
    for (const auto& [other, value] : points) {
      if (std::abs(other - at) < 1e-6) {
        error = Built::failure(QObject::tr("Position %1 is given twice.").arg(number(at)), atKey);
        return std::nullopt;
      }
    }
    points.emplace_back(at, state.expression(CommandState::rowKey(list, row, kValue)));
  }
  if (points.size() < 2) {
    error = Built::failure(QObject::tr("Give the value at two positions or more."), list);
    return std::nullopt;
  }
  std::sort(points.begin(), points.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
  QJsonArray entries;
  for (const auto& [at, value] : points) {
    entries.append(QJsonObject{{kAt, at}, {kValue, value}});
  }
  QJsonObject law{{kPoints, entries}};
  if (state.choice(betweenOf(prefix)) == kSmooth) {
    law.insert(kBetween, kSmooth);
  }
  return law;
}

void loadLaw(CommandState& state, const QString& prefix, const QJsonObject& law, const QJsonObject& feature,
             const CommandContext& context) {
  const QString list = pointsOf(prefix);
  const QJsonArray points = law.value(kPoints).toArray();
  state.setRows(list, static_cast<int>(points.size()));
  for (int row = 0; row < points.size(); ++row) {
    const QJsonObject point = points[row].toObject();
    state.setText(CommandState::rowKey(list, row, kAt), number(point.value(kAt).toDouble()));
    loadValue(state, CommandState::rowKey(list, row, kValue), point.value(kValue), feature, context);
  }
  state.setChoice(betweenOf(prefix), law.value(kBetween).toString(kLinear));
}

// --- Ruled Surface

bool ruledWidthChanges(const CommandState& state) { return state.checked(kWidthChanges); }
bool ruledAngleChanges(const CommandState& state) { return state.checked(kAngleChanges); }

QVector<InputDef> ruledWidthInputs() {
  QVector<InputDef> inputs = {
      checkInput(kWidthChanges, QObject::tr("Distance Changes Along the Edges"), false)
          .withTooltip(QObject::tr("Give the distance at positions along the edges, each its share of their length"))};
  inputs += lawInputs(kDistanceLaw, QObject::tr("Distances"), QObject::tr("Distance"), ValueKind::Length,
                      QStringLiteral("5 mm"), QObject::tr("The share of the edges' length: 0 the start, 1 the end"),
                      ruledWidthChanges);
  return inputs;
}

QVector<InputDef> ruledAngleInputs(const std::function<bool(const CommandState&)>& angled) {
  QVector<InputDef> inputs = {
      checkInput(kAngleChanges, QObject::tr("Angle Changes Along the Edges"), false)
          .withTooltip(QObject::tr("Give the angle at positions along the edges, each its share of their length"))
          .withVisible(angled)};
  inputs += lawInputs(kAngleLaw, QObject::tr("Angles"), QObject::tr("Angle"), ValueKind::Angle,
                      QStringLiteral("45 deg"), QObject::tr("The share of the edges' length: 0 the start, 1 the end"),
                      [angled](const CommandState& state) { return angled(state) && ruledAngleChanges(state); });
  return inputs;
}

QVector<InputDef> ruledSideInputs(const std::function<bool(const CommandState&)>& angled) {
  return {
      checkInput(kReverseLaws, QObject::tr("Positions From the Other End"), false)
          .withTooltip(QObject::tr("Counts the positions along the edges from their other end"))
          .withVisible([angled](const CommandState& state) {
            return ruledWidthChanges(state) || (angled(state) && ruledAngleChanges(state));
          }),
      checkInput(kBothSides, QObject::tr("Both Sides"), false)
          .withTooltip(QObject::tr("A second strip on the other side of the edges, opposite the first")),
  };
}

void startRuledLaws(CommandState& state) {
  startLaw(state, kDistanceLaw);
  startLaw(state, kAngleLaw);
}

bool addRuledLaws(QJsonObject& definition, const CommandState& state, bool angled, Built& error) {
  const bool angles = angled && ruledAngleChanges(state);
  if (ruledWidthChanges(state)) {
    const auto law = lawOf(state, kDistanceLaw, error);
    if (!law) {
      return false;
    }
    definition.insert(kDistanceLaw, *law);
  }
  if (angles) {
    const auto law = lawOf(state, kAngleLaw, error);
    if (!law) {
      return false;
    }
    definition.insert(kAngleLaw, *law);
  }
  if (state.checked(kReverseLaws) && (angles || ruledWidthChanges(state))) {
    definition.insert(kReverseLaws, true);
  }
  if (state.checked(kBothSides)) {
    definition.insert(kBothSides, true);
  }
  return true;
}

void loadRuledLaws(const QJsonObject& feature, CommandState& state, const CommandContext& context) {
  const auto load = [&](const QString& check, const QString& field) {
    state.setChecked(check, feature.contains(field));
    if (feature.contains(field)) {
      loadLaw(state, field, feature.value(field).toObject(), feature, context);
    }
  };
  load(kWidthChanges, kDistanceLaw);
  load(kAngleChanges, kAngleLaw);
  state.setChecked(kReverseLaws, feature.value(kReverseLaws).toBool());
  state.setChecked(kBothSides, feature.value(kBothSides).toBool());
}

namespace {

// --- Variable Offset

const QString kGiven = QStringLiteral("given");
const QString kCorners = QStringLiteral("corners");
const QString kLaw = QStringLiteral("law");
const QString kAlong = QStringLiteral("along");
const QString kAlongU = QStringLiteral("u");
const QString kAlongV = QStringLiteral("v");
const std::array<QString, 4> kCornerKeys{QStringLiteral("u0v0"), QStringLiteral("u1v0"), QStringLiteral("u0v1"),
                                         QStringLiteral("u1v1")};

CommandDef variableOffsetCommand(const CommandContext& context) {
  CommandDef def;
  def.id = QStringLiteral("surface.variable_offset");
  def.name = QObject::tr("Variable Offset");
  def.icon = QStringLiteral("variable-offset");
  def.tooltip = QObject::tr("Copies a face out along its normals by a distance that changes over it");
  def.featureType = QStringLiteral("variable_offset");
  def.keywords = {QStringLiteral("surface"), QStringLiteral("sheet"), QStringLiteral("offset"),
                  QStringLiteral("offset law"), QStringLiteral("variable thickness")};
  const auto corners = isChoice(kGiven, kCorners);
  const auto along = [](const CommandState& state) { return state.choice(kGiven) != kCorners; };
  const auto corner = [&corners](std::size_t i, const QString& label) {
    return valueInput(kCornerKeys[i], label, ValueKind::Length, QStringLiteral("1 mm")).withVisible(corners);
  };
  def.inputs = {
      selectionInput(kFace, QObject::tr("Face"), SelectKind::Face, 1, 1)
          .withTooltip(QObject::tr("The face to offset; it is not changed"))
          .withoutMeshes(),
      choiceInput(kGiven, QObject::tr("Distances"),
                  {{kCorners, QStringLiteral("At the Corners")},
                   {kAlongU, QStringLiteral("Along U")},
                   {kAlongV, QStringLiteral("Along V")}},
                  kCorners)
          .withTooltip(QObject::tr("At the face's four corners or along U or V; negative distances go against its "
                                   "normals")),
      corner(0, QObject::tr("U Start, V Start")),
      corner(1, QObject::tr("U End, V Start")),
      corner(2, QObject::tr("U Start, V End")),
      corner(3, QObject::tr("U End, V End")),
      betweenInput(kBetween, QObject::tr("Linear: in proportion between the corners. Smooth: level at the sides"),
                   corners),
  };
  def.inputs += lawInputs(kLaw, QObject::tr("Distances Along the Face"), QObject::tr("Distance"), ValueKind::Length,
                          QStringLiteral("1 mm"),
                          QObject::tr("The share of the face's range: 0 its start, 1 its end"), along);
  def.enabled = [&context] { return hasBodies(context); };
  def.init = [](CommandState& state, const CommandContext&) { startLaw(state, kLaw); };
  def.build = [](const CommandState& state, const CommandContext&) {
    const Selection& face = state.items(kFace);
    if (face.isEmpty()) {
      return Built::failure(QObject::tr("Select a face."), kFace);
    }
    QJsonObject definition{{kType, QStringLiteral("variable_offset")},
                           {kBody, face.first().owner},
                           {kFace, face.first().name}};
    if (state.choice(kGiven) == kCorners) {
      QJsonObject distances;
      for (const QString& key : kCornerKeys) {
        distances.insert(key, state.expression(key));
      }
      if (state.choice(kBetween) == kSmooth) {
        distances.insert(kBetween, kSmooth);
      }
      definition.insert(kCorners, distances);
      return Built::of(definition);
    }
    Built error;
    const auto law = lawOf(state, kLaw, error);
    if (!law) {
      return error;
    }
    definition.insert(kLaw, *law);
    if (state.choice(kGiven) == kAlongV) {
      definition.insert(kAlong, kAlongV);
    }
    return Built::of(definition);
  };
  def.load = [](const QJsonObject& feature, CommandState& state, const CommandContext& model) {
    state.setItems(kFace, faceItems(feature, model));
    if (feature.contains(kLaw)) {
      state.setChoice(kGiven, feature.value(kAlong).toString(kAlongU));
      loadLaw(state, kLaw, feature.value(kLaw).toObject(), feature, model);
      return;
    }
    state.setChoice(kGiven, kCorners);
    const QJsonObject distances = feature.value(kCorners).toObject();
    for (const QString& key : kCornerKeys) {
      loadValue(state, key, distances.value(key), feature, model);
    }
    state.setChoice(kBetween, distances.value(kBetween).toString(kLinear));
  };
  // A body's only face, unnamed, has no pick to show.
  def.canEdit = [](const QJsonObject& feature) { return feature.contains(kFace); };
  def.describe = [](const CommandState& state, const CommandContext&) {
    return QStringLiteral("Added variable offset (distances %1)").arg(state.choice(kGiven));
  };
  return def;
}

// --- Section Surface

const QString kShape = QStringLiteral("shape");
const QString kLine = QStringLiteral("line");
const QString kArc = QStringLiteral("arc");
const QString kConic = QStringLiteral("conic");
const QString kCubic = QStringLiteral("cubic");
const QString kSpine = QStringLiteral("spine");
const QString kStart = QStringLiteral("start");
const QString kEnd = QStringLiteral("end");
const QString kMiddle = QStringLiteral("middle");
const QString kRadius = QStringLiteral("radius");
const QString kFlip = QStringLiteral("flip");
const QString kApex = QStringLiteral("apex");
const QString kShoulder = QStringLiteral("shoulder");
const QString kRho = QStringLiteral("rho");
const QString kArcBy = QStringLiteral("arc_by");
const QString kConicBy = QStringLiteral("conic_by");
const QString kApexRho = QStringLiteral("apex_rho");
const QString kApexShoulder = QStringLiteral("apex_shoulder");
const QString kShoulderRho = QStringLiteral("shoulder_rho");
const QString kStartFace = QStringLiteral("start_face");
const QString kEndFace = QStringLiteral("end_face");
const QString kChain = QStringLiteral("chain");

bool byMiddle(const CommandState& state) { return state.choice(kShape) == kArc && state.choice(kArcBy) == kMiddle; }
bool byRadius(const CommandState& state) { return state.choice(kShape) == kArc && state.choice(kArcBy) == kRadius; }
bool byApex(const CommandState& state) {
  return state.choice(kShape) == kConic && state.choice(kConicBy) != kShoulderRho;
}
bool byShoulder(const CommandState& state) {
  return state.choice(kShape) == kConic && state.choice(kConicBy) != kApexRho;
}
bool byRho(const CommandState& state) {
  return state.choice(kShape) == kConic && state.choice(kConicBy) != kApexShoulder;
}

// The chain an input picks, as the model has it; false with `error`.
bool addChain(QJsonObject& definition, const CommandState& state, const CommandContext& context, const QString& id,
              const QString& missing, Built& error) {
  const Selection& items = state.items(id);
  if (items.isEmpty()) {
    error = Built::asking(missing, id);
    return false;
  }
  // Curves of a planar or a 3D sketch have the same form here.
  const bool sketched = items.first().kind == SelectKind::SketchCurve;
  const QJsonValue path = sketched ? pathOf(items, state.checked(kChain), error, id)
                                   : edgePathOf(items, false, error, id, context);
  if (!path.isObject()) {
    if (error.error.isEmpty()) {
      error = Built::asking(missing, id);
    }
    return false;
  }
  definition.insert(id, path.toObject());
  return true;
}

// The face beside a cubic's end, where its edge lies between two faces.
bool addFace(QJsonObject& definition, const CommandState& state, const QString& id, const QString& end, Built& error) {
  const Selection& face = state.items(id);
  if (face.isEmpty()) {
    return true;
  }
  QJsonObject chain = definition.value(end).toObject();
  if (face.first().owner != chain.value(kBody).toString()) {
    error = Built::failure(QObject::tr("The face beside must be of the edges' body."), id);
    return false;
  }
  chain.insert(kFace, face.first().name);
  definition.insert(end, chain);
  return true;
}

CommandDef sectionSurfaceCommand(const CommandContext& context) {
  CommandDef def;
  def.id = QStringLiteral("surface.section");
  def.name = QObject::tr("Section Surface");
  def.icon = QStringLiteral("section-surface");
  def.tooltip = QObject::tr("A surface of lines, arcs, conics or cubics square to a spine, between guides");
  def.featureType = QStringLiteral("section_surface");
  def.keywords = {QStringLiteral("surface"), QStringLiteral("sheet"),    QStringLiteral("conic surface"),
                  QStringLiteral("rho"),     QStringLiteral("shoulder"), QStringLiteral("swept arc")};
  const auto guide = [](const QString& id, const QString& label, const QString& tip) {
    return selectionInput(id, label, SelectKind::SketchCurve | SelectKind::Edge, 0, 0)
        .withTooltip(tip)
        .withoutMeshes()
        .withFreeEdges()
        .withEmptyText(QObject::tr("None"));
  };
  const auto arcs = isChoice(kShape, kArc);
  const auto conics = isChoice(kShape, kConic);
  const auto cubics = isChoice(kShape, kCubic);
  const QString every = QObject::tr("Curves of one sketch or edges of one body, joined end to end; it must cross "
                                    "every plane square to the spine");
  def.inputs = {
      choiceInput(kShape, QObject::tr("Sections"),
                  {{kLine, QStringLiteral("Lines")},
                   {kArc, QStringLiteral("Arcs")},
                   {kConic, QStringLiteral("Conics")},
                   {kCubic, QStringLiteral("Cubics")}},
                  kArc)
          .withTooltip(QObject::tr("What the surface is square to the spine; cubics leave their edges tangent to the "
                                   "faces beside")),
      guide(kSpine, QObject::tr("Spine"),
            QObject::tr("Curves of one sketch or edges of one body without a corner: the sections are square to them")),
      guide(kStart, QObject::tr("Start Guide"), every),
      guide(kEnd, QObject::tr("End Guide"), every),
      selectionInput(kStartFace, QObject::tr("Face Beside the Start"), SelectKind::Face, 0, 1)
          .withTooltip(QObject::tr("For edges between two faces: the face the sections leave"))
          .withoutMeshes()
          .withVisible(cubics),
      selectionInput(kEndFace, QObject::tr("Face Beside the End"), SelectKind::Face, 0, 1)
          .withTooltip(QObject::tr("For edges between two faces: the face the sections leave"))
          .withoutMeshes()
          .withVisible(cubics),
      choiceInput(kArcBy, QObject::tr("Arcs By"),
                  {{kMiddle, QStringLiteral("Middle Guide")}, {kRadius, QStringLiteral("Radius")}}, kMiddle)
          .withVisible(arcs),
      guide(kMiddle, QObject::tr("Middle Guide"), every).withVisible(byMiddle),
      valueInput(kRadius, QObject::tr("Radius"), ValueKind::Length, QStringLiteral("10 mm"))
          .withStepMinimum(0.0, true)
          .withTooltip(QObject::tr("At least half the distance between the guides"))
          .withVisible(byRadius),
      flipInput(kFlip, QObject::tr("Flip")).withVisible(byRadius),
      choiceInput(kConicBy, QObject::tr("Conics By"),
                  {{kApexRho, QStringLiteral("Apex and Rho")},
                   {kApexShoulder, QStringLiteral("Apex and Shoulder")},
                   {kShoulderRho, QStringLiteral("Shoulder and Rho")}},
                  kApexRho)
          .withVisible(conics),
      guide(kApex, QObject::tr("Apex Guide"),
            QObject::tr("Curves or edges the tangents at both ends of every section meet on"))
          .withVisible(byApex),
      guide(kShoulder, QObject::tr("Shoulder Guide"), QObject::tr("Curves or edges every section runs through"))
          .withVisible(byShoulder),
      valueInput(kRho, QObject::tr("Rho"), ValueKind::Unitless, QStringLiteral("0.5"))
          .withStepMinimum(0.0, true)
          .withTooltip(QObject::tr("Between 0 and 1: less than 0.5 an ellipse, 0.5 a parabola, more a hyperbola"))
          .withVisible(byRho),
      checkInput(kChain, QObject::tr("Chain Selection"), true)
          .withTooltip(QObject::tr("Also take the curves joined to the selected ones")),
  };
  def.enabled = [&context] { return hasSketches(context, true) || hasBodies(context); };
  def.build = [](const CommandState& state, const CommandContext& model) {
    Built error;
    const QString shape = state.choice(kShape);
    QJsonObject definition{{kType, QStringLiteral("section_surface")}, {kShape, shape}};
    if (!addChain(definition, state, model, kSpine, QObject::tr("Select the spine."), error) ||
        !addChain(definition, state, model, kStart, QObject::tr("Select the start guide."), error) ||
        !addChain(definition, state, model, kEnd, QObject::tr("Select the end guide."), error)) {
      return error;
    }
    if (shape == kCubic) {
      for (const QString& end : {kStart, kEnd}) {
        if (state.items(end).first().kind != SelectKind::Edge) {
          return Built::failure(QObject::tr("Cubic sections leave faces: select edges of a body."), end);
        }
      }
      if (!addFace(definition, state, kStartFace, kStart, error) || !addFace(definition, state, kEndFace, kEnd, error)) {
        return error;
      }
    }
    if ((byMiddle(state) &&
         !addChain(definition, state, model, kMiddle, QObject::tr("Select the middle guide."), error)) ||
        (byApex(state) && !addChain(definition, state, model, kApex, QObject::tr("Select the apex guide."), error)) ||
        (byShoulder(state) &&
         !addChain(definition, state, model, kShoulder, QObject::tr("Select the shoulder guide."), error))) {
      return error;
    }
    if (byRadius(state)) {
      definition.insert(kRadius, state.expression(kRadius));
      if (state.checked(kFlip)) {
        definition.insert(kFlip, true);
      }
    }
    if (byRho(state)) {
      definition.insert(kRho, state.expression(kRho));
    }
    return Built::of(definition);
  };
  def.load = [](const QJsonObject& feature, CommandState& state, const CommandContext& model) {
    state.setChoice(kShape, feature.value(kShape).toString());
    bool chained = false;
    for (const QString& id : {kSpine, kStart, kEnd, kMiddle, kApex, kShoulder}) {
      const QJsonObject chain = feature.value(id).toObject();
      if (chain.isEmpty()) {
        continue;
      }
      if (const auto items = edgePathItems(chain, model, nullptr)) {
        state.setItems(id, *items);
      }
      chained = chained || chain.value(kChain).toBool();
    }
    state.setChecked(kChain, chained);
    for (const auto& [id, end] : {std::pair(kStartFace, kStart), std::pair(kEndFace, kEnd)}) {
      const QJsonObject chain = feature.value(end).toObject();
      if (chain.contains(kFace)) {
        state.setItems(id, faceItems(chain, model));
      }
    }
    state.setChoice(kArcBy, feature.contains(kRadius) ? kRadius : kMiddle);
    if (feature.contains(kRadius)) {
      loadValue(state, kRadius, feature.value(kRadius), feature, model);
    }
    state.setChecked(kFlip, feature.value(kFlip).toBool());
    state.setChoice(kConicBy, !feature.contains(kApex) && feature.contains(kShoulder)     ? kShoulderRho
                              : feature.contains(kApex) && feature.contains(kShoulder) ? kApexShoulder
                                                                                       : kApexRho);
    if (feature.contains(kRho)) {
      loadValue(state, kRho, feature.value(kRho), feature, model);
    }
  };
  // Chains the panel shows as it writes them: sketch curves that are all
  // chained or none, edges by their names or picked one by one.
  def.canEdit = [](const QJsonObject& feature) {
    int chained = 0;
    int single = 0;
    for (const QString& id : {kSpine, kStart, kEnd, kMiddle, kApex, kShoulder}) {
      const QJsonObject chain = feature.value(id).toObject();
      if (chain.contains(QStringLiteral("sketch"))) {
        if (chain.value(QStringLiteral("curves")).toArray().isEmpty()) {
          return false;
        }
        ++(chain.value(kChain).toBool() ? chained : single);
      }
      if (chain.contains(kFace) && (feature.value(kShape).toString() != kCubic || (id != kStart && id != kEnd))) {
        return false;
      }
      for (const QJsonValue& opening : chain.value(QStringLiteral("openings")).toArray()) {
        const QJsonObject entry = opening.toObject();
        if (!entry.contains(QStringLiteral("opening")) || entry.contains(QStringLiteral("faces"))) {
          return false;
        }
      }
    }
    return chained == 0 || single == 0;
  };
  def.describe = [](const CommandState& state, const CommandContext&) {
    return QStringLiteral("Added section surface of %1s").arg(state.choice(kShape));
  };
  return def;
}

} // namespace
} // namespace cmd

void registerSurfaceLawCommands(CommandRegistry& registry, const CommandContext& context) {
  registry.add(cmd::variableOffsetCommand(context));
  registry.add(cmd::sectionSurfaceCommand(context));
}

} // namespace mitcad
