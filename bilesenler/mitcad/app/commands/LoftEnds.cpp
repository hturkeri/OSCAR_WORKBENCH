// SPDX-License-Identifier: MIT
#include "LoftEnds.hpp"

#include <QJsonArray>
#include <QObject>

namespace mitcad::cmd {
namespace {

// The state's object holding an end as the edited loft had it.
QString keptKey(const QString& endKey) { return endKey + QStringLiteral("_kept"); }

// The keys the panel writes from its own inputs (addLoftEnds).
bool panelWrites(const QString& key) {
  return key == QStringLiteral("type") || key == QStringLiteral("weight") || key == QStringLiteral("angle") ||
         key == QStringLiteral("face");
}

} // namespace

void keepLoftEnd(CommandState& state, const QString& endKey, const QJsonObject& end) {
  state.setObject(keptKey(endKey), end);
}

void addKeptLoftEnd(QJsonObject& end, const CommandState& state, const QString& endKey) {
  const QJsonObject kept = state.object(keptKey(endKey));
  const QString type = end.value(QStringLiteral("type")).toString();
  if (kept.isEmpty() || type.isEmpty() || kept.value(QStringLiteral("type")).toString() != type) {
    return;
  }
  for (auto it = kept.constBegin(); it != kept.constEnd(); ++it) {
    if (!panelWrites(it.key()) && !end.contains(it.key())) {
      end.insert(it.key(), it.value());
    }
  }
}

const QVector<QPair<QString, QString>>& loftEndChoices(const CommandState& state, bool last) {
  using Choices = QVector<QPair<QString, QString>>;
  static const QString perpendicular = QStringLiteral("perpendicular");
  static const Choices profileEnds = {{QStringLiteral("free"), QStringLiteral("Free")},
                                      {QStringLiteral("direction"), QStringLiteral("Direction")},
                                      {perpendicular, QStringLiteral("Perpendicular to Face")}};
  static const Choices faceEnds = {{QStringLiteral("free"), QStringLiteral("Free")},
                                   {QStringLiteral("tangent"), QStringLiteral("Tangent")},
                                   {QStringLiteral("smooth"), QStringLiteral("Smooth")},
                                   {perpendicular, QStringLiteral("Perpendicular to Face")}};
  static const Choices pointEnds = {{QStringLiteral("point_sharp"), QStringLiteral("Point Sharp")},
                                    {QStringLiteral("point_tangent"), QStringLiteral("Point Tangent")}};
  // A chain of a body's edges (Surface Loft's): the model's
  // EndCondition::fits takes what a face takes there, Tangent and Smooth
  // to the faces beside the edges.
  static const Choices edgeEnds = {{QStringLiteral("free"), QStringLiteral("Free")},
                                   {QStringLiteral("tangent"), QStringLiteral("Tangent")},
                                   {QStringLiteral("smooth"), QStringLiteral("Smooth")},
                                   {perpendicular, QStringLiteral("Perpendicular to Face")}};
  const Selection& sections = state.items(QStringLiteral("sections"));
  if (sections.isEmpty()) {
    return profileEnds;
  }
  const SelectionItem& section = last ? sections.last() : sections.first();
  switch (section.kind) {
  case SelectKind::Profile:
  case SelectKind::SketchCurve: // Surface Loft's (mitcad#2345)
    return profileEnds;
  case SelectKind::Face:
    return faceEnds;
  case SelectKind::Edge:
    return edgeEnds;
  default:
    return pointEnds;
  }
}

void settleLoftEnds(CommandState& state) {
  const QString free = QStringLiteral("free");
  for (const bool last : {false, true}) {
    const QString key = last ? QStringLiteral("end_condition") : QStringLiteral("start_condition");
    const QString chosen = state.choice(key);
    bool takesFree = false;
    bool takesChosen = false;
    for (const auto& choice : loftEndChoices(state, last)) {
      takesFree = takesFree || choice.first == free;
      takesChosen = takesChosen || choice.first == chosen;
    }
    if (takesFree && !takesChosen) {
      state.setChoice(key, free);
    }
  }
}

bool loftEndContinuesEdges(const CommandState& state, bool last) {
  const Selection& sections = state.items(QStringLiteral("sections"));
  if (sections.isEmpty() || (last ? sections.last() : sections.first()).kind != SelectKind::Edge) {
    return false;
  }
  const QString condition = state.choice(last ? QStringLiteral("end_condition") : QStringLiteral("start_condition"));
  return condition == QStringLiteral("tangent") || condition == QStringLiteral("smooth");
}

bool addLoftFacesBeside(QJsonObject& def, const CommandState& state, Built& result) {
  const QString face = QStringLiteral("face");
  for (const bool last : {false, true}) {
    const QString input = last ? QStringLiteral("end_face") : QStringLiteral("start_face");
    const Selection& picked = state.items(input);
    QJsonArray sections = def.value(QStringLiteral("sections")).toArray();
    if (picked.isEmpty() || sections.isEmpty() || !loftEndContinuesEdges(state, last)) {
      continue;
    }
    const qsizetype at = last ? sections.size() - 1 : 0;
    QJsonObject section = sections.at(at).toObject();
    if (section.value(QStringLiteral("body")).toString() != picked.first().owner) {
      result = Built::failure(QObject::tr("The face beside must be of the edges' body."), input);
      return false;
    }
    section.insert(face, picked.first().name);
    sections.replace(at, section);
    def.insert(QStringLiteral("sections"), sections);
  }
  return true;
}

void loadLoftFacesBeside(const QJsonObject& feature, CommandState& state) {
  const QJsonArray sections = feature.value(QStringLiteral("sections")).toArray();
  for (const bool last : {false, true}) {
    if (sections.isEmpty()) {
      return;
    }
    const QString input = last ? QStringLiteral("end_face") : QStringLiteral("start_face");
    const QJsonObject section = (last ? sections.last() : sections.first()).toObject();
    const QString face = section.value(QStringLiteral("face")).toString();
    if (section.value(QStringLiteral("type")).toString() == QStringLiteral("edges") && !face.isEmpty() &&
        state.items(input).isEmpty()) {
      state.setItems(input, {{SelectKind::Face, section.value(QStringLiteral("body")).toString(), face, QString()}});
    }
  }
}

} // namespace mitcad::cmd
