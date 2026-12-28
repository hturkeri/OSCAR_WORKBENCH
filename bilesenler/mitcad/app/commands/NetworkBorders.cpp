// SPDX-License-Identifier: MIT
#include "NetworkBorders.hpp"

#include <QObject>
#include <QString>

namespace mitcad::cmd {
namespace {

const QString kContinuityField = QStringLiteral("continuity");
const QString kFaceField = QStringLiteral("face");
const QString kG0 = QStringLiteral("g0");
const QString kU = QStringLiteral("u");
const QString kV = QStringLiteral("v");

// One outer curve of a network: the first or the last of one way.
struct Border {
  const QString* way;
  bool last;

  QString input(const QString& field) const {
    return QStringLiteral("%1_%2_%3").arg(*way, last ? QStringLiteral("last") : QStringLiteral("first"), field);
  }
  // Its pick, none while the network is not one with crossing curves.
  const SelectionItem* pick(const CommandState& state) const {
    if (state.choice(QStringLiteral("mode")) != QStringLiteral("network") || state.items(kU).size() < 2 ||
        state.items(kV).size() < 2) {
      return nullptr;
    }
    const Selection& picks = state.items(*way);
    return last ? &picks.last() : &picks.first();
  }
};

constexpr int kBorderCount = 4;
const Border kBorders[kBorderCount] = {{&kU, false}, {&kU, true}, {&kV, false}, {&kV, true}};

QString continuityLabel(int border) {
  switch (border) {
  case 0:
    return QObject::tr("First Curve One Way");
  case 1:
    return QObject::tr("Last Curve One Way");
  case 2:
    return QObject::tr("First Crossing Curve");
  default:
    return QObject::tr("Last Crossing Curve");
  }
}

} // namespace

QVector<InputDef> networkBorderInputs() {
  QVector<InputDef> inputs;
  for (int i = 0; i < kBorderCount; ++i) {
    const Border border = kBorders[i];
    inputs.append(
        choiceInput(border.input(kContinuityField), continuityLabel(i),
                    {{kG0, QStringLiteral("G0 (through the edges)")},
                     {QStringLiteral("g1"), QStringLiteral("G1 (tangent)")},
                     {QStringLiteral("g2"), QStringLiteral("G2 (curvature)")}},
                    kG0)
            .withTooltip(QObject::tr("How the surface meets the face beside this curve, or the plane of its sketch "
                                     "(G1); the curves that cross it must leave it along that face"))
            .withVisible([border](const CommandState& state) { return border.pick(state) != nullptr; }));
    inputs.append(selectionInput(border.input(kFaceField), QObject::tr("Face Beside"), SelectKind::Face, 0, 1)
                      .withTooltip(QObject::tr("For an edge between two faces: the face the surface continues"))
                      .withoutMeshes()
                      .withVisible([border](const CommandState& state) {
                        const SelectionItem* const pick = border.pick(state);
                        return pick != nullptr && pick->kind == SelectKind::Edge &&
                               state.choice(border.input(kContinuityField)) != kG0;
                      }));
  }
  return inputs;
}

bool addNetworkBorders(QJsonObject& def, const CommandState& state, Built& result) {
  for (const Border& border : kBorders) {
    const SelectionItem* const pick = border.pick(state);
    const QString continuity = state.choice(border.input(kContinuityField));
    if (pick == nullptr || continuity.isEmpty() || continuity == kG0) {
      continue;
    }
    QJsonArray curves = def.value(*border.way).toArray();
    if (curves.isEmpty()) {
      continue;
    }
    const qsizetype at = border.last ? curves.size() - 1 : 0;
    QJsonObject curve = curves.at(at).toObject();
    curve.insert(kContinuityField, continuity);
    const Selection& face = state.items(border.input(kFaceField));
    if (pick->kind == SelectKind::Edge && !face.isEmpty()) {
      if (face.first().owner != pick->owner) {
        result = Built::failure(QObject::tr("The face beside must be of the edge's body."), border.input(kFaceField));
        return false;
      }
      curve.insert(kFaceField, face.first().name);
    }
    curves.replace(at, curve);
    def.insert(*border.way, curves);
  }
  return true;
}

void loadNetworkBorders(const QJsonObject& feature, CommandState& state) {
  for (const Border& border : kBorders) {
    const QJsonArray curves = feature.value(*border.way).toArray();
    if (curves.isEmpty()) {
      continue;
    }
    const QJsonObject curve = (border.last ? curves.last() : curves.first()).toObject();
    state.setChoice(border.input(kContinuityField), curve.value(kContinuityField).toString(kG0));
    const QString face = curve.value(kFaceField).toString();
    if (!face.isEmpty()) {
      state.setItems(border.input(kFaceField),
                     {{SelectKind::Face, curve.value(QStringLiteral("body")).toString(), face, QString()}});
    }
  }
}

QJsonArray withoutNetworkBorders(const QJsonArray& curves) {
  QJsonArray plain;
  for (qsizetype i = 0; i < curves.size(); ++i) {
    QJsonObject curve = curves.at(i).toObject();
    if (i == 0 || i + 1 == curves.size()) {
      curve.remove(kContinuityField);
      curve.remove(kFaceField);
    }
    plain.append(curve);
  }
  return plain;
}

} // namespace mitcad::cmd
