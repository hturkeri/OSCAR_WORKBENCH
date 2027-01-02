// SPDX-License-Identifier: MIT
// Make Parametric (app/COMMANDS.md "Make Parametric"): the selected bodies,
// or all solids of the design, made again as dimensioned sketches, features
// and parameters by the model's make_parametric, one undo step; then its
// report, body by body. It runs as every model command does, as a job of
// the model's worker (MainWindowJobs.cpp): the progress dialog shows the
// body and the phase the conversion is at and the seconds of its time, and
// its Cancel leaves the design as it was. When the time is over the bodies
// are ended with what was recognized, and the report says so.
#include "../MainWindow.hpp"

#include <QJsonArray>
#include <QLocale>
#include <QtLogging>

#include "../commands/CommandSupport.hpp"
#include "../framework/Dialogs.hpp"
#include "../framework/Json.hpp"
#include "../print/ImportDetailsDialog.hpp"

namespace mitcad {
namespace {

// The seconds a conversion may take: MITCAD_MAKE_PARAMETRIC_SECONDS (0 for
// no limit), ten minutes without it.
double makeParametricSeconds() {
  bool ok = false;
  const double seconds = qEnvironmentVariable("MITCAD_MAKE_PARAMETRIC_SECONDS").toDouble(&ok);
  return ok && seconds >= 0.0 ? seconds : 600.0;
}

} // namespace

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
  command.insert(QStringLiteral("seconds"), makeParametricSeconds());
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
  int late = 0;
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
      //: Make Parametric's report: %1 how far the new body's volume is from the imported one's, in percent.
      lines << tr("Volume differs by %1 %")
                   .arg(QLocale().toString(100.0 * body.value(QStringLiteral("difference")).toDouble(), 'g', 2));
    }
    for (const QJsonValue& item : body.value(QStringLiteral("features")).toArray()) {
      const QJsonObject feature = item.toObject();
      const QString row = QStringLiteral("%1 × %2").arg(feature.value(QStringLiteral("name")).toString()).arg(
          feature.value(QStringLiteral("count")).toInt());
      const QString tier = feature.value(QStringLiteral("tier")).toString();
      lines << (tier.isEmpty() || tier == QLatin1String("exact") ? row : QStringLiteral("%1 (%2)").arg(row, tier));
    }
    for (const QJsonValue& item : body.value(QStringLiteral("fallbacks")).toArray()) {
      const QJsonObject fallback = item.toObject();
      lines << tr("%1: %2 (%3)")
                   .arg(fallback.value(QStringLiteral("what")).toString(),
                        fallback.value(QStringLiteral("to")).toString(),
                        fallback.value(QStringLiteral("why")).toString());
    }
    const int loose = static_cast<int>(body.value(QStringLiteral("loose")).toArray().size());
    if (loose > 0) {
      lines << tr("%n place(s) not recognized, kept as plain solids", nullptr, loose);
    }
    lines << texts(body.value(QStringLiteral("notes")));
    if (body.value(QStringLiteral("out_of_time")).toBool()) {
      ++late;
      //: Make Parametric's report: %1 the seconds a body was given.
      lines << tr("Its time (%1 s) was not enough")
                   .arg(QLocale().toString(body.value(QStringLiteral("budget")).toDouble(), 'f', 0));
    }
    //: Make Parametric's report: %1 the seconds a body took.
    lines << tr("Took %1 s").arg(QLocale().toString(body.value(QStringLiteral("seconds")).toDouble(), 'f', 1));
    summary.sections.append({body.value(QStringLiteral("name")).toString(), lines});
  }
  const int parameters = report.value(QStringLiteral("parameters")).toInt();
  //: Make Parametric's report title: %1 the bodies made of features ("3 bodies parametric"), %2 and %3 the numbers
  //: of bodies made in part and left as imported, %4 the parameters ("95 parameters").
  summary.title = tr("%1, %2 partly, %3 as imported; %4")
                      .arg(tr("%n body(ies) parametric", nullptr, made), QLocale().toString(partly),
                           QLocale().toString(plain), tr("%n parameter(s)", nullptr, parameters));
  if (late > 0) {
    //: Make Parametric's report title: %1 the title so far, %2 the bodies whose time was not enough.
    summary.title =
        tr("%1; %2").arg(summary.title, tr("the time was not enough for %n body(ies)", nullptr, late));
  }
  qInfo().noquote() << QStringLiteral("Make Parametric: %1 parametric, %2 partly, %3 plain, %4 parameters")
                           .arg(made)
                           .arg(partly)
                           .arg(plain)
                           .arg(parameters);
  ImportDetailsDialog::showReport(summary, this, tr("Make Parametric"));
}

} // namespace mitcad
