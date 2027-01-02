// SPDX-License-Identifier: MIT
// Face Blend (the SURFACE tab's CREATE group; mihad-additions.md "Face Blend and
// Deform Body", app/command-notes/mihad-additions.md the same): a ball rolled between two faces,
// or two chains of faces, that need not share an edge.
#include <algorithm>
#include <utility>
#include <vector>

#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QString>

#include "../framework/CommandRegistry.hpp"
#include "CommandSupport.hpp"
#include "Commands.hpp"

// The labels of this file's fixed choices for the catalogues: the panel
// looks them up in the context Choice (mitcad#2737).
[[maybe_unused]] static const char* const kFaceBlendChoiceNames[] = {
    QT_TRANSLATE_NOOP("Choice", "Automatic"), QT_TRANSLATE_NOOP("Choice", "Front"),
    QT_TRANSLATE_NOOP("Choice", "Back"),      QT_TRANSLATE_NOOP("Choice", "Constant"),
    QT_TRANSLATE_NOOP("Choice", "Law"),       QT_TRANSLATE_NOOP("Choice", "Arc"),
    QT_TRANSLATE_NOOP("Choice", "Conic"),
};

namespace mitcad {
namespace cmd {
namespace {

const QString kFirst = QStringLiteral("first");
const QString kSecond = QStringLiteral("second");
const QString kFirstSide = QStringLiteral("first_side");
const QString kSecondSide = QStringLiteral("second_side");
const QString kSize = QStringLiteral("size");
const QString kConstant = QStringLiteral("constant");
const QString kLaw = QStringLiteral("law");
const QString kRadius = QStringLiteral("radius");
const QString kPosition = QStringLiteral("position");
const QString kSmooth = QStringLiteral("smooth");
const QString kReverse = QStringLiteral("reverse");
const QString kSection = QStringLiteral("section");
const QString kConic = QStringLiteral("conic");
const QString kRho = QStringLiteral("rho");
const QString kTrim = QStringLiteral("trim");
const QString kStitch = QStringLiteral("stitch");
const QString kAuto = QStringLiteral("auto");

const Choices kBallSides = {{kAuto, QStringLiteral("Automatic")},
                            {QStringLiteral("front"), QStringLiteral("Front")},
                            {QStringLiteral("back"), QStringLiteral("Back")}};

QString lawKey(int row, const QString& id) { return CommandState::rowKey(kLaw, row, id); }

InputDef sideInput(const QString& id, const QString& label) {
  return choiceInput(id, label, kBallSides, kAuto)
      .withTooltip(QObject::tr("The side of the faces the ball rolls on; Automatic: the one toward the other faces"));
}

// {"body", "faces", "side"} of a side's picks; empty with why in `error`.
QJsonObject sideOf(const CommandState& state, const QString& faces, const QString& side, Built& error) {
  const Selection& picked = state.items(faces);
  if (picked.isEmpty()) {
    error = Built::failure(faces == kFirst ? QObject::tr("Select the first faces of the blend.")
                                           : QObject::tr("Select the second faces of the blend."),
                           faces);
    return {};
  }
  const QString body = oneBody(picked, error, faces);
  if (body.isEmpty()) {
    return {};
  }
  QJsonObject out{{QStringLiteral("body"), body}, {QStringLiteral("faces"), names(picked, SelectKind::Face)}};
  if (state.choice(side) != kAuto) {
    out.insert(QStringLiteral("side"), state.choice(side));
  }
  return out;
}

void loadSide(const QJsonObject& from, CommandState& state, const QString& faces, const QString& side,
              const CommandContext& context) {
  Selection picked;
  for (const QJsonValue& face : from.value(QStringLiteral("faces")).toArray()) {
    const SelectionItem item = itemOf(QJsonObject{{QStringLiteral("body"), from.value(QStringLiteral("body"))},
                                                  {QStringLiteral("face"), face}},
                                      context);
    if (item.isValid()) {
      picked.append(item);
    }
  }
  state.setItems(faces, picked);
  state.setChoice(side, from.value(QStringLiteral("side")).toString(kAuto));
}

CommandDef faceBlendCommand(const CommandContext& context) {
  CommandDef def;
  def.id = QStringLiteral("surface.face_blend");
  def.name = QObject::tr("Face Blend");
  def.icon = QStringLiteral("face-blend");
  def.tooltip = QObject::tr("Rolls a ball between two faces, or chains of faces, that need not share an edge");
  def.featureType = QStringLiteral("face_blend");
  def.keywords = {QStringLiteral("surface"), QStringLiteral("sheet"), QStringLiteral("fillet"),
                  QStringLiteral("rolling ball"), QStringLiteral("round"), QStringLiteral("conic")};
  const auto constant = [](const CommandState& state) { return state.choice(kSize) == kConstant; };
  const auto byLaw = [](const CommandState& state) { return state.choice(kSize) == kLaw; };
  const QString chain = QObject::tr("One face, or faces beside each other that are tangent where the ball passes");
  def.inputs = {
      selectionInput(kFirst, QObject::tr("First Faces"), SelectKind::Face, 1, 0).withoutMeshes().withTooltip(chain),
      sideInput(kFirstSide, QObject::tr("First Side")),
      selectionInput(kSecond, QObject::tr("Second Faces"), SelectKind::Face, 1, 0).withoutMeshes().withTooltip(chain),
      sideInput(kSecondSide, QObject::tr("Second Side")),
      choiceInput(kSize, QObject::tr("Radius Type"),
                  {{kConstant, QStringLiteral("Constant")}, {kLaw, QStringLiteral("Law")}}, kConstant),
      valueInput(kRadius, QObject::tr("Radius"), ValueKind::Length, QStringLiteral("5 mm"))
          .withStepMinimum(0.0, true)
          .withVisible(constant),
      listInput(kLaw, QObject::tr("Radii"),
                {valueInput(kPosition, QObject::tr("Position"), ValueKind::Unitless, QStringLiteral("0.5"))
                     .withStepMinimum(0.0)
                     .withTooltip(QObject::tr("Where along the ball's path, 0 at its start to 1 at its end")),
                 valueInput(kRadius, QObject::tr("Radius"), ValueKind::Length, QStringLiteral("5 mm"))
                     .withStepMinimum(0.0, true)},
                QObject::tr("Add Radius"), QObject::tr("Radius %1"), 2)
          .withVisible(byLaw),
      checkInput(kSmooth, QObject::tr("Smooth"), false)
          .withVisible(byLaw)
          .withTooltip(QObject::tr("The radius changes softly between two positions, level at each, not evenly")),
      flipInput(kReverse, QObject::tr("Reverse"))
          .withVisible(byLaw)
          .withTooltip(QObject::tr("Counts the positions from the other end of the path")),
      choiceInput(kSection, QObject::tr("Section"),
                  {{QStringLiteral("arc"), QStringLiteral("Arc")}, {kConic, QStringLiteral("Conic")}},
                  QStringLiteral("arc")),
      valueInput(kRho, QObject::tr("Rho"), ValueKind::Unitless, QStringLiteral("0.5"))
          .withStepMinimum(0.0, true)
          .withVisible([](const CommandState& state) { return state.choice(kSection) == kConic; })
          .withTooltip(QObject::tr("Between 0 (flat) and 1 (sharp); 0.5: a parabola")),
      checkInput(kTrim, QObject::tr("Trim Faces"), true)
          .withTooltip(QObject::tr("Cuts the faces along the blend; surface bodies only")),
      checkInput(kStitch, QObject::tr("Stitch"), true)
          .withVisible([](const CommandState& state) { return state.checked(kTrim); })
          .withTooltip(QObject::tr("Makes the cut faces and the blend one body, the first faces'")),
  };
  def.enabled = [&context] { return hasBodies(context); };
  def.init = [](CommandState& state, const CommandContext&) {
    if (state.rows(kLaw) >= 2) {
      state.setText(lawKey(0, kPosition), QStringLiteral("0"));
      state.setText(lawKey(1, kPosition), QStringLiteral("1"));
    }
  };
  def.build = [](const CommandState& state, const CommandContext&) {
    Built result;
    const QJsonObject first = sideOf(state, kFirst, kFirstSide, result);
    if (first.isEmpty()) {
      return result;
    }
    const QJsonObject second = sideOf(state, kSecond, kSecondSide, result);
    if (second.isEmpty()) {
      return result;
    }
    QJsonObject definition{{QStringLiteral("type"), QStringLiteral("face_blend")}, {kFirst, first}, {kSecond, second}};
    if (state.choice(kSize) == kLaw) {
      // In the order of their positions, as the feature has them: a row is
      // added below the others wherever it lies.
      std::vector<std::pair<double, QString>> radii;
      for (int i = 0; i < state.rows(kLaw); ++i) {
        const double position = state.value(lawKey(i, kPosition));
        if (!(position >= 0.0 && position <= 1.0)) {
          return Built::failure(QObject::tr("Radius %1: the position must be from 0 to 1.").arg(i + 1),
                                lawKey(i, kPosition));
        }
        if (std::any_of(radii.begin(), radii.end(), [position](const auto& other) { return other.first == position; })) {
          return Built::failure(QObject::tr("Position %1 is given twice.").arg(number(position)), lawKey(i, kPosition));
        }
        radii.emplace_back(position, state.expression(lawKey(i, kRadius)));
      }
      std::sort(radii.begin(), radii.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
      QJsonArray law;
      for (const auto& [position, radius] : radii) {
        law.append(QJsonObject{{kPosition, position}, {kRadius, radius}});
      }
      definition.insert(kLaw, law);
      if (state.checked(kSmooth)) {
        definition.insert(kSmooth, true);
      }
      if (state.checked(kReverse)) {
        definition.insert(kReverse, true);
      }
    } else {
      definition.insert(kRadius, state.expression(kRadius));
    }
    if (state.choice(kSection) == kConic) {
      const double rho = state.value(kRho);
      if (!(rho > 0.0 && rho < 1.0)) {
        return Built::failure(QObject::tr("Rho must lie between 0 and 1."), kRho);
      }
      definition.insert(kRho, state.expression(kRho));
    }
    if (state.checked(kTrim)) {
      definition.insert(kTrim, true);
      if (state.checked(kStitch)) {
        definition.insert(kStitch, true);
      }
    }
    return Built::of(definition);
  };
  def.load = [](const QJsonObject& feature, CommandState& state, const CommandContext& model) {
    loadSide(feature.value(kFirst).toObject(), state, kFirst, kFirstSide, model);
    loadSide(feature.value(kSecond).toObject(), state, kSecond, kSecondSide, model);
    const QJsonArray law = feature.value(kLaw).toArray();
    state.setChoice(kSize, law.isEmpty() ? kConstant : kLaw);
    if (law.isEmpty()) {
      loadValue(state, kRadius, feature.value(kRadius), feature, model);
    } else {
      state.setRows(kLaw, static_cast<int>(law.size()));
      for (int i = 0; i < static_cast<int>(law.size()); ++i) {
        const QJsonObject at = law.at(i).toObject();
        state.setText(lawKey(i, kPosition), number(at.value(kPosition).toDouble()));
        loadValue(state, lawKey(i, kRadius), at.value(kRadius), feature, model);
      }
    }
    state.setChecked(kSmooth, feature.value(kSmooth).toBool());
    state.setChecked(kReverse, feature.value(kReverse).toBool());
    state.setChoice(kSection, feature.contains(kRho) ? kConic : QStringLiteral("arc"));
    if (feature.contains(kRho)) {
      loadCount(state, kRho, feature.value(kRho), feature, model);
    }
    state.setChecked(kTrim, feature.value(kTrim).toBool());
    state.setChecked(kStitch, feature.value(kStitch).toBool());
  };
  def.describe = [](const CommandState& state, const CommandContext&) {
    return QStringLiteral("Added face blend of %1 and %2 face(s), radius %3")
        .arg(state.items(kFirst).size())
        .arg(state.items(kSecond).size())
        .arg(state.choice(kSize));
  };
  return def;
}

} // namespace
} // namespace cmd

void registerFaceBlendCommands(CommandRegistry& registry, const CommandContext& context) {
  registry.add(cmd::faceBlendCommand(context));
}

} // namespace mitcad
