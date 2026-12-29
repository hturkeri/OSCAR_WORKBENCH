// SPDX-License-Identifier: MIT
#include "surface_fit.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <map>
#include <stdexcept>

#include <BRepBuilderAPI_MakeFace.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS_Iterator.hxx>

#include "mitcad/geometry/surfaces.hpp"
#include "util.hpp"

namespace mitcad::geometry::detail {
namespace {

constexpr int kMostCells = 240;
// Neighbouring cells differ in width by this at most, for a stable fit.
constexpr double kGrading = 4.0;

using Row = std::vector<gp_Pnt>;

std::vector<double> ends_of(double first, double last, const std::vector<SplineBreak>& breaks) {
  std::vector<double> at{first};
  for (const SplineBreak& knot : breaks) {
    at.push_back(knot.at);
  }
  at.push_back(last);
  return at;
}

// Splits cells until none is much wider than its neighbour.
void graded(std::vector<SplineBreak>& breaks, double first, double last, int degree) {
  for (bool again = true; again;) {
    again = false;
    const std::vector<double> at = ends_of(first, last, breaks);
    for (std::size_t i = 0; i + 1 < at.size(); ++i) {
      const double width = at[i + 1] - at[i];
      const double before = i > 0 ? at[i] - at[i - 1] : width;
      const double after = i + 2 < at.size() ? at[i + 2] - at[i + 1] : width;
      if (width > kGrading * std::min(before, after) * (1.0 + 1.0e-9)) {
        breaks.push_back({0.5 * (at[i] + at[i + 1]), degree - 1});
        again = true;
      }
    }
    std::sort(breaks.begin(), breaks.end(), [](const SplineBreak& a, const SplineBreak& b) { return a.at < b.at; });
  }
}

// One way of the surface: a degree and knots.
struct Way {
  int degree = 1;
  std::vector<SplineBreak> breaks;
};

std::vector<SplineBreak> for_degree(std::vector<SplineBreak> breaks, int degree) {
  for (SplineBreak& knot : breaks) {
    knot.continuity = std::min(knot.continuity, degree - 1);
  }
  return breaks;
}

// The way that holds the rows (the function's points at one parameter, as
// many each time) within the tolerance.
Way way_for(double first, double last, int most_degree, const std::vector<SplineBreak>& given, double tolerance,
            const std::function<const Row&(double)>& row) {
  const int lines = static_cast<int>(row(first).size());
  std::vector<SplineBreak> beside;
  for (int j = 1; j + 1 < lines; ++j) {
    beside.push_back({static_cast<double>(j), 0});
  }
  const SplineSpace across(0.0, static_cast<double>(lines - 1), 1, beside, false);
  const auto bad_cells = [&](const Way& way) {
    const occ::handle<Geom_BSplineSurface> fit =
        interpolated_surface(SplineSpace(first, last, way.degree, way.breaks, false), across,
                             [&](double x, double j) { return row(x)[static_cast<std::size_t>(std::lround(j))]; });
    std::vector<std::size_t> bad;
    const std::vector<double> at = ends_of(first, last, way.breaks);
    for (std::size_t i = 0; i + 1 < at.size(); ++i) {
      bool holds = true;
      for (const double share : kOffKnots) {
        const double x = at[i] + (at[i + 1] - at[i]) * share;
        const Row& points = row(x);
        for (int j = 0; holds && j < lines; ++j) {
          holds = fit->Value(x, j).Distance(points[static_cast<std::size_t>(j)]) <= tolerance;
        }
        if (!holds) {
          bad.push_back(i);
          break;
        }
      }
    }
    return bad;
  };
  Way way;
  for (way.degree = 1; way.degree < most_degree; way.degree += 2) {
    way.breaks = for_degree(given, way.degree);
    if (bad_cells(way).empty()) {
      return way;
    }
  }
  way.degree = most_degree;
  way.breaks = for_degree(given, most_degree);
  graded(way.breaks, first, last, most_degree);
  for (int round = 0; round < 24; ++round) {
    throw_if_cancelled();
    const std::vector<std::size_t> bad = bad_cells(way);
    if (bad.empty() || way.breaks.size() + 1 >= kMostCells) {
      break;
    }
    const std::vector<double> at = ends_of(first, last, way.breaks);
    for (const std::size_t i : bad) {
      way.breaks.push_back({0.5 * (at[i] + at[i + 1]), most_degree - 1});
    }
    std::sort(way.breaks.begin(), way.breaks.end(),
              [](const SplineBreak& a, const SplineBreak& b) { return a.at < b.at; });
    graded(way.breaks, first, last, most_degree);
  }
  return way;
}

// Places to watch one way while the other is worked out: the ends, the
// knots and places between them.
std::vector<double> watched(double first, double last, const std::vector<SplineBreak>& breaks) {
  std::vector<double> at = ends_of(first, last, breaks);
  while (at.size() > 24) {
    std::vector<double> fewer;
    for (std::size_t i = 0; i + 1 < at.size(); i += 2) {
      fewer.push_back(at[i]);
    }
    fewer.push_back(at.back());
    at = fewer;
  }
  std::vector<double> out;
  const std::vector<double> shares =
      at.size() <= 3 ? std::vector<double>{0.11, 0.29, 0.52, 0.68, 0.89} : std::vector<double>{0.27, 0.71};
  for (std::size_t i = 0; i + 1 < at.size(); ++i) {
    out.push_back(at[i]);
    for (const double share : shares) {
      out.push_back(at[i] + (at[i + 1] - at[i]) * share);
    }
  }
  out.push_back(at.back());
  return out;
}

} // namespace

FittedSurface fitted_surface(const FitSpec& spec, const std::function<gp_Pnt(double, double)>& value,
                             const char* what) {
  // Knots each way for the function along lines of the other, then the
  // surface of both, measured between them.
  FittedSurface best;
  best.worst = 1.0e100;
  double tolerance = 0.5 * spec.tolerance;
  for (int attempt = 0; attempt < 3; ++attempt, tolerance *= 0.1) {
    std::map<double, Row> at_v;
    const std::vector<double> us = watched(spec.u1, spec.u2, for_degree(spec.u_breaks, spec.u_degree));
    const Way v = way_for(spec.v1, spec.v2, spec.v_degree, spec.v_breaks, tolerance, [&](double y) -> const Row& {
      Row& row = at_v[y];
      if (row.empty()) {
        for (const double x : us) {
          row.push_back(value(x, y));
        }
      }
      return row;
    });
    std::map<double, Row> at_u;
    const std::vector<double> vs = watched(spec.v1, spec.v2, v.breaks);
    const Way u = way_for(spec.u1, spec.u2, spec.u_degree, spec.u_breaks, tolerance, [&](double x) -> const Row& {
      Row& row = at_u[x];
      if (row.empty()) {
        for (const double y : vs) {
          row.push_back(value(x, y));
        }
      }
      return row;
    });
    FittedSurface fit;
    fit.surface = interpolated_surface(SplineSpace(spec.u1, spec.u2, u.degree, u.breaks, false),
                                       SplineSpace(spec.v1, spec.v2, v.degree, v.breaks, false), value);
    const std::vector<double> cu = ends_of(spec.u1, spec.u2, u.breaks);
    const std::vector<double> cv = ends_of(spec.v1, spec.v2, v.breaks);
    const std::size_t step = cu.size() * cv.size() > 2500 ? 3 : 2;
    for (std::size_t i = 0; i + 1 < cu.size(); ++i) {
      throw_if_cancelled();
      for (std::size_t a = i % step; a < std::size(kOffKnots); a += step) {
        const double x = cu[i] + (cu[i + 1] - cu[i]) * kOffKnots[a];
        for (std::size_t j = 0; j + 1 < cv.size(); ++j) {
          for (std::size_t b = (i + j) % step; b < std::size(kOffKnots); b += step) {
            const double y = cv[j] + (cv[j + 1] - cv[j]) * kOffKnots[b];
            const double off = fit.surface->Value(x, y).Distance(value(x, y));
            fit.worst = std::isfinite(off) ? std::max(fit.worst, off) : 1.0e100;
          }
        }
      }
    }
    if (fit.worst < best.worst) {
      best = fit;
    }
    if (best.worst <= spec.tolerance) {
      break;
    }
  }
  if (!(best.worst <= spec.most)) {
    throw std::runtime_error(placed_error(
        std::string(what) + ": the surface could not be made exactly enough; its inputs change too sharply",
        std::string(what) + ": the fit stays " + std::to_string(best.worst) + " mm off"));
  }
  return best;
}

TopoDS_Face whole_face(const occ::handle<Geom_BSplineSurface>& surface, const char* what) {
  BRepBuilderAPI_MakeFace make(surface, 1.0e-6);
  if (!make.IsDone()) {
    throw std::runtime_error(std::string(what) + ": a face could not be built");
  }
  return make.Face();
}

ShapePtr sewn_faces(const std::vector<std::pair<TopoDS_Shape, std::string>>& faces, int sheets, const char* what) {
  std::vector<TopoDS_Shape> parts;
  std::vector<Shape::NamedFace> named;
  for (const auto& [face, name] : faces) {
    parts.push_back(face);
    named.push_back({face, {name}});
  }
  const Shape pieces(compound_or_single(parts), named);
  const ShapePtr sewn = stitch({&pieces}, 1.0e-4);
  int found = 0;
  for (TopExp_Explorer it(sewn->occt(), TopAbs_SHELL); it.More(); it.Next()) {
    ++found;
  }
  for (TopExp_Explorer it(sewn->occt(), TopAbs_FACE, TopAbs_SHELL); it.More(); it.Next()) {
    ++found;
  }
  if (found > sheets || sewn->face_count() != static_cast<int>(faces.size())) {
    throw std::runtime_error(std::string(what) + ": the surface's parts did not join");
  }
  require_valid(sewn->occt(), what);
  return sewn;
}

} // namespace mitcad::geometry::detail
