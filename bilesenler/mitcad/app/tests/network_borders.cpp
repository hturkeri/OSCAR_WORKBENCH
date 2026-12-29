// SPDX-License-Identifier: MIT
// Boundary Surface's Network continuing the faces beside its outer curves,
// on a command state: a continuity and a face beside go to the first and the
// last entry of each way of a network with crossing curves, nothing at G0 or
// without crossing curves, a face of another body is refused naming its
// input; a definition's come back into the inputs, and the rest of the panel
// sees the entries without them, inner entries as they are.
#include "UnitTests.hpp"
#include "commands/NetworkBorders.hpp"
#include "framework/Command.hpp"

#include <cstdio>

#include <QJsonArray>
#include <QJsonObject>
#include <QString>

namespace {

int failures = 0;

void check(bool condition, const char* expression, int line) {
  if (!condition) {
    std::fprintf(stderr, "network_borders.cpp:%d: check failed: %s\n", line, expression);
    ++failures;
  }
}

#define CHECK(expr) check((expr), #expr, __LINE__)

using mitcad::Built;
using mitcad::CommandState;
using mitcad::SelectionItem;
using mitcad::SelectKind;
using namespace mitcad::cmd;

const QString kU = QStringLiteral("u");
const QString kV = QStringLiteral("v");
const QString kFace = QStringLiteral("face");
const QString kContinuity = QStringLiteral("continuity");

SelectionItem edge(const char* name) {
  return {SelectKind::Edge, QStringLiteral("F2.b0"), QString::fromLatin1(name), QStringLiteral("line")};
}

SelectionItem curve(const char* name) {
  return {SelectKind::SketchCurve, QStringLiteral("F1"), QString::fromLatin1(name), QStringLiteral("line")};
}

QJsonObject edgeEntry(const char* name) {
  return {{QStringLiteral("body"), QStringLiteral("F2.b0")},
          {QStringLiteral("edges"), QJsonArray{QString::fromLatin1(name)}}};
}

QJsonObject curveEntry(const char* name) {
  return {{QStringLiteral("sketch"), QStringLiteral("F1")},
          {QStringLiteral("curves"), QJsonArray{QString::fromLatin1(name)}}};
}

CommandState network() {
  CommandState state;
  state.setChoice(QStringLiteral("mode"), QStringLiteral("network"));
  state.setItems(kU, {edge("E1"), curve("c1"), edge("E2")});
  state.setItems(kV, {curve("c2"), curve("c3")});
  return state;
}

QJsonObject definition() {
  return {{kU, QJsonArray{edgeEntry("E1"), curveEntry("c1"), edgeEntry("E2")}},
          {kV, QJsonArray{curveEntry("c2"), curveEntry("c3")}}};
}

void writtenTests() {
  CommandState state = network();
  Built result;
  QJsonObject plain = definition();
  CHECK(addNetworkBorders(plain, state, result));
  CHECK(plain == definition());

  state.setChoice(QStringLiteral("u_first_continuity"), QStringLiteral("g2"));
  state.setItems(QStringLiteral("u_first_face"),
                 {{SelectKind::Face, QStringLiteral("F2.b0"), QStringLiteral("F2:top"), QString()}});
  state.setChoice(QStringLiteral("v_last_continuity"), QStringLiteral("g1"));
  QJsonObject def = definition();
  CHECK(addNetworkBorders(def, state, result));
  const QJsonArray u = def.value(kU).toArray();
  const QJsonArray v = def.value(kV).toArray();
  CHECK(u.size() == 3 && v.size() == 2);
  CHECK(u.first().toObject().value(kContinuity).toString() == QStringLiteral("g2"));
  CHECK(u.first().toObject().value(kFace).toString() == QStringLiteral("F2:top"));
  CHECK(!u.last().toObject().contains(kContinuity));
  CHECK(!v.first().toObject().contains(kContinuity));
  CHECK(v.last().toObject().value(kContinuity).toString() == QStringLiteral("g1"));

  // Back into the inputs, and plain entries for the rest of the panel.
  CommandState loaded;
  loadNetworkBorders(def, loaded);
  CHECK(loaded.choice(QStringLiteral("u_first_continuity")) == QStringLiteral("g2"));
  CHECK(loaded.items(QStringLiteral("u_first_face")).size() == 1);
  CHECK(loaded.choice(QStringLiteral("u_last_continuity")) == QStringLiteral("g0"));
  CHECK(loaded.choice(QStringLiteral("v_last_continuity")) == QStringLiteral("g1"));
  CHECK(withoutNetworkBorders(u) == definition().value(kU).toArray());

  // Without crossing curves nothing is written.
  state.setItems(kV, {});
  QJsonObject oneWay = definition();
  CHECK(addNetworkBorders(oneWay, state, result));
  CHECK(oneWay == definition());
}

void refusedTests() {
  CommandState state = network();
  state.setChoice(QStringLiteral("u_last_continuity"), QStringLiteral("g1"));
  state.setItems(QStringLiteral("u_last_face"),
                 {{SelectKind::Face, QStringLiteral("F3.b0"), QStringLiteral("F3:top"), QString()}});
  Built result;
  QJsonObject def = definition();
  CHECK(!addNetworkBorders(def, state, result));
  CHECK(result.input == QStringLiteral("u_last_face"));

  // An inner curve's continuity stays for the panel to refuse.
  QJsonObject inner = curveEntry("c1");
  inner.insert(kContinuity, QStringLiteral("g1"));
  const QJsonArray kept = withoutNetworkBorders({edgeEntry("E1"), inner, edgeEntry("E2")});
  CHECK(kept.at(1).toObject().contains(kContinuity));
}

void inputTests() {
  const auto inputs = networkBorderInputs();
  CHECK(inputs.size() == 8);
  CHECK(inputs.first().id == QStringLiteral("u_first_continuity"));
}

} // namespace

int networkBordersTests() {
  failures = 0;
  writtenTests();
  refusedTests();
  inputTests();
  return failures;
}
MITCAD_UNIT_TEST(networkBordersTests);
