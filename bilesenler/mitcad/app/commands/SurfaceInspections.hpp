// SPDX-License-Identifier: MIT
#pragma once

// Highlight Lines, Section Curvature and Surface Deviation (app/COMMANDS.md
// "Highlight Lines, Section Curvature and Surface Deviation"): three more of
// the surface quality analyses of SurfaceAnalysis.hpp, whose functions ask
// these for their types: the definitions, the `surface_analysis` query's
// answer in words and in the log's line, and what the view draws.

#include <optional>

#include <QJsonArray>
#include <QJsonObject>
#include <QJsonValue>
#include <QString>
#include <QStringList>
#include <QVector>

#include "PrintAnalysis.hpp"
#include "SurfaceAnalysis.hpp"

namespace mitcad {

// The defaults the model takes for the fields a definition leaves out.
constexpr int kDefaultLights = 12;
constexpr int kDefaultCurvatureSections = 5;
constexpr int kDefaultSectionTeeth = 50;
constexpr double kDefaultSurfaceTolerance = 0.1;

// "highlight", "section_curvature", "surface_deviation".
QStringList surfaceInspectionTypes();
bool isSurfaceInspection(const QString& type);
// As surfaceAnalysisCommand, …Icon, …Title and …Kind.
QString surfaceInspectionCommand(const QString& type);
QString surfaceInspectionIcon(const QString& type);
QString surfaceInspectionTitle(const QString& type);
QString surfaceInspectionKind(const QString& type);

// A length left out is the model's automatic one.
struct HighlightSettings {
  QJsonValue direction;
  QString occurrence;
  double angle = 0.0; // degrees
  int count = kDefaultLights;
  std::optional<double> spacing;
  std::optional<double> distance;
  std::optional<double> width;
};
struct SectionCurvatureSettings {
  QJsonValue direction;
  QString occurrence;
  int count = kDefaultCurvatureSections;
  std::optional<double> spacing;
  std::optional<double> start;
  int teeth = kDefaultSectionTeeth;
  double size = 1.0;
};
struct SurfaceDeviationSettings {
  QString against;
  QJsonArray againstFaces;
  double tolerance = kDefaultSurfaceTolerance;
  QVector<double> bands;
  std::optional<double> limit;
  std::optional<double> spacing;
};
QJsonObject highlightAnalysisDef(const QJsonArray& bodies, const QJsonArray& faces, const HighlightSettings& settings);
QJsonObject sectionCurvatureDef(const QJsonArray& bodies, const QJsonArray& faces,
                                const SectionCurvatureSettings& settings);
QJsonObject surfaceDeviationDef(const QJsonArray& bodies, const QJsonArray& faces,
                                const SurfaceDeviationSettings& settings);

// Bands typed as "0.2; 0.5" (mm; semicolons or spaces between them), and
// back; none when one is no number greater than zero.
std::optional<QVector<double>> deviationBands(const QString& text);
QString deviationBandsText(const QJsonArray& bands);

// surfaceAnalysisText, surfaceAnalysisLog and surfaceOverlayJson's surface
// part for these types. The log's words:
//   highlight "direction (0, 0, 1), 12 lines 5 mm apart, 2.5 mm wide: Body1
//     24 curves, lit 400.0 mm^2, not lit 400.0 mm^2";
//   section_curvature "direction (0, 0, 1), 5 planes 4 mm apart: Body1 5
//     curves, largest 0.125, 0 inflections";
//   surface_deviation "against Body2, tolerance 0.1 mm: Body1 from -1.0000
//     to 1.0000 mm, mean 0.0333, RMS 0.5774, 10.0 % within, past 0.0 mm^2".
QString surfaceInspectionText(const QJsonObject& answer, const BodyNames& name, const SurfaceColors& colors,
                              const QString& designUnit);
QString surfaceInspectionLog(const QJsonObject& answer, const BodyNames& name);
QJsonObject surfaceInspectionOverlayJson(const QJsonObject& answer);
// Adds the overlay's surface part to `overlay`, with its legend: the lit
// bands and the rest as a Zebra's stripes with the exact lines over them;
// the cut curves by their curvature with their combs, the largest curvature
// and the inflections marked; the triangles by their deviation, the largest
// either way marked.
void addSurfaceInspectionOverlay(const QJsonObject& surface, const SurfaceColors& colors, const QString& designUnit,
                                 PrintOverlay& overlay);

} // namespace mitcad
