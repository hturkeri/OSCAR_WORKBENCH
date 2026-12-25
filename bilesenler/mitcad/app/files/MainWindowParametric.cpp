// SPDX-License-Identifier: MIT
// Make Parametric (app/COMMANDS.md "Make Parametric"): the selected bodies,
// or all solids of the design, made again as dimensioned sketches, features
// and parameters by the model's make_parametric, one undo step; then its
// report, body by body.
#include "../MainWindow.hpp"

#include <QJsonArray>
#include <QtLogging>

#include "../commands/CommandSupport.hpp"
#include "../framework/Dialogs.hpp"
#include "../framework/Json.hpp"
#include "../print/ImportDetailsDialog.hpp"

namespace mitcad {

CommandDef MainWindow::makeParametricCommand() {
  CommandDef def;
  def.id = QStringLiteral("solid.make_parametric");
  def.name = tr("Make Parametric");
  def.icon = QStringLiteral("parameters");
  def.tooltip = tr("Makes imported bodies again as sketches, features and parameters");
  def.keywords = {QStringLiteral("feature recognition"), QStringLiteral("recognize"), QStringLiteral("step"),
                  QStringLiteral("import"),              QStringLiteral("combustor"), QStringLiteral("swirler"),
                  QStringLiteral("liner"),               QStringLiteral("vanes"),     QStringLiteral("holes")};
  def.kind = CommandDef::Kind::Action;
  def.enabled = [this] { return cmd::hasBodies(*this); };
  def.disabledReason = [] { return tr("the design has no bodies"); };
  def.run = [this] { makeParametric(); };
  return def;
}

void MainWindow::makeParametric() {
  QJsonArray bodies;
  for (const SelectionItem& item : std::as_const(m_selection)) {
    if (item.kind == SelectKind::Body && !bodies.contains(item.owner)) {
      bodies.append(item.owner);
    }
  }
  QJsonObject command{{QStringLiteral("cmd"), QStringLiteral("make_parametric")}};
  if (!bodies.isEmpty()) {
    command.insert(QStringLiteral("bodies"), bodies);
  }
  QJsonObject result;
  if (!runModelCommand(command, &result)) {
    return;
  }
  const QJsonObject report = result.value(QStringLiteral("report")).toObject();
  PrintImportSummary summary;
  summary.details = result.value(QStringLiteral("text")).toString().trimmed();
  int made = 0;
  int partly = 0;
  int plain = 0;
  const auto texts = [](const QJsonValue& list) {
    QStringList lines;
    for (const QJsonValue& line : list.toArray()) {
      lines << line.toString();
    }
    return lines;
  };
  for (const QJsonValue& value : report.value(QStringLiteral("bodies")).toArray()) {
    const QJsonObject body = value.toObject();
    const QString outcome = body.value(QStringLiteral("result")).toString();
    const int copies = body.value(QStringLiteral("copies")).toInt(1);
    QStringList lines;
    if (outcome == QLatin1String("plain")) {
      plain += copies;
      lines << tr("Stays as imported: %1").arg(body.value(QStringLiteral("reason")).toString());
    } else {
      (outcome == QLatin1String("parametric") ? made : partly) += copies;
      lines << tr("Volume differs by %1 %")
                   .arg(100.0 * body.value(QStringLiteral("difference")).toDouble(), 0, 'g', 2);
    }
    for (const QJsonValue& item : body.value(QStringLiteral("features")).toArray()) {
      const QJsonObject feature = item.toObject();
      lines << QStringLiteral("%1 × %2").arg(feature.value(QStringLiteral("name")).toString()).arg(
          feature.value(QStringLiteral("count")).toInt());
    }
    const int loose = static_cast<int>(body.value(QStringLiteral("loose")).toArray().size());
    if (loose > 0) {
      lines << tr("%n place(s) not recognized, kept as plain solids", nullptr, loose);
    }
    lines << texts(body.value(QStringLiteral("notes")));
    summary.sections.append({body.value(QStringLiteral("name")).toString(), lines});
  }
  summary.title = tr("%1 bodies parametric, %2 partly, %3 as imported; %4 parameters")
                      .arg(made)
                      .arg(partly)
                      .arg(plain)
                      .arg(report.value(QStringLiteral("parameters")).toInt());
  qInfo().noquote() << QStringLiteral("Make Parametric: %1 parametric, %2 partly, %3 plain, %4 parameters")
                           .arg(made)
                           .arg(partly)
                           .arg(plain)
                           .arg(report.value(QStringLiteral("parameters")).toInt());
  ImportDetailsDialog::showReport(summary, this, tr("Make Parametric"));
}

} // namespace mitcad
