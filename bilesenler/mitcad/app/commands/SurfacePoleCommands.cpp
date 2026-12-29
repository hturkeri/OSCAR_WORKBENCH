// SPDX-License-Identifier: MIT
// Edit Surface and Rebuild Surface (the SURFACE tab's MODIFY group;
// commands.md "Edit Surface and Rebuild Surface", app/COMMANDS.md the
// same):
//
// - Edit Surface: a face's control net drawn over the view as Edit Form's
//   cage is (view/FormCageOverlay.hpp, MainWindowSurfacePoles.cpp). A
//   control point clicked there is picked, by itself or with its row, and
//   moves by the panel's distances, their arrows or a drag in the view; the
//   points within a radius follow. Each move is kept with the feature,
//   relative to the net as it is there. Sides may be locked, and the net
//   first rebuilt with other degrees and patches.
// - Rebuild Surface: a face refitted with chosen degrees and patches.
#include <algorithm>
#include <array>
#include <cmath>
#include <exception>
#include <limits>
#include <memory>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QObject>
#include <QString>
#include <QtLogging>

#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>

#include "../browser/DocumentHost.hpp"
#include "../framework/CommandRegistry.hpp"
#include "CommandSupport.hpp"
#include "Commands.hpp"
#include "FormCage.hpp"

// The labels of this file's fixed choices for the catalogues: the panel
// looks them up in the context Choice (mitcad#2737).
[[maybe_unused]] static const char* const kSurfacePoleChoiceNames[] = {
    QT_TRANSLATE_NOOP("Choice", "Control Point"),
    QT_TRANSLATE_NOOP("Choice", "Row Along U"),
    QT_TRANSLATE_NOOP("Choice", "Row Along V"),
    QT_TRANSLATE_NOOP("Choice", "Smooth"),
    QT_TRANSLATE_NOOP("Choice", "Linear"),
    QT_TRANSLATE_NOOP("Choice", "Free"),
    QT_TRANSLATE_NOOP("Choice", "G0 (the edge)"),
    QT_TRANSLATE_NOOP("Choice", "G1 (tangent)"),
    QT_TRANSLATE_NOOP("Choice", "G2 (curvature)"),
};

namespace mitcad {
namespace cmd {
namespace {

const QString kFace = QStringLiteral("face");
const QString kPicked = QStringLiteral("picked"); // hidden: the picks (forms::pickedText)
const QString kDrag = QStringLiteral("drag");     // hidden: a point dragged (forms::dragText)
const QString kMoves = QStringLiteral("moves");   // state object {"moves": [...]} with kMadeOn
const QString kNow = QStringLiteral("now");       // state object: the picked face's own net
const QString kTakes = QStringLiteral("takes");
const QString kPoint = QStringLiteral("point");
const QString kAlongU = QStringLiteral("along_u");
const QString kAlongV = QStringLiteral("along_v");
const QString kRadius = QStringLiteral("radius");
const QString kFalloff = QStringLiteral("falloff");
const QString kRebuild = QStringLiteral("rebuild");
const QString kTrims = QStringLiteral("trims");
// What the moves were made on, as the model's fields name it.
const std::array<QString, 3> kMadeOn{QStringLiteral("net"), QStringLiteral("degree"), QStringLiteral("patches")};
const QString kFree = QStringLiteral("free");
const std::array<QString, 3> kDistances{QStringLiteral("move_x"), QStringLiteral("move_y"), QStringLiteral("move_z")};
const std::array<QString, 4> kSides{QStringLiteral("u_start"), QStringLiteral("u_end"), QStringLiteral("v_start"),
                                    QStringLiteral("v_end")};
// Degrees and patches: the model's fields and the inputs.
const std::array<QString, 4> kFit{QStringLiteral("u_degree"), QStringLiteral("v_degree"), QStringLiteral("u_patches"),
                                  QStringLiteral("v_patches")};
constexpr double kMostDegree = 9.0;
constexpr double kMostPatches = 100.0;

const Choices kHolds = {{QStringLiteral("free"), QStringLiteral("Free")},
                        {QStringLiteral("g0"), QStringLiteral("G0 (the edge)")},
                        {QStringLiteral("g1"), QStringLiteral("G1 (tangent)")},
                        {QStringLiteral("g2"), QStringLiteral("G2 (curvature)")}};

QString compact(const QJsonObject& object) {
  return QString::fromUtf8(QJsonDocument(object).toJson(QJsonDocument::Compact));
}

forms::Point pointOf(const QJsonValue& value) {
  const QJsonArray p = value.toArray();
  return {p.at(0).toDouble(), p.at(1).toDouble(), p.at(2).toDouble()};
}

// --- The degrees and patches, in both panels

std::array<InputDef, 4> fitInputs(const std::function<bool(const CommandState&)>& shown) {
  const auto degree = [&shown](const QString& id, const QString& label) {
    return valueInput(id, label, ValueKind::Unitless, QStringLiteral("0"))
        .withStepMinimum(0.0)
        .withVisible(shown)
        .withTooltip(QObject::tr("From 1 to 9; 0 keeps the face's own"));
  };
  const auto patches = [&shown](const QString& id, const QString& label) {
    return valueInput(id, label, ValueKind::Unitless, QStringLiteral("0"))
        .withStepMinimum(0.0)
        .withVisible(shown)
        .withTooltip(QObject::tr("The pieces the face is made of this way, up to 100; 0 keeps its own"));
  };
  return {degree(kFit[0], QObject::tr("U Degree")), degree(kFit[1], QObject::tr("V Degree")),
          patches(kFit[2], QObject::tr("U Patches")), patches(kFit[3], QObject::tr("V Patches"))};
}

// The model's fields of the values above 0; why not in `error`.
QJsonObject fitOf(const CommandState& state, Built& error) {
  QJsonObject fit;
  for (std::size_t i = 0; i < kFit.size(); ++i) {
    const double value = state.value(kFit[i]);
    const double most = i < 2 ? kMostDegree : kMostPatches;
    if (!(value >= 0.0 && value <= most) || value != std::floor(value)) {
      error = Built::failure(i < 2 ? QObject::tr("A degree is a whole number from 1 to 9, or 0 for the face's own.")
                                   : QObject::tr("The patches are a whole number from 1 to 100, or 0 for the face's own."),
                             kFit[i]);
      return {};
    }
    if (value > 0.0) {
      fit.insert(kFit[i], static_cast<int>(value));
    }
  }
  return fit;
}

void loadFit(const QJsonObject& fit, CommandState& state) {
  for (const QString& field : kFit) {
    state.setText(field, QString::number(fit.value(field).toInt(0)));
  }
}

// The face's own net, read when it is picked, for the note row.
void readNow(const SelectionItem& face, CommandState& state, const CommandContext& context) {
  QJsonObject now;
  try {
    now = context.queryObject({{QStringLiteral("query"), QStringLiteral("surface_poles")},
                               {QStringLiteral("body"), face.owner},
                               {QStringLiteral("face"), face.name}});
  } catch (const std::exception& failure) {
    qDebug().noquote() << QStringLiteral("Control points of %1 not read: %2")
                              .arg(face.logDescription(), QString::fromUtf8(failure.what()));
  }
  // The counts alone: the points would be carried with every state.
  QJsonObject kept;
  for (const char* field : {"degree", "patches", "net", "trimmed"}) {
    if (now.contains(QLatin1String(field))) {
      kept.insert(QLatin1String(field), now.value(QLatin1String(field)));
    }
  }
  state.setObject(kNow, kept);
}

InputDef nowNote() {
  return noteInput(
      QStringLiteral("own_net"),
      [](const CommandState& state) {
        InputNote note;
        const QJsonObject now = state.object(kNow);
        if (!now.isEmpty() && !state.items(kFace).isEmpty()) {
          const auto pair = [&now](const char* field, int i) {
            return now.value(QLatin1String(field)).toArray().at(i).toInt();
          };
          note.text = QObject::tr("The face has degree %1 by %2 and %3 by %4 patches.")
                          .arg(pair("degree", 0))
                          .arg(pair("degree", 1))
                          .arg(pair("patches", 0))
                          .arg(pair("patches", 1));
        }
        return note;
      },
      nullptr);
}

InputDef faceInput() {
  return selectionInput(kFace, QObject::tr("Face"), SelectKind::Face, 1, 1)
      .withTooltip(QObject::tr("A face of a surface body"))
      .withoutMeshes()
      .withOnPick([](const SelectionItem& item, CommandState& state, const CommandContext& context) {
        readNow(item, state, context);
        // Another face's control points: the moves made so far were not
        // made on them.
        state.setObject(kMoves, {});
        state.setText(kPicked, forms::pickedText(forms::Picked()));
      });
}

void loadFace(const QJsonObject& feature, CommandState& state, const CommandContext& context) {
  const SelectionItem item = itemOf(QJsonObject{{QStringLiteral("body"), feature.value(QStringLiteral("body"))},
                                                {QStringLiteral("face"), feature.value(QStringLiteral("face"))}},
                                    context);
  if (item.isValid()) {
    state.setItems(kFace, {item});
  }
}

// The panels name the face; a feature of the body's only face without a
// name comes from the command interface.
QString unnamedFace(const QJsonObject& feature) {
  return feature.contains(kFace) ? QString()
                                 : QObject::tr("It takes the body's only face without naming it, which the panel "
                                               "cannot show; edit it through the command interface.");
}

// --- Edit Surface

// What the panel and the view share: the net as the model last gave it,
// with the moves, and what was asked for it.
struct Net {
  QString asked;
  int u = 0;
  int v = 0;
  QJsonObject madeOn; // kMadeOn of this net
  bool uClosed = false;
  bool vClosed = false;
  std::vector<forms::Point> before;
  std::vector<forms::Point> moved;
  std::vector<bool> locked;
  QString error;

  bool isEmpty() const { return moved.empty(); }
  // The overlay's vertices count from 1.
  std::optional<std::pair<int, int>> at(qint64 id) const {
    if (id < 1 || id > static_cast<qint64>(moved.size())) {
      return std::nullopt;
    }
    return std::pair(static_cast<int>((id - 1) / v), static_cast<int>((id - 1) % v));
  }
  std::size_t slot(int i, int j) const {
    return static_cast<std::size_t>(i) * static_cast<std::size_t>(v) + static_cast<std::size_t>(j);
  }
  qint64 id(int i, int j) const { return static_cast<qint64>(slot(i, j)) + 1; }
};

// The net as a cage the overlay draws: a vertex for each control point
// (locked ones as corners, squares), an edge for each side of its quads.
forms::Cage cageOf(const Net& net) {
  forms::Cage cage;
  if (net.isEmpty()) {
    return cage;
  }
  cage.name = QStringLiteral("control net");
  for (int i = 0; i < net.u; ++i) {
    for (int j = 0; j < net.v; ++j) {
      forms::Vertex vertex;
      vertex.id = net.id(i, j);
      vertex.at = net.moved[net.slot(i, j)];
      vertex.corner = net.locked[net.slot(i, j)];
      cage.vertices.push_back(vertex);
    }
  }
  const int acrossU = net.uClosed ? net.u : net.u - 1;
  const int acrossV = net.vClosed ? net.v : net.v - 1;
  for (int i = 0; i < acrossU; ++i) {
    for (int j = 0; j < net.v; ++j) {
      forms::Edge edge;
      edge.vertices = {net.id(i, j), net.id((i + 1) % net.u, j)};
      edge.boundary = !net.vClosed && (j == 0 || j == net.v - 1);
      cage.edges.push_back(edge);
    }
  }
  for (int i = 0; i < net.u; ++i) {
    for (int j = 0; j < acrossV; ++j) {
      forms::Edge edge;
      edge.vertices = {net.id(i, j), net.id(i, (j + 1) % net.v)};
      edge.boundary = !net.uClosed && (i == 0 || i == net.u - 1);
      cage.edges.push_back(edge);
    }
  }
  return cage;
}

// The control points a pick takes: itself or its row (Move choice).
QJsonObject targetOf(const Net& net, qint64 id, const QString& takes) {
  const std::optional<std::pair<int, int>> at = net.at(id);
  if (!at) {
    return {};
  }
  QJsonObject target;
  if (takes != kAlongU) {
    target.insert(QStringLiteral("u"), at->first);
  }
  if (takes != kAlongV) {
    target.insert(QStringLiteral("v"), at->second);
  }
  return target;
}

// A move of each target by `by`, with the panel's radius and falloff.
void addMoves(QJsonArray& moves, const std::vector<QJsonObject>& targets, const forms::Point& by,
              const CommandState& state) {
  if (by == forms::Point{}) {
    return;
  }
  const double radius = state.value(kRadius);
  for (QJsonObject move : targets) {
    move.insert(QStringLiteral("offset"), QJsonArray{by[0], by[1], by[2]});
    if (radius > 0.0) {
      move.insert(QStringLiteral("radius"), radius);
      if (state.choice(kFalloff) == QStringLiteral("linear")) {
        move.insert(QStringLiteral("falloff"), QStringLiteral("linear"));
      }
    }
    moves.append(move);
  }
}

std::vector<QJsonObject> pickedTargets(const Net& net, const CommandState& state) {
  std::vector<QJsonObject> targets;
  for (const qint64 id : forms::pickedOf(state.text(kPicked)).vertices) {
    const QJsonObject target = targetOf(net, id, state.choice(kTakes));
    if (!target.isEmpty() && std::find(targets.begin(), targets.end(), target) == targets.end()) {
      targets.push_back(target);
    }
  }
  return targets;
}

forms::Point typedMove(const CommandState& state) {
  forms::Point by{};
  for (std::size_t k = 0; k < 3; ++k) {
    const double value = state.value(kDistances[k]);
    by[k] = std::isfinite(value) ? value : 0.0;
  }
  return by;
}

// The moves made before, then the typed one of the picks.
QJsonArray movesOf(const Net& net, const CommandState& state) {
  QJsonArray moves = state.object(kMoves).value(QStringLiteral("moves")).toArray();
  addMoves(moves, pickedTargets(net, state), typedMove(state), state);
  return moves;
}

// Moves of the same points with the same radius as one: moves add up, in
// any order.
QJsonArray joined(const QJsonArray& moves) {
  std::vector<QJsonObject> out;
  for (const QJsonValue& value : moves) {
    const QJsonObject move = value.toObject();
    const auto same = std::find_if(out.begin(), out.end(), [&move](const QJsonObject& other) {
      QJsonObject a = move;
      QJsonObject b = other;
      a.remove(QStringLiteral("offset"));
      b.remove(QStringLiteral("offset"));
      return a == b;
    });
    if (same == out.end()) {
      out.push_back(move);
      continue;
    }
    const forms::Point a = pointOf(same->value(QStringLiteral("offset")));
    const forms::Point b = pointOf(move.value(QStringLiteral("offset")));
    same->insert(QStringLiteral("offset"), QJsonArray{a[0] + b[0], a[1] + b[1], a[2] + b[2]});
  }
  QJsonArray result;
  for (const QJsonObject& move : out) {
    if (pointOf(move.value(QStringLiteral("offset"))) != forms::Point{}) {
      result.append(move);
    }
  }
  return result;
}

// The moves with the net they were made on: its size, and its degrees and
// patches, which tell apart nets of one size.
void keepMoves(const Net& net, const QJsonArray& moves, CommandState& state) {
  QJsonObject kept = net.madeOn;
  kept.insert(QStringLiteral("moves"), moves);
  state.setObject(kMoves, kept);
}

// The net the moves kept were made on (a design saved before may have its
// size alone), or the one shown.
void addMadeOn(const Net& net, const CommandState& state, QJsonObject& fields) {
  const QJsonObject kept = state.object(kMoves);
  const QJsonObject& from = kept.value(kMadeOn[0]).toArray().size() == 2 ? kept : net.madeOn;
  for (const QString& field : kMadeOn) {
    if (from.value(field).isArray()) {
      fields.insert(field, from.value(field));
    }
  }
}

// The typed distances kept as moves, and back at 0: before other points
// are picked, or the same ones picked otherwise.
void keepTyped(const Net& net, CommandState& state, const std::vector<QJsonObject>& targets) {
  const forms::Point by = typedMove(state);
  if (by != forms::Point{} && !targets.empty()) {
    QJsonArray moves = state.object(kMoves).value(QStringLiteral("moves")).toArray();
    addMoves(moves, targets, by, state);
    keepMoves(net, moves, state);
  }
  for (const QString& key : kDistances) {
    state.setText(key, QStringLiteral("0 mm"));
    state.setExpression(key, QStringLiteral("0 mm"));
    state.setValue(key, 0.0);
  }
}

// The feature's fields but its net and moves; empty with why in `error`.
QJsonObject editFields(const CommandState& state, Built& error) {
  const Selection& face = state.items(kFace);
  if (face.isEmpty()) {
    error = Built::failure(QObject::tr("Select a face of a surface body."), kFace);
    return {};
  }
  QJsonObject fields{{QStringLiteral("body"), face.first().owner}, {kFace, face.first().name}};
  if (state.checked(kRebuild)) {
    const QJsonObject fit = fitOf(state, error);
    if (!error.error.isEmpty()) {
      return {};
    }
    if (!fit.isEmpty()) {
      fields.insert(kRebuild, fit);
    }
  }
  QJsonObject locks;
  for (const QString& side : kSides) {
    if (state.choice(side) != kFree) {
      locks.insert(side, state.choice(side));
    }
  }
  if (state.checked(kTrims)) {
    locks.insert(kTrims, true);
  }
  if (!locks.isEmpty()) {
    fields.insert(QStringLiteral("locks"), locks);
  }
  return fields;
}

// The net with the moves read again where anything asked for changed.
void readNet(Net& net, const CommandState& state, const CommandContext& context) {
  Built error;
  QJsonObject request = editFields(state, error);
  if (request.isEmpty()) {
    net = Net();
    return;
  }
  request.insert(QStringLiteral("query"), QStringLiteral("surface_poles"));
  const QJsonArray moves = joined(movesOf(net, state));
  if (!moves.isEmpty()) {
    addMadeOn(net, state, request);
    request.insert(QStringLiteral("moves"), moves);
  }
  const QString asked = compact(request);
  if (asked == net.asked) {
    return;
  }
  net.asked = asked;
  try {
    const QJsonObject answer = context.queryObject(request);
    const QJsonArray size = answer.value(QStringLiteral("net")).toArray();
    const QJsonArray closed = answer.value(QStringLiteral("closed")).toArray();
    const auto points = [&answer](const char* field) {
      std::vector<forms::Point> out;
      for (const QJsonValue& row : answer.value(QLatin1String(field)).toArray()) {
        for (const QJsonValue& point : row.toArray()) {
          out.push_back(pointOf(point));
        }
      }
      return out;
    };
    Net read;
    read.asked = asked;
    read.u = size.at(0).toInt();
    read.v = size.at(1).toInt();
    for (const QString& field : kMadeOn) {
      read.madeOn.insert(field, answer.value(field));
    }
    read.uClosed = closed.at(0).toBool();
    read.vClosed = closed.at(1).toBool();
    read.before = points("poles");
    read.moved = answer.contains(QStringLiteral("moved")) ? points("moved") : read.before;
    for (const QJsonValue& row : answer.value(QStringLiteral("locked")).toArray()) {
      for (const QJsonValue& one : row.toArray()) {
        read.locked.push_back(one.toBool());
      }
    }
    if (read.moved.size() != static_cast<std::size_t>(read.u) * static_cast<std::size_t>(read.v) ||
        read.locked.size() != read.moved.size()) {
      throw std::runtime_error("the control net is not whole");
    }
    net = std::move(read);
    qDebug().noquote() << QStringLiteral("Surface control net: %1 by %2 points, %3 moves")
                              .arg(net.u)
                              .arg(net.v)
                              .arg(moves.size());
  } catch (const std::exception& failure) {
    // The net drawn stays the last one read; the preview tells why.
    net.error = QString::fromUtf8(failure.what());
    qDebug().noquote() << QStringLiteral("Surface control net not read: %1").arg(net.error);
  }
}

std::optional<gp_Pnt> pickedMiddle(const Net& net, const CommandState& state) {
  const forms::Picked picked = forms::pickedOf(state.text(kPicked));
  forms::Point sum{};
  int count = 0;
  for (const qint64 id : picked.vertices) {
    if (const auto at = net.at(id)) {
      const forms::Point& p = net.moved[net.slot(at->first, at->second)];
      for (std::size_t k = 0; k < 3; ++k) {
        sum[k] += p[k];
      }
      ++count;
    }
  }
  if (count == 0) {
    return std::nullopt;
  }
  // Where the picks are without the typed distances, which the arrows add.
  const forms::Point by = typedMove(state);
  return gp_Pnt(sum[0] / count - by[0], sum[1] / count - by[1], sum[2] / count - by[2]);
}

CommandDef editPolesCommand(const CommandContext& model, DocumentHost& host, const SurfacePoleHooks& hooks) {
  CommandDef def;
  def.id = QString::fromLatin1(kEditSurfaceCommand);
  def.name = QObject::tr("Edit Surface");
  def.icon = QStringLiteral("edit-surface");
  def.tooltip = QObject::tr("Shapes a surface's face by moving its control points");
  def.featureType = QStringLiteral("edit_surface");
  def.surfaceBodiesOnly = true;
  def.keywords = {QStringLiteral("surface"), QStringLiteral("sheet"), QStringLiteral("control points"),
                  QStringLiteral("poles"), QStringLiteral("sculpt")};
  const auto net = std::make_shared<Net>();
  const auto hidden = [](const CommandState&) { return false; };
  const auto hasFace = [](const CommandState& state) { return !state.items(kFace).isEmpty(); };
  const auto hasPicks = [](const CommandState& state) {
    return !forms::pickedOf(state.text(kPicked)).vertices.isEmpty();
  };
  const auto pick = [&host](const forms::Picked& picked) {
    host.chooseInCommand(QString::fromLatin1(kEditSurfaceCommand), kPicked, forms::pickedText(picked));
  };
  const auto distance = [net, hasPicks](int axis, const QString& label) {
    return valueInput(kDistances[static_cast<std::size_t>(axis)], label, ValueKind::Length, QStringLiteral("0 mm"))
        .withVisible(hasPicks)
        .withManipulator([net, axis](const CommandState& state, const CommandContext&) -> std::optional<Manipulator> {
          const std::optional<gp_Pnt> middle = pickedMiddle(*net, state);
          if (!middle) {
            return std::nullopt;
          }
          // Each arrow from where the other two distances put the picks.
          const forms::Point by = typedMove(state);
          const gp_Pnt from(middle->X() + (axis == 0 ? 0.0 : by[0]), middle->Y() + (axis == 1 ? 0.0 : by[1]),
                            middle->Z() + (axis == 2 ? 0.0 : by[2]));
          Manipulator handle = arrow(from, gp_Dir(axis == 0 ? 1 : 0, axis == 1 ? 1 : 0, axis == 2 ? 1 : 0));
          handle.valueBox = true;
          handle.boxAtZero = false;
          handle.color = axis == 0 ? ColorRole::AxisX : axis == 1 ? ColorRole::AxisY : ColorRole::AxisZ;
          return handle;
        });
  };
  const auto lock = [hasFace](std::size_t side, const QString& label) {
    return choiceInput(kSides[side], label, kHolds, kFree)
        .withVisible(hasFace)
        .withTooltip(QObject::tr("What this side keeps: its control points there stay, drawn as squares. A side the face "
                                "is trimmed off has no edge to keep"));
  };
  const auto rebuild = [](const CommandState& state) { return state.checked(kRebuild); };
  const std::array<InputDef, 4> fit = fitInputs(rebuild);
  def.inputs = {
      faceInput(),
      // The picks before this one keep their typed distances as moves.
      textInput(kPicked, QObject::tr("Picked")).withVisible(hidden),
      // A control point let go in the view (forms::dragText).
      textInput(kDrag, QObject::tr("Drag")).withVisible(hidden).withOnChange(
          [net](CommandState& state, const CommandContext&) {
            const std::optional<forms::Drag> drag = forms::dragOf(state.text(kDrag));
            state.setText(kDrag, QString());
            if (!drag) {
              return;
            }
            const std::optional<std::pair<int, int>> at = net->at(drag->vertex);
            if (!at) {
              return;
            }
            keepTyped(*net, state, pickedTargets(*net, state));
            const forms::Point& from = net->moved[net->slot(at->first, at->second)];
            const forms::Point by{drag->at[0] - from[0], drag->at[1] - from[1], drag->at[2] - from[2]};
            QJsonArray moves = state.object(kMoves).value(QStringLiteral("moves")).toArray();
            addMoves(moves, {targetOf(*net, drag->vertex, state.choice(kTakes))}, by, state);
            keepMoves(*net, moves, state);
            forms::Picked picked;
            picked.vertices = {drag->vertex};
            state.setText(kPicked, forms::pickedText(picked));
            qDebug().noquote() << QStringLiteral("Control point u %1, v %2 dragged by %3, %4, %5 mm")
                                      .arg(at->first)
                                      .arg(at->second)
                                      .arg(by[0])
                                      .arg(by[1])
                                      .arg(by[2]);
          }),
      choiceInput(kTakes, QObject::tr("Move"),
                  {{kPoint, QStringLiteral("Control Point")},
                   {kAlongU, QStringLiteral("Row Along U")},
                   {kAlongV, QStringLiteral("Row Along V")}},
                  kPoint)
          .withVisible(hasFace)
          .withTooltip(QObject::tr("Whether a picked control point moves alone or with its row")),
      noteInput(
          QStringLiteral("picks"),
          [hasFace](const CommandState& state) {
            InputNote note;
            if (!hasFace(state)) {
              return note;
            }
            const auto count = forms::pickedOf(state.text(kPicked)).vertices.size();
            if (count == 0) {
              note.text = QObject::tr("Click a control point in the view, or drag one; Ctrl+click adds.");
            } else {
              note.text = QObject::tr("%n control point(s) picked", nullptr, static_cast<int>(count));
              note.actions = {QObject::tr("Clear")};
            }
            return note;
          },
          [pick](int, const CommandState&, const CommandContext&) { pick(forms::Picked()); }),
      distance(0, QObject::tr("X Distance")),
      distance(1, QObject::tr("Y Distance")),
      distance(2, QObject::tr("Z Distance")),
      valueInput(kRadius, QObject::tr("Falloff Radius"), ValueKind::Length, QStringLiteral("0 mm"))
          .withStepMinimum(0.0)
          .withVisible(hasFace)
          .withTooltip(QObject::tr("Control points this near the moved ones follow, less the farther they are")),
      choiceInput(kFalloff, QObject::tr("Falloff"),
                  {{QStringLiteral("smooth"), QStringLiteral("Smooth")},
                   {QStringLiteral("linear"), QStringLiteral("Linear")}},
                  QStringLiteral("smooth"))
          .withVisible([](const CommandState& state) { return state.value(kRadius) > 0.0; }),
      noteInput(
          QStringLiteral("made"),
          [](const CommandState& state) {
            InputNote note;
            const auto count = state.object(kMoves).value(QStringLiteral("moves")).toArray().size();
            if (count > 0) {
              note.text = QObject::tr("%n move(s) made", nullptr, static_cast<int>(count));
              note.actions = {QObject::tr("Undo Last Move"), QObject::tr("Undo All Moves")};
            }
            return note;
          },
          [&host](int action, const CommandState&, const CommandContext&) {
            host.chooseInCommand(QString::fromLatin1(kEditSurfaceCommand), QStringLiteral("undo_moves"),
                                 action == 0 ? QStringLiteral("last") : QStringLiteral("all"));
          }),
      // Hidden: the buttons above.
      textInput(QStringLiteral("undo_moves"), QObject::tr("Undo Moves"))
          .withVisible(hidden)
          .withOnChange([](CommandState& state, const CommandContext&) {
            const QString which = state.text(QStringLiteral("undo_moves"));
            state.setText(QStringLiteral("undo_moves"), QString());
            QJsonObject kept = state.object(kMoves);
            QJsonArray moves = kept.value(QStringLiteral("moves")).toArray();
            if (which == QStringLiteral("last") && moves.size() > 1) {
              moves.removeLast();
              kept.insert(QStringLiteral("moves"), moves);
              state.setObject(kMoves, kept);
            } else if (!which.isEmpty()) {
              state.setObject(kMoves, {});
            }
          }),
      lock(0, QObject::tr("U Start")).withHeading(QObject::tr("Locked Sides")),
      lock(1, QObject::tr("U End")),
      lock(2, QObject::tr("V Start")),
      lock(3, QObject::tr("V End")),
      checkInput(kTrims, QObject::tr("Lock Trimmed Edges"), false)
          .withVisible([](const CommandState& state) {
            return state.checked(kTrims) || state.object(kNow).value(QStringLiteral("trimmed")).toBool();
          })
          .withTooltip(QObject::tr("The edges cut into the face stay, with their tangents and curvature: every "
                                   "control point that shapes them is locked")),
      checkInput(kRebuild, QObject::tr("Rebuild First"), false)
          .withVisible(hasFace)
          .withTooltip(QObject::tr("Gives the face other degrees or patches before the moves, its edges kept")),
      fit[0],
      fit[1],
      fit[2],
      fit[3],
      nowNote(),
  };
  // A pick keeps the typed distances of those before it, whose points the
  // state no longer has: they are remembered here.
  const auto last = std::make_shared<std::vector<QJsonObject>>();
  for (InputDef& input : def.inputs) {
    if (input.id == kPicked) {
      input.withOnChange([net, last](CommandState& state, const CommandContext&) {
        keepTyped(*net, state, *last);
        *last = pickedTargets(*net, state);
      });
    } else if (input.id == kTakes) {
      input.withOnChange([net, last](CommandState& state, const CommandContext&) {
        keepTyped(*net, state, *last);
        *last = pickedTargets(*net, state);
      });
    }
  }
  def.enabled = [&model] { return hasBodies(model); };
  def.init = [net, last](CommandState& state, const CommandContext& context) {
    *net = Net();
    last->clear();
    state.setText(kPicked, forms::pickedText(forms::Picked()));
    if (!state.items(kFace).isEmpty()) {
      readNow(state.items(kFace).first(), state, context);
    }
  };
  def.rolledBack = [net, last](CommandState& state, const CommandContext& context) {
    // The model is at the feature's place now: its face as it was before.
    *net = Net();
    last->clear();
    if (!state.items(kFace).isEmpty()) {
      readNow(state.items(kFace).first(), state, context);
    }
  };
  // Asked with every change of the handles: the net read again where it
  // changed, and drawn. (It is the overlay's; no lines of its own.)
  def.viewLines = [net, last, hooks](const CommandState& state,
                                     const CommandContext& context) -> std::vector<std::vector<gp_Pnt>> {
    readNet(*net, state, context);
    *last = pickedTargets(*net, state);
    if (hooks.show && !state.items(kFace).isEmpty()) {
      hooks.show(state.items(kFace).first(), cageOf(*net), state.text(kPicked));
    }
    return {};
  };
  def.handlesSeenAt = [hooks](const CommandState& state, const CommandContext&) -> std::optional<gp_Trsf> {
    return hooks.placement && !state.items(kFace).isEmpty() ? hooks.placement(state.items(kFace).first())
                                                            : std::nullopt;
  };
  def.ended = [net, hooks](bool) {
    *net = Net();
    if (hooks.ended) {
      hooks.ended();
    }
  };
  def.build = [net](const CommandState& state, const CommandContext&) {
    Built result;
    QJsonObject definition = editFields(state, result);
    if (definition.isEmpty()) {
      return result;
    }
    const double radius = state.value(kRadius);
    if (!(radius >= 0.0)) {
      return Built::failure(QObject::tr("The falloff radius must be 0 or more."), kRadius);
    }
    const QJsonArray moves = joined(movesOf(*net, state));
    if (moves.isEmpty()) {
      return Built::failure(QObject::tr("Move a control point: drag it, or pick it and type a distance."), kFace);
    }
    definition.insert(QStringLiteral("type"), QStringLiteral("edit_surface"));
    addMadeOn(*net, state, definition);
    definition.insert(QStringLiteral("moves"), moves);
    return Built::of(definition);
  };
  def.load = [](const QJsonObject& feature, CommandState& state, const CommandContext& context) {
    loadFace(feature, state, context);
    QJsonObject kept{{QStringLiteral("moves"), feature.value(QStringLiteral("moves"))}};
    for (const QString& field : kMadeOn) {
      if (feature.contains(field)) {
        kept.insert(field, feature.value(field));
      }
    }
    state.setObject(kMoves, kept);
    const QJsonObject locks = feature.value(QStringLiteral("locks")).toObject();
    for (const QString& side : kSides) {
      state.setChoice(side, locks.value(side).toString(kFree));
    }
    state.setChecked(kTrims, locks.value(kTrims).toBool());
    const QJsonObject fit = feature.value(kRebuild).toObject();
    state.setChecked(kRebuild, feature.contains(kRebuild));
    loadFit(fit, state);
  };
  def.canEdit = [](const QJsonObject& feature) { return feature.contains(kFace); };
  def.editRefusal = unnamedFace;
  def.describe = [net](const CommandState& state, const CommandContext&) {
    return QStringLiteral("Added edit surface with %1 move(s)").arg(joined(movesOf(*net, state)).size());
  };
  return def;
}

// --- Rebuild Surface

CommandDef rebuildCommand(const CommandContext& context) {
  CommandDef def;
  def.id = QStringLiteral("surface.rebuild");
  def.name = QObject::tr("Rebuild Surface");
  def.icon = QStringLiteral("rebuild-surface");
  def.tooltip = QObject::tr("Refits a surface's face with other degrees and patches");
  def.featureType = QStringLiteral("rebuild_surface");
  def.surfaceBodiesOnly = true;
  def.keywords = {QStringLiteral("surface"), QStringLiteral("sheet"), QStringLiteral("degree"),
                  QStringLiteral("patches"), QStringLiteral("spans"), QStringLiteral("refit")};
  const std::array<InputDef, 4> fit = fitInputs([](const CommandState&) { return true; });
  const QString borders = QStringLiteral("borders");
  const QString limited = QStringLiteral("limited");
  const QString tolerance = QStringLiteral("tolerance");
  def.inputs = {
      faceInput(),
      nowNote(),
      fit[0],
      fit[1],
      fit[2],
      fit[3],
      choiceInput(borders, QObject::tr("Edges Keep"), kHolds, QStringLiteral("g0"))
          .withTooltip(QObject::tr("What the face keeps along all its edges, trimmed ones too; an edge joined to a face must stay")),
      checkInput(limited, QObject::tr("Limit the Deviation"), true)
          .withTooltip(QObject::tr("Refuses a face farther than the tolerance from the one it replaces")),
      valueInput(tolerance, QObject::tr("Tolerance"), ValueKind::Length, QStringLiteral("0.01 mm"))
          .withStepMinimum(0.0, true)
          .withVisible([limited](const CommandState& state) { return state.checked(limited); })
          .withTooltip(QObject::tr("The farthest the rebuilt face may lie from the face")),
  };
  def.enabled = [&context] { return hasBodies(context); };
  def.init = [](CommandState& state, const CommandContext& model) {
    if (!state.items(kFace).isEmpty()) {
      readNow(state.items(kFace).first(), state, model);
    }
  };
  def.build = [borders, limited, tolerance](const CommandState& state, const CommandContext&) {
    const Selection& face = state.items(kFace);
    if (face.isEmpty()) {
      return Built::failure(QObject::tr("Select a face of a surface body."), kFace);
    }
    Built result;
    QJsonObject definition = fitOf(state, result);
    if (!result.error.isEmpty()) {
      return result;
    }
    if (definition.isEmpty()) {
      return Built::failure(QObject::tr("Give the face a degree or a number of patches."), kFit[0]);
    }
    definition.insert(QStringLiteral("type"), QStringLiteral("rebuild_surface"));
    definition.insert(QStringLiteral("body"), face.first().owner);
    definition.insert(kFace, face.first().name);
    if (state.choice(borders) != kFree) {
      definition.insert(borders, state.choice(borders));
    }
    if (state.checked(limited)) {
      definition.insert(tolerance, state.expression(tolerance));
    }
    return Built::of(definition);
  };
  def.load = [borders, limited, tolerance](const QJsonObject& feature, CommandState& state,
                                           const CommandContext& model) {
    loadFace(feature, state, model);
    loadFit(feature, state);
    state.setChoice(borders, feature.value(borders).toString(kFree));
    state.setChecked(limited, feature.contains(tolerance));
    if (feature.contains(tolerance)) {
      loadValue(state, tolerance, feature.value(tolerance), feature, model);
    }
  };
  def.rolledBack = def.init;
  def.canEdit = [](const QJsonObject& feature) { return feature.contains(kFace); };
  def.editRefusal = unnamedFace;
  def.describe = [borders](const CommandState& state, const CommandContext&) {
    return QStringLiteral("Added rebuild surface (borders %1)").arg(state.choice(borders));
  };
  return def;
}

} // namespace
} // namespace cmd

void registerSurfacePoleCommands(CommandRegistry& registry, const CommandContext& context, DocumentHost& host,
                                 const SurfacePoleHooks& hooks) {
  registry.add(cmd::editPolesCommand(context, host, hooks));
  registry.add(cmd::rebuildCommand(context));
}

} // namespace mitcad
