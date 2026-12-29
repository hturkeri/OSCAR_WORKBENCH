// SPDX-License-Identifier: MIT
#include "SurfaceInspections.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <utility>
#include <vector>

#include <QObject>
#include <QRegularExpression>

#include "../framework/LengthUnits.hpp"

namespace mitcad {
namespace {

const QString kHighlight = QStringLiteral("highlight");
const QString kSections = QStringLiteral("section_curvature");
const QString kDeviation = QStringLiteral("surface_deviation");

// A number with `decimals` decimals, never "-0.0".
QString fixed(double value, int decimals) {
  QString text = QString::number(value, 'f', decimals);
  if (text.startsWith(QLatin1Char('-')) && text.toDouble() == 0.0) {
    text.remove(0, 1);
  }
  return text;
}

// To four significant digits.
QString significant(double value) {
  return value == 0.0 || !std::isfinite(value) ? QStringLiteral("0") : QString::number(value, 'g', 4);
}

double number(const QJsonObject& object, const char* key) { return object.value(QLatin1String(key)).toDouble(); }

// A length in the design's unit, "2.5 mm" in a mm design.
QString lengthWords(double millimetres, const QString& unit) {
  return readoutLength(millimetres, unit, QStringLiteral("%1 mm").arg(significant(millimetres)));
}

// A deviation, to a tenth of a micrometre: "−0.0333 mm".
QString deviationWords(double millimetres, const QString& unit) {
  return readoutLength(millimetres, unit, QStringLiteral("%1 mm").arg(fixed(millimetres, 4)));
}

QString areaWords(double squareMillimetres, const QString& unit) {
  return readoutArea(squareMillimetres, unit, QStringLiteral("%1 mm²").arg(fixed(squareMillimetres, 1)));
}

QString directionWords(const QJsonValue& value) {
  const QJsonArray d = value.toArray();
  if (d.size() != 3) {
    return QStringLiteral("(?)");
  }
  const auto coordinate = [&d](int i) { return significant(std::round(d.at(i).toDouble() * 1e4) / 1e4); };
  return QStringLiteral("(%1, %2, %3)").arg(coordinate(0), coordinate(1), coordinate(2));
}

// A link that shows a point (printLinkPoint).
QString pointLink(const QJsonValue& value, const QString& unit) {
  const QJsonArray p = value.toArray();
  if (p.size() != 3) {
    return QStringLiteral("(?)");
  }
  const auto coordinate = [&p, &unit](int i) {
    return readoutCoordinate(p.at(i).toDouble(), unit, fixed(p.at(i).toDouble(), 2));
  };
  return QStringLiteral("<a href='point:%1,%2,%3'>(%4, %5, %6)</a>")
      .arg(QString::number(p.at(0).toDouble(), 'g', 12), QString::number(p.at(1).toDouble(), 'g', 12),
           QString::number(p.at(2).toDouble(), 'g', 12), coordinate(0), coordinate(1), coordinate(2));
}

QString nameOf(const QJsonObject& body, const BodyNames& name) {
  const QString given = body.value(QStringLiteral("name")).toString();
  return given.isEmpty() ? name(body.value(QStringLiteral("body")).toString()) : given;
}

QString swatch(const QColor& color, const QString& words) {
  return QStringLiteral("<span style='color:%1'>&#9632;</span> %2").arg(color.name(), words);
}

QJsonArray bodiesOf(const QJsonObject& answer) { return answer.value(QStringLiteral("bodies")).toArray(); }

QJsonObject targets(const QString& type, const QJsonArray& bodies, const QJsonArray& faces) {
  QJsonObject def{{QStringLiteral("type"), type}, {QStringLiteral("bodies"), bodies}};
  if (!faces.isEmpty()) {
    def.insert(QStringLiteral("faces"), faces);
  }
  return def;
}

void insertDirection(QJsonObject& def, const QJsonValue& direction, const QString& occurrence) {
  const bool given = direction.isObject() || direction.isString();
  def.insert(QStringLiteral("direction"), given ? direction : QJsonValue(QJsonValue::Null));
  if (given && !occurrence.isEmpty()) {
    def.insert(QStringLiteral("occurrence"), occurrence);
  }
}

void insertOptional(QJsonObject& def, const char* key, const std::optional<double>& value) {
  if (value) {
    def.insert(QLatin1String(key), *value);
  }
}

// A deviation's band in words: "Over 0.5 mm outside", "0.1 to 0.5 mm
// inside", "Within ±0.1 mm".
QString bandWords(const QJsonObject& band, const QString& unit) {
  const QJsonValue from = band.value(QStringLiteral("from"));
  const QJsonValue to = band.value(QStringLiteral("to"));
  if (!from.isDouble()) {
    return QObject::tr("More than %1 inside").arg(lengthWords(-to.toDouble(), unit));
  }
  if (!to.isDouble()) {
    return QObject::tr("More than %1 outside").arg(lengthWords(from.toDouble(), unit));
  }
  if (from.toDouble() < 0.0 && to.toDouble() > 0.0) {
    return QObject::tr("Within ±%1").arg(lengthWords(to.toDouble(), unit));
  }
  return from.toDouble() < 0.0
             ? QObject::tr("%1 to %2 inside").arg(lengthWords(-to.toDouble(), unit), lengthWords(-from.toDouble(), unit))
             : QObject::tr("%1 to %2 outside").arg(lengthWords(from.toDouble(), unit), lengthWords(to.toDouble(), unit));
}

// The color of a band: its middle's, the full one's of the outer two.
QColor bandColor(const QJsonObject& band, double tolerance, double limit, const std::array<QColor, 3>& colors) {
  const QJsonValue from = band.value(QStringLiteral("from"));
  const QJsonValue to = band.value(QStringLiteral("to"));
  if (!from.isDouble()) {
    return colors[0];
  }
  if (!to.isDouble()) {
    return colors[2];
  }
  return deviationColor(0.5 * (from.toDouble() + to.toDouble()), tolerance, limit, colors);
}

std::optional<double> optionalAt(const QJsonArray& values, int i) {
  const QJsonValue value = values.at(i);
  return value.isDouble() ? std::optional<double>(value.toDouble()) : std::nullopt;
}

std::array<double, 3> pointAt(const QJsonArray& flat, int i) {
  return {flat.at(3 * i).toDouble(), flat.at(3 * i + 1).toDouble(), flat.at(3 * i + 2).toDouble()};
}

std::array<double, 3> along(const std::array<double, 3>& p, const std::array<double, 3>& d, double by) {
  return {p[0] + by * d[0], p[1] + by * d[1], p[2] + by * d[2]};
}

std::optional<std::array<double, 3>> pointOf(const QJsonValue& value) {
  const QJsonArray p = value.toArray();
  return p.size() == 3 ? std::optional(pointAt(p, 0)) : std::nullopt;
}

void addLine(PrintOverlay& overlay, const std::vector<std::array<double, 3>>& points, std::vector<QRgb> shades) {
  if (points.size() < 2 || shades.size() != points.size()) {
    return;
  }
  std::vector<float> line;
  line.reserve(3 * points.size());
  for (const std::array<double, 3>& p : points) {
    for (const double c : p) {
      line.push_back(static_cast<float>(c));
    }
  }
  overlay.isoLines.push_back(std::move(line));
  overlay.isoColors.push_back(std::move(shades));
}

// Off the face it lies on, so the depth test keeps it in sight.
constexpr double kLift = 0.02;
// Before the lit and unlit bands too, which the view draws 0.05 mm off the
// face and nearer still by their polygon offset (view/PrintOverlay.cpp).
constexpr double kBandLift = 0.12;

void addHighlight(const QJsonObject& surface, const SurfaceColors& colors, const QString& unit, PrintOverlay& overlay) {
  const char* const bands[2] = {"dark", "light"};
  for (const QJsonValue& value : surface.value(QStringLiteral("bodies")).toArray()) {
    const QJsonObject body = value.toObject();
    const QJsonObject triangles = body.value(QStringLiteral("triangles")).toObject();
    for (std::size_t b = 0; b < 2; ++b) {
      for (const QJsonValue& triangle : triangles.value(QLatin1String(bands[b])).toArray()) {
        const QJsonArray corners = triangle.toArray();
        if (corners.size() == 9) {
          for (const QJsonValue& c : corners) {
            overlay.zebra[b].push_back(static_cast<float>(c.toDouble()));
          }
        }
      }
    }
    for (const QJsonValue& entry : body.value(QStringLiteral("curves")).toArray()) {
      const QJsonObject curve = entry.toObject();
      const QJsonArray points = curve.value(QStringLiteral("points")).toArray();
      const QJsonArray normals = curve.value(QStringLiteral("normals")).toArray();
      std::vector<std::array<double, 3>> line;
      for (int i = 0; 3 * i + 2 < points.size() && 3 * i + 2 < normals.size(); ++i) {
        line.push_back(along(pointAt(points, i), pointAt(normals, i), kBandLift));
      }
      const std::size_t count = line.size();
      addLine(overlay, line, std::vector<QRgb>(count, colors.scale[2].rgb()));
    }
  }
  overlay.legend.emplace_back(colors.zebra[0], QObject::tr("Lit by one of %1 lights, %2 apart")
                                                   .arg(surface.value(QStringLiteral("lines")).toInt())
                                                   .arg(lengthWords(number(surface, "spacing"), unit)));
  overlay.legend.emplace_back(colors.zebra[1], QObject::tr("Not lit"));
  overlay.legend.emplace_back(colors.scale[2], QObject::tr("Highlight lines"));
}

void addSections(const QJsonObject& surface, const SurfaceColors& colors, const QString& unit, PrintOverlay& overlay) {
  const double scale = number(surface, "scale");
  const double limit = std::abs(number(surface, "largest"));
  const auto shade = [&colors, limit](std::optional<double> k) { return curvatureColor(k, limit, colors.scale).rgb(); };
  for (const QJsonValue& value : surface.value(QStringLiteral("bodies")).toArray()) {
    for (const QJsonValue& entry : value.toObject().value(QStringLiteral("curves")).toArray()) {
      const QJsonObject curve = entry.toObject();
      const QJsonArray points = curve.value(QStringLiteral("points")).toArray();
      const QJsonArray normals = curve.value(QStringLiteral("normals")).toArray();
      const QJsonArray curvatures = curve.value(QStringLiteral("curvatures")).toArray();
      std::vector<std::array<double, 3>> line;
      std::vector<std::array<double, 3>> envelope;
      std::vector<QRgb> shades;
      for (int i = 0; i < curvatures.size() && 3 * i + 2 < points.size() && 3 * i + 2 < normals.size(); ++i) {
        const std::array<double, 3> p = pointAt(points, i);
        const std::array<double, 3> n = pointAt(normals, i);
        const std::optional<double> k = optionalAt(curvatures, i);
        line.push_back(along(p, n, kLift));
        envelope.push_back(along(p, n, k.value_or(0.0) * scale));
        shades.push_back(shade(k));
      }
      if (scale > 0.0) {
        addLine(overlay, envelope, shades);
      }
      addLine(overlay, line, std::vector<QRgb>(line.size(), colors.isocurve.rgb()));
      const QJsonObject teeth = curve.value(QStringLiteral("teeth")).toObject();
      const QJsonArray at = teeth.value(QStringLiteral("points")).toArray();
      const QJsonArray out = teeth.value(QStringLiteral("normals")).toArray();
      const QJsonArray bend = teeth.value(QStringLiteral("curvatures")).toArray();
      for (int i = 0; i < bend.size() && 3 * i + 2 < at.size() && 3 * i + 2 < out.size(); ++i) {
        const double k = bend.at(i).toDouble();
        if (k == 0.0 || !(scale > 0.0)) {
          continue;
        }
        const std::array<double, 3> foot = pointAt(at, i);
        addLine(overlay, {foot, along(foot, pointAt(out, i), k * scale)}, {shade(k), shade(k)});
      }
      for (const QJsonValue& inflection : curve.value(QStringLiteral("inflections")).toArray()) {
        if (const auto p = pointOf(inflection)) {
          overlay.markers.push_back({*p, QString(), colors.isocurve});
        }
      }
    }
  }
  if (limit > 0.0) {
    if (const auto p = pointOf(surface.value(QStringLiteral("largest_at")))) {
      overlay.markers.push_back({*p, QObject::tr("R %1").arg(lengthWords(1.0 / limit, unit)),
                                 number(surface, "largest") < 0.0 ? colors.scale[0] : colors.scale[2]});
    }
  }
  overlay.legend.emplace_back(colors.scale[2], QObject::tr("Bulging"));
  overlay.legend.emplace_back(colors.scale[0], QObject::tr("Hollow"));
  overlay.legend.emplace_back(colors.isocurve, QObject::tr("Sections; rings where the bend turns"));
}

void addDeviation(const QJsonObject& surface, const SurfaceColors& colors, const QString& unit, PrintOverlay& overlay) {
  const double tolerance = number(surface, "tolerance");
  const double limit = std::max(number(surface, "limit"), tolerance);
  bool past = false;
  for (const QJsonValue& value : surface.value(QStringLiteral("bodies")).toArray()) {
    const QJsonObject mesh = value.toObject().value(QStringLiteral("mesh")).toObject();
    const QJsonArray positions = mesh.value(QStringLiteral("positions")).toArray();
    const QJsonArray values = mesh.value(QStringLiteral("values")).toArray();
    const QJsonArray indices = mesh.value(QStringLiteral("indices")).toArray();
    const int vertices = static_cast<int>(positions.size() / 3);
    for (int t = 0; t + 2 < indices.size(); t += 3) {
      std::array<int, 3> corners{};
      bool inside = true;
      for (std::size_t k = 0; k < 3; ++k) {
        corners[k] = indices.at(t + static_cast<int>(k)).toInt(-1);
        inside = inside && corners[k] >= 0 && corners[k] < vertices;
      }
      if (!inside) {
        continue;
      }
      // One color where a corner has nothing to be measured to.
      const bool beside = std::any_of(corners.cbegin(), corners.cend(),
                                      [&values](int v) { return !values.at(v).isDouble(); });
      past = past || beside;
      for (const int v : corners) {
        for (const double c : pointAt(positions, v)) {
          overlay.shaded.push_back(static_cast<float>(c));
        }
        overlay.shadedColors.push_back(
            (beside ? colors.unmeasured : deviationColor(values.at(v).toDouble(), tolerance, limit, colors.deviation))
                .rgb());
      }
    }
  }
  for (const auto& [key, color] : {std::pair{"largest", colors.deviation[2]}, std::pair{"smallest", colors.deviation[0]}}) {
    const QJsonObject extreme = surface.value(QLatin1String(key)).toObject();
    if (const auto p = pointOf(extreme.value(QStringLiteral("at")))) {
      overlay.markers.push_back({*p, deviationWords(number(extreme, "value"), unit), color});
    }
  }
  overlay.legend.emplace_back(colors.deviation[2], QObject::tr("Outside, %1 or more").arg(lengthWords(limit, unit)));
  overlay.legend.emplace_back(colors.deviation[1], QObject::tr("Within ±%1").arg(lengthWords(tolerance, unit)));
  overlay.legend.emplace_back(colors.deviation[0], QObject::tr("Inside, %1 or more").arg(lengthWords(limit, unit)));
  if (past) {
    overlay.legend.emplace_back(colors.unmeasured, QObject::tr("Past an open border"));
  }
}

} // namespace

QStringList surfaceInspectionTypes() { return {kHighlight, kSections, kDeviation}; }

bool isSurfaceInspection(const QString& type) { return surfaceInspectionTypes().contains(type); }

QString surfaceInspectionCommand(const QString& type) {
  return type == kHighlight    ? QStringLiteral("inspect.highlight_lines")
         : type == kSections   ? QStringLiteral("inspect.section_curvature")
         : type == kDeviation  ? QStringLiteral("inspect.surface_deviation")
                               : QString();
}

QString surfaceInspectionIcon(const QString& type) {
  return type == kHighlight    ? QStringLiteral("highlight-lines")
         : type == kSections   ? QStringLiteral("section-curvature")
         : type == kDeviation  ? QStringLiteral("surface-deviation")
                               : QString();
}

QString surfaceInspectionTitle(const QString& type) {
  return type == kHighlight    ? QObject::tr("Highlight Lines")
         : type == kSections   ? QObject::tr("Section Curvature")
         : type == kDeviation  ? QObject::tr("Surface Deviation")
                               : QString();
}

QString surfaceInspectionKind(const QString& type) {
  return type == kHighlight    ? QStringLiteral("Highlight lines")
         : type == kSections   ? QStringLiteral("Section curvature")
         : type == kDeviation  ? QStringLiteral("Surface deviation")
                               : QString();
}

QJsonObject highlightAnalysisDef(const QJsonArray& bodies, const QJsonArray& faces, const HighlightSettings& settings) {
  QJsonObject def = targets(kHighlight, bodies, faces);
  insertDirection(def, settings.direction, settings.occurrence);
  if (settings.angle != 0.0) {
    def.insert(QStringLiteral("angle"), settings.angle);
  }
  def.insert(QStringLiteral("count"), settings.count);
  insertOptional(def, "spacing", settings.spacing);
  insertOptional(def, "distance", settings.distance);
  insertOptional(def, "width", settings.width);
  return def;
}

QJsonObject sectionCurvatureDef(const QJsonArray& bodies, const QJsonArray& faces,
                                const SectionCurvatureSettings& settings) {
  QJsonObject def = targets(kSections, bodies, faces);
  insertDirection(def, settings.direction, settings.occurrence);
  def.insert(QStringLiteral("count"), settings.count);
  insertOptional(def, "spacing", settings.spacing);
  insertOptional(def, "start", settings.start);
  if (settings.teeth != kDefaultSectionTeeth) {
    def.insert(QStringLiteral("teeth"), settings.teeth);
  }
  if (settings.size != 1.0) {
    def.insert(QStringLiteral("size"), settings.size);
  }
  return def;
}

QJsonObject surfaceDeviationDef(const QJsonArray& bodies, const QJsonArray& faces,
                                const SurfaceDeviationSettings& settings) {
  QJsonObject def = targets(kDeviation, bodies, faces);
  def.insert(QStringLiteral("against"), settings.against);
  if (!settings.againstFaces.isEmpty()) {
    def.insert(QStringLiteral("against_faces"), settings.againstFaces);
  }
  def.insert(QStringLiteral("tolerance"), settings.tolerance);
  if (!settings.bands.isEmpty()) {
    QJsonArray bands;
    for (const double band : settings.bands) {
      bands.append(band);
    }
    def.insert(QStringLiteral("bands"), bands);
  }
  insertOptional(def, "limit", settings.limit);
  insertOptional(def, "spacing", settings.spacing);
  return def;
}

std::optional<QVector<double>> deviationBands(const QString& text) {
  static const QRegularExpression kBetween(QStringLiteral("[;\\s]+"));
  QVector<double> bands;
  for (const QString& part : text.split(kBetween, Qt::SkipEmptyParts)) {
    bool ok = false;
    const double value = part.toDouble(&ok);
    if (!ok || !(value > 0.0) || !std::isfinite(value)) {
      return std::nullopt;
    }
    bands << value;
  }
  return bands;
}

QString deviationBandsText(const QJsonArray& bands) {
  QStringList parts;
  for (const QJsonValue& band : bands) {
    parts << QString::number(band.toDouble(), 'g', 9);
  }
  return parts.join(QStringLiteral("; "));
}

QString surfaceInspectionText(const QJsonObject& answer, const BodyNames& name, const SurfaceColors& colors,
                              const QString& designUnit) {
  const QString type = answer.value(QStringLiteral("type")).toString();
  const QString perMillimetre = QStringLiteral("1/mm");
  QStringList parts;
  if (type == kHighlight) {
    parts << QObject::tr("%1 light lines, %2 apart, %3 from the middle along %4; bands %5 wide.")
                 .arg(answer.value(QStringLiteral("lines")).toInt())
                 .arg(lengthWords(number(answer, "spacing"), designUnit),
                      lengthWords(number(answer, "distance"), designUnit),
                      directionWords(answer.value(QStringLiteral("direction"))),
                      lengthWords(number(answer, "width"), designUnit));
  } else if (type == kSections) {
    parts << QObject::tr("%1 sections square to %2, %3 apart.")
                 .arg(answer.value(QStringLiteral("places")).toArray().size())
                 .arg(directionWords(answer.value(QStringLiteral("direction"))),
                      lengthWords(number(answer, "spacing"), designUnit));
  } else if (type == kDeviation) {
    parts << QObject::tr("Distance to %1, positive outside it; tolerance ±%2.")
                 .arg(answer.value(QStringLiteral("against_name")).toString().toHtmlEscaped(),
                      lengthWords(number(answer, "tolerance"), designUnit));
  }
  for (const QJsonValue& value : bodiesOf(answer)) {
    const QJsonObject body = value.toObject();
    QStringList lines{QStringLiteral("<b>%1</b>").arg(nameOf(body, name).toHtmlEscaped())};
    if (type == kHighlight) {
      lines << QObject::tr("Highlight lines: %1").arg(body.value(QStringLiteral("count")).toInt());
      lines << swatch(colors.zebra[0], QObject::tr("Lit: %1").arg(areaWords(number(body, "dark_area"), designUnit)));
      lines << swatch(colors.zebra[1],
                      QObject::tr("Not lit: %1").arg(areaWords(number(body, "light_area"), designUnit)));
    } else if (type == kSections) {
      lines << QObject::tr("Curves: %1, inflections: %2")
                   .arg(body.value(QStringLiteral("count")).toInt())
                   .arg(body.value(QStringLiteral("inflections")).toInt());
      if (number(body, "largest") != 0.0) {
        lines << QObject::tr("Largest curvature: %1 at %2")
                     .arg(curvatureText(number(body, "largest"), perMillimetre, designUnit),
                          pointLink(body.value(QStringLiteral("largest_at")), designUnit));
      }
      const QString joint = body.value(QStringLiteral("least_smooth")).toString();
      if (!joint.isEmpty()) {
        lines << (joint == QStringLiteral("g0")   ? QObject::tr("Where faces join: a corner (G0) at least once")
                  : joint == QStringLiteral("g1") ? QObject::tr("Where faces join: tangent (G1) at least")
                                                  : QObject::tr("Where faces join: curvature continuous (G2)"));
      }
    } else if (type == kDeviation) {
      const QJsonObject largest = body.value(QStringLiteral("largest")).toObject();
      const QJsonObject smallest = body.value(QStringLiteral("smallest")).toObject();
      if (largest.isEmpty()) {
        lines << QObject::tr("Lies wholly past the open borders.");
      } else {
        lines << QObject::tr("Largest: %1 at %2")
                     .arg(deviationWords(number(largest, "value"), designUnit),
                          pointLink(largest.value(QStringLiteral("at")), designUnit));
        lines << QObject::tr("Smallest: %1 at %2")
                     .arg(deviationWords(number(smallest, "value"), designUnit),
                          pointLink(smallest.value(QStringLiteral("at")), designUnit));
        lines << QObject::tr("Mean: %1, RMS: %2")
                     .arg(deviationWords(number(body, "mean"), designUnit),
                          deviationWords(number(body, "rms"), designUnit));
        const double tolerance = number(answer, "tolerance");
        const double limit = std::max(number(answer, "limit"), tolerance);
        const QJsonArray bands = body.value(QStringLiteral("bands")).toArray();
        for (int i = static_cast<int>(bands.size()) - 1; i >= 0; --i) {
          const QJsonObject band = bands.at(i).toObject();
          lines << swatch(bandColor(band, tolerance, limit, colors.deviation),
                          QObject::tr("%1: %2 %")
                              .arg(bandWords(band, designUnit), fixed(100.0 * number(band, "share"), 1)));
        }
      }
      if (number(body, "past_area") > 0.0) {
        lines << swatch(colors.unmeasured, QObject::tr("Past an open border, not measured: %1")
                                               .arg(areaWords(number(body, "past_area"), designUnit)));
      }
      if (!body.value(QStringLiteral("complete")).toBool(true)) {
        lines << QObject::tr("The points ran out: resolved to %1 only. Pick fewer faces.")
                     .arg(deviationWords(number(body, "resolved"), designUnit));
      }
    }
    parts << lines.join(QStringLiteral("<br>"));
  }
  if (type == kHighlight) {
    parts << QObject::tr("<i>Lines that jump where faces meet show an edge (G0), a kink shows faces that are only "
                         "tangent (G1), and lines that run on smoothly show curvature continuous faces (G2).</i>");
  } else if (type == kDeviation) {
    parts << QObject::tr("<i>A bump narrower than %1 can lie between the measured points.</i>")
                 .arg(lengthWords(number(bodiesOf(answer).first().toObject(), "spacing"), designUnit));
  }
  return parts.join(QStringLiteral("<br><br>"));
}

QString surfaceInspectionLog(const QJsonObject& answer, const BodyNames& name) {
  const QString type = answer.value(QStringLiteral("type")).toString();
  QString head;
  QStringList bodies;
  if (type == kHighlight) {
    head = QStringLiteral("direction %1, %2 lines %3 mm apart, %4 mm wide")
               .arg(directionWords(answer.value(QStringLiteral("direction"))))
               .arg(answer.value(QStringLiteral("lines")).toInt())
               .arg(significant(number(answer, "spacing")), significant(number(answer, "width")));
  } else if (type == kSections) {
    head = QStringLiteral("direction %1, %2 planes %3 mm apart")
               .arg(directionWords(answer.value(QStringLiteral("direction"))))
               .arg(answer.value(QStringLiteral("places")).toArray().size())
               .arg(significant(number(answer, "spacing")));
  } else {
    head = QStringLiteral("against %1, tolerance %2 mm")
               .arg(answer.value(QStringLiteral("against_name")).toString(), significant(number(answer, "tolerance")));
  }
  for (const QJsonValue& value : bodiesOf(answer)) {
    const QJsonObject body = value.toObject();
    const QString who = nameOf(body, name);
    if (type == kHighlight) {
      bodies << QStringLiteral("%1 %2 curves, lit %3 mm^2, not lit %4 mm^2")
                    .arg(who)
                    .arg(body.value(QStringLiteral("count")).toInt())
                    .arg(fixed(number(body, "dark_area"), 1), fixed(number(body, "light_area"), 1));
    } else if (type == kSections) {
      bodies << QStringLiteral("%1 %2 curves, largest %3, %4 inflections")
                    .arg(who)
                    .arg(body.value(QStringLiteral("count")).toInt())
                    .arg(significant(number(body, "largest")))
                    .arg(body.value(QStringLiteral("inflections")).toInt());
    } else if (body.contains(QStringLiteral("largest"))) {
      bodies << QStringLiteral("%1 from %2 to %3 mm, mean %4, RMS %5, %6 % within, past %7 mm^2")
                    .arg(who, fixed(number(body.value(QStringLiteral("smallest")).toObject(), "value"), 4),
                         fixed(number(body.value(QStringLiteral("largest")).toObject(), "value"), 4),
                         fixed(number(body, "mean"), 4), fixed(number(body, "rms"), 4),
                         fixed(100.0 * number(body, "within"), 1), fixed(number(body, "past_area"), 1));
    } else {
      bodies << QStringLiteral("%1 past the open borders").arg(who);
    }
  }
  return QStringLiteral("%1: %2").arg(
      head, bodies.isEmpty() ? QStringLiteral("no body") : bodies.join(QStringLiteral("; ")));
}

QJsonObject surfaceInspectionOverlayJson(const QJsonObject& answer) {
  QJsonObject surface = answer;
  QJsonArray bodies;
  for (const QJsonValue& value : bodiesOf(answer)) {
    const QJsonObject body = value.toObject();
    QJsonObject drawn;
    for (const char* key : {"triangles", "curves", "mesh"}) {
      const QJsonValue part = body.value(QLatin1String(key));
      if (part.isObject() || part.isArray()) {
        drawn.insert(QLatin1String(key), part);
      }
    }
    bodies.append(drawn);
  }
  surface.insert(QStringLiteral("bodies"), bodies);
  return surface;
}

void addSurfaceInspectionOverlay(const QJsonObject& surface, const SurfaceColors& colors, const QString& designUnit,
                                 PrintOverlay& overlay) {
  const QString type = surface.value(QStringLiteral("type")).toString();
  if (type == kHighlight) {
    addHighlight(surface, colors, designUnit, overlay);
  } else if (type == kSections) {
    addSections(surface, colors, designUnit, overlay);
  } else if (type == kDeviation) {
    addDeviation(surface, colors, designUnit, overlay);
  }
}

} // namespace mitcad
