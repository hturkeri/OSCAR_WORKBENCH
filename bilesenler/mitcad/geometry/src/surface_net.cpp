// SPDX-License-Identifier: MIT
#include "surface_net.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <limits>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>

#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Tool.hxx>
#include <Geom2dAdaptor_Curve.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom2d_Line.hxx>
#include <GeomConvert.hxx>
#include <Geom_BezierSurface.hxx>
#include <Geom_RectangularTrimmedSurface.hxx>
#include <NCollection_Array1.hxx>
#include <NCollection_Array2.hxx>
#include <Precision.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Vertex.hxx>
#include <gp_Vec.hxx>
#include <gp_Vec2d.hxx>

#include "util.hpp"

namespace mitcad::geometry::detail {
namespace {

constexpr double kPi = 3.14159265358979323846;
// A net counts as its surface where it lies within this of it.
constexpr double kSame = 1.0e-6;
// The farthest an approximated net (of an offset surface) may lie from it.
constexpr double kConverted = 5.0e-4;
// What a kept border may miss: its curve (mm), its normals (radians), its
// curvature across (a share, or this over the face's size where flat).
constexpr double kBorderGap = 1.0e-3;
constexpr double kBorderAngle = 0.05 * kPi / 180.0;
constexpr double kBorderCurvature = 0.01;
constexpr double kFlatCurvature = 1.0e-4;

std::string number(double value) {
  char text[32];
  std::snprintf(text, sizeof text, "%.3g", value);
  return text;
}

double angular(double t, const std::vector<double>& knots, bool periodic) {
  const double first = knots.front();
  const double last = knots.back();
  double turns = 0.0;
  if (periodic) {
    const double period = last - first;
    turns = std::floor((t - first) / period) * period;
    t -= turns;
    if (t < first) {
      t = first;
    }
  }
  std::size_t span = 0;
  while (span + 2 < knots.size() && t > knots[span + 1]) {
    ++span;
  }
  const double a = knots[span];
  const double b = knots[span + 1];
  // The arc's tangent half angle runs evenly with the parameter.
  const double half = 0.5 * (b - a);
  const double s = 0.5 * (1.0 + std::tan(0.5 * (t - 0.5 * (a + b))) / std::tan(0.5 * half));
  return turns + a + (b - a) * s;
}

std::vector<double> knots_of(const NCollection_Array1<double>& knots) {
  return std::vector<double>(knots.begin(), knots.end());
}

std::vector<int> multiplicities_of(const NCollection_Array1<int>& mults) {
  return std::vector<int>(mults.begin(), mults.end());
}

// Whether the weights change along u (or v). (OCCT's IsURational and
// IsVRational tell the weights of the other direction apart.)
bool weighted(const Geom_BSplineSurface& net, bool along_u) {
  for (int i = 1; i <= net.NbUPoles(); ++i) {
    for (int j = 1; j <= net.NbVPoles(); ++j) {
      const double first = along_u ? net.Weight(1, j) : net.Weight(i, 1);
      if (std::abs(net.Weight(i, j) - first) > 1.0e-12 * first) {
        return true;
      }
    }
  }
  return false;
}

double net_size(const Geom_BSplineSurface& net) {
  gp_XYZ low = net.Pole(1, 1).XYZ();
  gp_XYZ high = low;
  for (int i = 1; i <= net.NbUPoles(); ++i) {
    for (int j = 1; j <= net.NbVPoles(); ++j) {
      const gp_XYZ p = net.Pole(i, j).XYZ();
      for (int k = 1; k <= 3; ++k) {
        low.SetCoord(k, std::min(low.Coord(k), p.Coord(k)));
        high.SetCoord(k, std::max(high.Coord(k), p.Coord(k)));
      }
    }
  }
  return (high - low).Modulus();
}

// Whether the face is bounded by the parameter box alone, and the
// directions it closes in (a seam edge).
bool bounded_by_box(const TopoDS_Face& face, double u1, double u2, double v1, double v2, bool& u_closed,
                    bool& v_closed) {
  const double tu = 1.0e-7 * std::max(1.0, u2 - u1);
  const double tv = 1.0e-7 * std::max(1.0, v2 - v1);
  int wires = 0;
  for (TopExp_Explorer w(face, TopAbs_WIRE); w.More(); w.Next()) {
    ++wires;
  }
  bool natural = wires == 1;
  for (TopExp_Explorer it(face, TopAbs_EDGE); it.More(); it.Next()) {
    const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
    double first = 0.0;
    double last = 0.0;
    const occ::handle<Geom2d_Curve> pcurve = BRep_Tool::CurveOnSurface(edge, face, first, last);
    if (pcurve.IsNull()) {
      throw std::runtime_error("an edge has no curve on its face");
    }
    if (BRep_Tool::IsClosed(edge, face)) {
      const occ::handle<Geom2d_Curve> other =
          BRep_Tool::CurveOnSurface(TopoDS::Edge(edge.Reversed()), face, first, last);
      const gp_Pnt2d a = pcurve->Value(0.5 * (first + last));
      const gp_Pnt2d b = other->Value(0.5 * (first + last));
      const bool along_u = std::abs(a.X() - b.X()) / (u2 - u1) > std::abs(a.Y() - b.Y()) / (v2 - v1);
      (along_u ? u_closed : v_closed) = true;
    }
    std::array<bool, 4> on{true, true, true, true};
    for (int i = 0; i <= 8; ++i) {
      const gp_Pnt2d uv = pcurve->Value(first + (last - first) * i / 8);
      on[0] = on[0] && std::abs(uv.X() - u1) <= tu;
      on[1] = on[1] && std::abs(uv.X() - u2) <= tu;
      on[2] = on[2] && std::abs(uv.Y() - v1) <= tv;
      on[3] = on[3] && std::abs(uv.Y() - v2) <= tv;
    }
    natural = natural && (on[0] || on[1] || on[2] || on[3]);
  }
  return natural;
}

// The knots of a direction moved onto [a, b] where they run elsewhere (a
// Bezier surface's converted net runs from 0 to 1 whatever its trim).
void set_range(Geom_BSplineSurface& net, bool u, double a, double b) {
  const std::vector<double> knots = knots_of(u ? net.UKnots() : net.VKnots());
  const double first = knots.front();
  const double last = knots.back();
  if (std::abs(first - a) <= 1.0e-12 * std::max(1.0, std::abs(a)) &&
      std::abs(last - b) <= 1.0e-12 * std::max(1.0, std::abs(b))) {
    return;
  }
  NCollection_Array1<double> moved(1, static_cast<int>(knots.size()));
  for (std::size_t i = 0; i < knots.size(); ++i) {
    moved(static_cast<int>(i) + 1) = a + (b - a) * (knots[i] - first) / (last - first);
  }
  u ? net.SetUKnots(moved) : net.SetVKnots(moved);
}

// The largest distance between the source and the net at points of the same
// parameters (mapped), on a grid.
double map_error(const Geom_Surface& source, const Geom_BSplineSurface& net, const ParameterMap& map, double u1,
                 double u2, double v1, double v2) {
  double worst = 0.0;
  // Between the knots, and on the range's ends.
  const auto places = [](const NCollection_Array1<double>& knots, double a, double b) {
    std::vector<double> out = stations_inside(knots_of(knots), 3, 24);
    out.push_back(a);
    out.push_back(b);
    return out;
  };
  const std::vector<double> along_v = places(net.VKnots(), v1, v2);
  for (const double u : places(net.UKnots(), u1, u2)) {
    for (const double v : along_v) {
      const gp_Pnt2d to = map(gp_Pnt2d(u, v));
      worst = std::max(worst, source.Value(u, v).Distance(net.Value(to.X(), to.Y())));
    }
  }
  return worst;
}

// --- Fitting in one direction

struct Way {
  int degree = 1;
  std::vector<double> knots;
  std::vector<int> mults;
  bool periodic = false;
  bool exact = false; // holds every curve the net has in this direction
  int left = 0;       // values at the ends taken over: 1 the point, 2 the slope, 3 the bending
  int right = 0;

  int spans() const { return static_cast<int>(knots.size()) - 1; }
  int count() const {
    int sum = 0;
    for (const int m : mults) {
      sum += m;
    }
    return periodic ? sum - mults.front() : sum - degree - 1;
  }
};

// The basis functions of a direction, as OCCT numbers their control points
// (BSplCLib::PoleIndex; from 0).
class Basis {
public:
  explicit Basis(const Way& way) : m_way(way), m_count(way.count()) {
    const double period = way.knots.back() - way.knots.front();
    const int periods = way.periodic ? (way.degree + 1) / std::max(1, m_count) + 2 : 0;
    for (int k = -periods; k <= periods; ++k) {
      for (std::size_t i = way.periodic ? 1 : 0; i < way.knots.size(); ++i) {
        if (k == 0) {
          m_last.push_back(static_cast<int>(m_flat.size()) + way.mults[i] - 1);
        }
        for (int m = 0; m < way.mults[i]; ++m) {
          m_flat.push_back(way.knots[i] + k * period);
        }
      }
    }
    if (way.periodic) {
      // The first knot is the last one of the period before.
      m_last.insert(m_last.begin(), m_last.front() - way.mults[1]);
    }
  }

  struct Values {
    int start = 0;
    // derivative d of function start + i
    std::array<std::vector<double>, 3> d;
  };

  int index(int i) const { return m_way.periodic ? ((i % m_count) + m_count) % m_count : i; }

  Values at(double x, int span) const {
    const int p = m_way.degree;
    const int mu = m_last[static_cast<std::size_t>(span)];
    Values out;
    int start = 0;
    for (int i = m_way.periodic ? 1 : 0; i <= span; ++i) {
      start += m_way.mults[static_cast<std::size_t>(i)];
    }
    out.start = m_way.periodic ? start : start - p - 1;
    const auto knot = [this](int i) { return m_flat[static_cast<std::size_t>(i)]; };
    // The NURBS Book, A2.3: ndu holds the functions and knot differences.
    const std::size_t n = static_cast<std::size_t>(p + 1);
    std::vector<std::vector<double>> ndu(n, std::vector<double>(n, 0.0));
    std::vector<double> left(n), right(n);
    ndu[0][0] = 1.0;
    for (int j = 1; j <= p; ++j) {
      const std::size_t sj = static_cast<std::size_t>(j);
      left[sj] = x - knot(mu + 1 - j);
      right[sj] = knot(mu + j) - x;
      double saved = 0.0;
      for (int r = 0; r < j; ++r) {
        const std::size_t sr = static_cast<std::size_t>(r);
        ndu[sj][sr] = right[sr + 1] + left[sj - sr];
        const double temp = ndu[sr][sj - 1] / ndu[sj][sr];
        ndu[sr][sj] = saved + right[sr + 1] * temp;
        saved = left[sj - sr] * temp;
      }
      ndu[sj][sj] = saved;
    }
    for (std::vector<double>& d : out.d) {
      d.assign(n, 0.0);
    }
    for (std::size_t j = 0; j < n; ++j) {
      out.d[0][j] = ndu[j][static_cast<std::size_t>(p)];
    }
    for (int r = 0; r <= p; ++r) {
      std::array<std::vector<double>, 2> a{std::vector<double>(n, 0.0), std::vector<double>(n, 0.0)};
      std::size_t s1 = 0;
      std::size_t s2 = 1;
      a[0][0] = 1.0;
      double factor = p;
      for (int k = 1; k <= std::min(2, p); ++k) {
        double d = 0.0;
        const int rk = r - k;
        const int pk = p - k;
        const auto low = [&](int i, int j) { return ndu[static_cast<std::size_t>(i)][static_cast<std::size_t>(j)]; };
        const std::size_t sk = static_cast<std::size_t>(k);
        if (r >= k) {
          a[s2][0] = a[s1][0] / low(pk + 1, rk);
          d = a[s2][0] * low(rk, pk);
        }
        const int j1 = rk >= -1 ? 1 : -rk;
        const int j2 = r - 1 <= pk ? k - 1 : p - r;
        for (int j = j1; j <= j2; ++j) {
          const std::size_t sj = static_cast<std::size_t>(j);
          a[s2][sj] = (a[s1][sj] - a[s1][sj - 1]) / low(pk + 1, rk + j);
          d += a[s2][sj] * low(rk + j, pk);
        }
        if (r <= pk) {
          a[s2][sk] = -a[s1][sk - 1] / low(pk + 1, r);
          d += a[s2][sk] * low(r, pk);
        }
        out.d[sk][static_cast<std::size_t>(r)] = d * factor;
        factor *= p - k;
        std::swap(s1, s2);
      }
    }
    return out;
  }

private:
  const Way& m_way;
  int m_count;
  std::vector<double> m_flat;
  std::vector<int> m_last; // the flat index of each knot's last occurrence
};

struct Matrix {
  int rows = 0;
  int cols = 0;
  std::vector<double> values;
  Matrix(int r, int c) : rows(r), cols(c), values(static_cast<std::size_t>(r) * static_cast<std::size_t>(c), 0.0) {}
  double& operator()(int r, int c) {
    return values[static_cast<std::size_t>(r) * static_cast<std::size_t>(cols) + static_cast<std::size_t>(c)];
  }
  double operator()(int r, int c) const {
    return values[static_cast<std::size_t>(r) * static_cast<std::size_t>(cols) + static_cast<std::size_t>(c)];
  }
};

// A least-squares fit in one direction as a linear map: from a curve's
// points at `samples`, then its point, first and second derivative at the
// start and at the end, to its control points.
struct Fit {
  std::vector<double> samples;
  Matrix map{0, 0};
};

// Samples lie in every patch of the way and between all `own` knots of the
// face, whose detail may be finer.
Fit fit_of(const Way& way, const std::vector<double>& own) {
  const Basis basis(way);
  const int n = way.count();
  const int spans = way.spans();
  Fit fit;
  std::vector<Basis::Values> values;
  std::vector<double> weights;
  for (int s = 0; s < spans; ++s) {
    const double a = way.knots[static_cast<std::size_t>(s)];
    const double b = way.knots[static_cast<std::size_t>(s) + 1];
    std::vector<double> pieces{a};
    for (const double knot : own) {
      if (knot > pieces.back() + 1.0e-9 * (b - a) && knot < b - 1.0e-9 * (b - a)) {
        pieces.push_back(knot);
      }
    }
    pieces.push_back(b);
    const int inside = static_cast<int>(pieces.size()) - 1;
    const int all = std::clamp(160 / spans, way.degree + 3, 40);
    const int each = std::max(inside == 1 ? all : 4, (all + inside - 1) / inside);
    for (std::size_t k = 0; k + 1 < pieces.size(); ++k) {
      const double width = pieces[k + 1] - pieces[k];
      for (int i = 0; i < each; ++i) {
        fit.samples.push_back(pieces[k] + width * (i + 0.5) / each);
        values.push_back(basis.at(fit.samples.back(), s));
        weights.push_back(width / each);
      }
    }
  }
  const int m = static_cast<int>(fit.samples.size());
  Matrix map(n, m + 6);
  std::vector<bool> fixed(static_cast<std::size_t>(n), false);
  // The ends' control points from the values taken over there.
  const auto end = [&](bool right, int held) {
    const Basis::Values at =
        right ? basis.at(way.knots.back(), spans - 1) : basis.at(way.knots.front(), 0);
    const int p = way.degree;
    for (int k = 0; k < held; ++k) {
      const int own = right ? n - 1 - k : k;
      const auto slope = [&](int i) {
        return at.d[static_cast<std::size_t>(k)][static_cast<std::size_t>(right ? p - i : i)];
      };
      map(own, m + (right ? 3 : 0) + k) = 1.0;
      for (int i = 0; i < k; ++i) {
        const int before = right ? n - 1 - i : i;
        for (int c = 0; c < m + 6; ++c) {
          map(own, c) -= slope(i) * map(before, c);
        }
      }
      for (int c = 0; c < m + 6; ++c) {
        map(own, c) /= slope(k);
      }
      fixed[static_cast<std::size_t>(own)] = true;
    }
  };
  end(false, way.left);
  end(true, way.right);
  std::vector<int> row(static_cast<std::size_t>(n), -1);
  int unknowns = 0;
  for (int i = 0; i < n; ++i) {
    if (!fixed[static_cast<std::size_t>(i)]) {
      row[static_cast<std::size_t>(i)] = unknowns++;
    }
  }
  if (unknowns > 0) {
    Matrix normal(unknowns, unknowns);
    Matrix right(unknowns, m + 6);
    for (int k = 0; k < m; ++k) {
      const Basis::Values& v = values[static_cast<std::size_t>(k)];
      const double w = weights[static_cast<std::size_t>(k)];
      for (int i = 0; i <= way.degree; ++i) {
        const int fi = basis.index(v.start + i);
        const int ri = row[static_cast<std::size_t>(fi)];
        if (ri < 0) {
          continue;
        }
        const double ni = w * v.d[0][static_cast<std::size_t>(i)];
        right(ri, k) += ni;
        for (int j = 0; j <= way.degree; ++j) {
          const int fj = basis.index(v.start + j);
          const int rj = row[static_cast<std::size_t>(fj)];
          const double nj = v.d[0][static_cast<std::size_t>(j)];
          if (rj >= 0) {
            normal(ri, rj) += ni * nj;
          } else {
            for (int c = 0; c < m + 6; ++c) {
              right(ri, c) -= ni * nj * map(fj, c);
            }
          }
        }
      }
    }
    // Cholesky, in place.
    for (int i = 0; i < unknowns; ++i) {
      for (int j = 0; j <= i; ++j) {
        double sum = normal(i, j);
        for (int k = 0; k < j; ++k) {
          sum -= normal(i, k) * normal(j, k);
        }
        if (i == j) {
          if (!(sum > 0.0)) {
            throw std::runtime_error("the control points of the rebuilt face could not be worked out");
          }
          normal(i, i) = std::sqrt(sum);
        } else {
          normal(i, j) = sum / normal(j, j);
        }
      }
    }
    for (int c = 0; c < m + 6; ++c) {
      for (int i = 0; i < unknowns; ++i) {
        double sum = right(i, c);
        for (int k = 0; k < i; ++k) {
          sum -= normal(i, k) * right(k, c);
        }
        right(i, c) = sum / normal(i, i);
      }
      for (int i = unknowns - 1; i >= 0; --i) {
        double sum = right(i, c);
        for (int k = i + 1; k < unknowns; ++k) {
          sum -= normal(k, i) * right(k, c);
        }
        right(i, c) = sum / normal(i, i);
      }
    }
    for (int i = 0; i < n; ++i) {
      if (row[static_cast<std::size_t>(i)] >= 0) {
        for (int c = 0; c < m + 6; ++c) {
          map(i, c) = right(row[static_cast<std::size_t>(i)], c);
        }
      }
    }
  }
  fit.map = std::move(map);
  return fit;
}

// One direction of the net rebuilt with `degree` and `spans` (0: its own).
// More patches split the longest of the net's own, which keeps its curves
// exactly, where the net is one smooth polynomial spline; else, and for
// fewer patches, they are even and smooth across.
Way way_of(const Geom_BSplineSurface& net, bool u, int degree, int spans) {
  const int own = u ? net.UDegree() : net.VDegree();
  const std::vector<double> knots = knots_of(u ? net.UKnots() : net.VKnots());
  const std::vector<int> mults = multiplicities_of(u ? net.UMultiplicities() : net.VMultiplicities());
  Way way;
  way.degree = degree > 0 ? degree : own;
  way.periodic = u ? net.IsUPeriodic() : net.IsVPeriodic();
  // As smooth at the net's own knots as it is there.
  const auto carried = [&](int m) { return std::clamp(way.degree - own + m, 1, way.degree); };
  const int patches = static_cast<int>(knots.size()) - 1;
  const bool smooth = !weighted(net, u) && std::all_of(mults.begin() + (way.periodic ? 0 : 1), mults.end() - 1,
                                                       [](int m) { return m == 1; });
  if (spans <= 0 || spans == patches) {
    way.exact = way.degree >= own;
    way.knots = knots;
    for (const int m : mults) {
      way.mults.push_back(carried(m));
    }
  } else if (spans > patches && way.degree >= own && smooth) {
    way.exact = true;
    std::vector<int> pieces(static_cast<std::size_t>(patches), 1);
    for (int k = patches; k < spans; ++k) {
      std::size_t longest = 0;
      const auto length = [&](std::size_t i) { return (knots[i + 1] - knots[i]) / pieces[i]; };
      for (std::size_t i = 1; i < pieces.size(); ++i) {
        if (length(i) > length(longest) * (1.0 + 1.0e-9)) {
          longest = i;
        }
      }
      ++pieces[longest];
    }
    for (std::size_t i = 0; i < pieces.size(); ++i) {
      for (int k = 0; k < pieces[i]; ++k) {
        way.knots.push_back(k == 0 ? knots[i] : knots[i] + (knots[i + 1] - knots[i]) * k / pieces[i]);
        way.mults.push_back(k == 0 ? carried(mults[i]) : 1);
      }
    }
    way.knots.push_back(knots.back());
    way.mults.push_back(carried(mults.back()));
  } else {
    const double a = knots.front();
    const double b = knots.back();
    for (int i = 0; i <= spans; ++i) {
      way.knots.push_back(i == spans ? b : a + (b - a) * i / spans);
      way.mults.push_back(1);
    }
  }
  if (!way.periodic) {
    way.mults.front() = way.degree + 1;
    way.mults.back() = way.degree + 1;
  }
  return way;
}

// Whether the source runs smoothly across the seam of a closed direction.
bool smooth_seam(const FaceNet& face, bool u) {
  for (const double t : stations_inside(u ? face.v_own : face.u_own, 3, 9)) {
    gp_Pnt p;
    gp_Vec a, b, other;
    if (u) {
      face.source->D1(face.u1, t, p, a, other);
      face.source->D1(face.u2, t, p, b, other);
    } else {
      face.source->D1(t, face.v1, p, other, a);
      face.source->D1(t, face.v2, p, other, b);
    }
    if ((a - b).Magnitude() > 1.0e-6 * std::max(a.Magnitude(), b.Magnitude()) + 1.0e-9) {
      return false;
    }
  }
  return true;
}

// The control points of the fit: `u` and `v` applied to the source's
// points and end derivatives.
occ::handle<Geom_BSplineSurface> fitted(const FaceNet& face, const Way& u, const Way& v) {
  // An arc's knots are only those of its net: the surface has none there.
  const Fit fu = fit_of(u, face.map.u_angular ? std::vector<double>() : face.u_own);
  const Fit fv = fit_of(v, face.map.v_angular ? std::vector<double>() : face.v_own);
  const int mu = static_cast<int>(fu.samples.size());
  const int mv = static_cast<int>(fv.samples.size());
  const int nu = u.count();
  const int nv = v.count();
  // A row of data: its parameter and the derivative taken there.
  const auto place = [](const Way& way, const Fit& fit, int k, double& at) {
    const int m = static_cast<int>(fit.samples.size());
    if (k < m) {
      at = fit.samples[static_cast<std::size_t>(k)];
      return 0;
    }
    const int e = k - m;
    at = e < 3 ? way.knots.front() : way.knots.back();
    return (e % 3) < (e < 3 ? way.left : way.right) ? e % 3 : -1;
  };
  std::array<Matrix, 3> data{Matrix(mu + 6, mv + 6), Matrix(mu + 6, mv + 6), Matrix(mu + 6, mv + 6)};
  for (int i = 0; i < mu + 6; ++i) {
    double pu = 0.0;
    const int du = place(u, fu, i, pu);
    if (du < 0) {
      continue;
    }
    throw_if_cancelled();
    for (int j = 0; j < mv + 6; ++j) {
      double pv = 0.0;
      const int dv = place(v, fv, j, pv);
      if (dv < 0) {
        continue;
      }
      const gp_XYZ value = du + dv == 0 ? face.source->Value(pu, pv).XYZ() : face.source->DN(pu, pv, du, dv).XYZ();
      for (int k = 0; k < 3; ++k) {
        data[static_cast<std::size_t>(k)](i, j) = value.Coord(k + 1);
      }
    }
  }
  NCollection_Array2<gp_Pnt> poles(1, nu, 1, nv);
  for (int k = 0; k < 3; ++k) {
    const Matrix& f = data[static_cast<std::size_t>(k)];
    Matrix half(nu, mv + 6);
    for (int i = 0; i < nu; ++i) {
      for (int l = 0; l < mu + 6; ++l) {
        const double w = fu.map(i, l);
        if (w == 0.0) {
          continue;
        }
        for (int j = 0; j < mv + 6; ++j) {
          half(i, j) += w * f(l, j);
        }
      }
    }
    for (int i = 0; i < nu; ++i) {
      for (int j = 0; j < nv; ++j) {
        double sum = 0.0;
        for (int l = 0; l < mv + 6; ++l) {
          sum += half(i, l) * fv.map(j, l);
        }
        poles(i + 1, j + 1).SetCoord(k + 1, sum);
      }
    }
  }
  const auto arrays = [](const Way& way) {
    std::pair<NCollection_Array1<double>, NCollection_Array1<int>> out{
        NCollection_Array1<double>(1, way.spans() + 1), NCollection_Array1<int>(1, way.spans() + 1)};
    for (int i = 0; i <= way.spans(); ++i) {
      out.first(i + 1) = way.knots[static_cast<std::size_t>(i)];
      out.second(i + 1) = way.mults[static_cast<std::size_t>(i)];
    }
    return out;
  };
  const auto ku = arrays(u);
  const auto kv = arrays(v);
  return new Geom_BSplineSurface(poles, ku.first, kv.first, ku.second, kv.second, u.degree, v.degree, u.periodic,
                                 v.periodic);
}

// The normal curvature of the surface at `uv` square to its curve that runs
// along `way` in the parameters, and the unit normal there; none where the
// surface has no normal.
struct Across {
  gp_Pnt point;
  gp_Vec normal;
  double curvature = 0.0;
};

std::optional<Across> across_border(const Geom_Surface& surface, const gp_Pnt2d& uv, const gp_Vec2d& along_uv,
                                    const gp_Vec2d& range, double size) {
  Across out;
  gp_Vec du, dv, duu, dvv, duv;
  surface.D2(uv.X(), uv.Y(), out.point, du, dv, duu, dvv, duv);
  // At a side in one point what is left of a derivative is rounding.
  if (std::min(du.Magnitude() * range.X(), dv.Magnitude() * range.Y()) <= 1.0e-7 * size) {
    return std::nullopt;
  }
  gp_Vec normal = du.Crossed(dv);
  if (normal.Magnitude() <= 1.0e-9 * du.Magnitude() * dv.Magnitude() || normal.Magnitude() < 1.0e-14) {
    return std::nullopt;
  }
  normal.Normalize();
  out.normal = normal;
  const gp_Vec along = du * along_uv.X() + dv * along_uv.Y();
  if (along.Magnitude() < 1.0e-14) {
    return std::nullopt;
  }
  const gp_Vec way = normal.Crossed(along).Normalized();
  const double e11 = du.Dot(du);
  const double e12 = du.Dot(dv);
  const double e22 = dv.Dot(dv);
  const double det = e11 * e22 - e12 * e12;
  const double a = (way.Dot(du) * e22 - way.Dot(dv) * e12) / det;
  const double b = (way.Dot(dv) * e11 - way.Dot(du) * e12) / det;
  out.curvature = (duu * (a * a) + duv * (2.0 * a * b) + dvv * (b * b)).Dot(normal);
  return out;
}

// The curve an edge's points are held against: the edge's own, or the whole
// side of the net it lies on, along which a fit may run at another speed.
struct Track {
  occ::handle<Geom2d_Curve> curve;
  double first = 0.0;
  double last = 0.0;
  double turn = 0.0; // a closed one's whole length
};

Track track_of(const FaceEdge& edge, const FaceNet& face) {
  Track out{edge.curve, edge.first, edge.last, edge.ring ? edge.last - edge.first : 0.0};
  if (edge.side < 0) {
    return out;
  }
  const bool u_side = edge.side < 2;
  const gp_Pnt2d a = edge.curve->Value(edge.first);
  const gp_Pnt2d b = edge.curve->Value(edge.last);
  const double from = u_side ? a.Y() : a.X();
  const double to = u_side ? b.Y() : b.X();
  const double low = u_side ? face.v1 : face.u1;
  const double high = u_side ? face.v2 : face.u2;
  // Only an even straight line may be run on past the edge's ends.
  gp_Pnt2d p;
  gp_Vec2d slope, bend;
  edge.curve->D2(0.5 * (edge.first + edge.last), p, slope, bend);
  const double speed = (to - from) / (edge.last - edge.first);
  if (!edge.curve->IsKind(STANDARD_TYPE(Geom2d_Line)) || speed == 0.0) {
    return out;
  }
  const double t1 = edge.first + (low - from) / speed;
  const double t2 = edge.first + (high - from) / speed;
  out.first = std::min({t1, t2, edge.first});
  out.last = std::max({t1, t2, edge.last});
  const bool closed = u_side ? face.net->IsVPeriodic() : face.net->IsUPeriodic();
  out.turn = closed ? out.last - out.first : 0.0;
  return out;
}

// The place on the track nearest `p` on the surface, from `t` on, and its
// distance.
std::pair<double, double> nearest_on(const Geom_Surface& surface, const Track& track, const gp_Pnt& p, double t) {
  double nearest = t;
  double best = std::numeric_limits<double>::infinity();
  for (int round = 0; round < 12; ++round) {
    gp_Pnt2d uv;
    gp_Vec2d along;
    track.curve->D1(t, uv, along);
    gp_Pnt at;
    gp_Vec du, dv;
    surface.D1(uv.X(), uv.Y(), at, du, dv);
    const double distance = at.Distance(p);
    const bool nearer = distance < best * (1.0 - 1.0e-6);
    if (distance < best) {
      best = distance;
      nearest = t;
    }
    const gp_Vec slope = du * along.X() + dv * along.Y();
    if (!nearer || slope.SquareMagnitude() <= 0.0) {
      break;
    }
    t += gp_Vec(at, p).Dot(slope) / slope.SquareMagnitude();
    if (track.turn > 0.0) {
      t -= track.turn * std::floor((t - track.first) / track.turn);
    }
    t = std::clamp(t, track.first, track.last);
  }
  return {nearest, best};
}

// How far inside a side in one point its normals are taken, as a share of
// the surface.
constexpr double kInside = 1.0e-3;

// Throws in words where an edge of the face misses on the fit what it is
// to keep. Each point of the new edge is held against the nearest one of
// the old.
void check_borders(const std::vector<FaceEdge>& edges, const FaceNet& face, const Geom_BSplineSurface& net,
                   const BorderHolds& holds, BorderHold trims) {
  const double size = net_size(net);
  const std::array<bool, 4> points = collapsed_sides(net);
  const gp_Vec2d range(face.u2 - face.u1, face.v2 - face.v1);
  double gap = 0.0;
  double angle = 0.0;
  double curvature = 0.0; // as a share of what may differ
  for (const FaceEdge& edge : edges) {
    const BorderHold hold = edge.side < 0 ? trims : holds[static_cast<std::size_t>(edge.side)];
    if (hold == BorderHold::Free) {
      continue;
    }
    const Track track = track_of(edge, face);
    const std::vector<double> breaks = breaks_along(edge.curve, edge.first, edge.last, face, net);
    constexpr int kLeast = 240;
    gap = std::max(gap, largest_along(breaks, kLeast, [&](double t) {
      const gp_Pnt2d uv = edge.curve->Value(t);
      // Both ways: detail the fit lost lies off it, not the fit off that.
      return std::max(nearest_on(*face.source, track, net.Value(uv.X(), uv.Y()), t).second,
                      nearest_on(net, track, face.source->Value(uv.X(), uv.Y()), t).second);
    }));
    if (hold == BorderHold::G0 || gap > kBorderGap) {
      continue;
    }
    const auto both = [&](double t) {
      gp_Pnt2d uv, at;
      gp_Vec2d along, there;
      edge.curve->D1(t, uv, along);
      if (edge.side >= 0 && points[static_cast<std::size_t>(edge.side)]) {
        // A side in one point has its normals just inside it.
        const double in = edge.side == kUStart || edge.side == kVStart ? kInside : -kInside;
        uv.Translate(edge.side < 2 ? gp_Vec2d(in * range.X(), 0.0) : gp_Vec2d(0.0, in * range.Y()));
        return std::pair(across_border(*face.source, uv, along, range, size),
                         across_border(net, uv, along, range, size));
      }
      track.curve->D1(nearest_on(*face.source, track, net.Value(uv.X(), uv.Y()), t).first, at, there);
      return std::pair(across_border(*face.source, at, there, range, size), across_border(net, uv, along, range, size));
    };
    angle = std::max(angle, largest_along(breaks, kLeast, [&](double t) {
      const auto [was, is] = both(t);
      return was && is ? was->normal.Angle(is->normal) : 0.0;
    }));
    if (hold == BorderHold::G2) {
      curvature = std::max(curvature, largest_along(breaks, kLeast, [&](double t) {
        const auto [was, is] = both(t);
        if (!was || !is) {
          return 0.0;
        }
        const double limit = std::max(kBorderCurvature * std::max(std::abs(was->curvature), std::abs(is->curvature)),
                                      kFlatCurvature / size);
        return std::abs(was->curvature - is->curvature) / limit;
      }));
    }
  }
  const char* const more = "; use more patches or a higher degree";
  if (gap > kBorderGap) {
    throw std::invalid_argument("the rebuilt face would leave its borders by " + number(gap) + " mm (at most " +
                                number(kBorderGap) + " mm)" + more);
  }
  if (angle > kBorderAngle) {
    throw std::invalid_argument("the rebuilt face would turn from its tangents at the borders by " +
                                number(angle * 180.0 / kPi) + "° (at most 0.05°)" + more);
  }
  if (curvature > 1.0) {
    throw std::invalid_argument("the rebuilt face would not keep its curvature at the borders (" +
                                number(curvature) + " times what may differ)" + more);
  }
}

// The distance of `p` from the surface near (u, v), inside the range.
double distance_from(const Geom_Surface& surface, const gp_Pnt& p, double u, double v, const FaceNet& range,
                     bool u_free, bool v_free) {
  gp_Pnt at;
  gp_Vec du, dv;
  surface.D1(u, v, at, du, dv);
  double best = at.Distance(p);
  for (int i = 0; i < 12 && best > 1.0e-12; ++i) {
    const gp_Vec to(at, p);
    const double e11 = du.Dot(du);
    const double e12 = du.Dot(dv);
    const double e22 = dv.Dot(dv);
    const double r1 = to.Dot(du);
    const double r2 = to.Dot(dv);
    const double det = e11 * e22 - e12 * e12;
    double su = 0.0;
    double sv = 0.0;
    if (det > 1.0e-12 * e11 * e22) {
      su = (r1 * e22 - r2 * e12) / det;
      sv = (r2 * e11 - r1 * e12) / det;
    } else if (e11 > e22) {
      su = e11 > 0.0 ? r1 / e11 : 0.0;
    } else {
      sv = e22 > 0.0 ? r2 / e22 : 0.0;
    }
    bool better = false;
    for (double step = 1.0; step > 0.05; step *= 0.5) {
      double nu = u + step * su;
      double nv = v + step * sv;
      if (!u_free) {
        nu = std::clamp(nu, range.u1, range.u2);
      }
      if (!v_free) {
        nv = std::clamp(nv, range.v1, range.v2);
      }
      gp_Pnt np;
      gp_Vec ndu, ndv;
      surface.D1(nu, nv, np, ndu, ndv);
      const double d = np.Distance(p);
      if (d < best) {
        better = best - d > 1.0e-9 * best;
        best = d;
        u = nu;
        v = nv;
        at = np;
        du = ndu;
        dv = ndv;
        break;
      }
    }
    if (!better) {
      break;
    }
  }
  return best;
}

// The largest distance between the face's edges on `net` and where they
// were: the face can lie on its old surface and its edges slide along it.
double edge_deviation(const TopoDS_Face& face, const FaceNet& net) {
  double worst = 0.0;
  for (const FaceEdge& edge : face_edges(face, net)) {
    const Track track{edge.curve, edge.first, edge.last, edge.ring ? edge.last - edge.first : 0.0};
    const std::vector<double> breaks = breaks_along(edge.curve, edge.first, edge.last, net, *net.net);
    worst = std::max(worst, largest_along(breaks, 240, [&](double t) {
      const gp_Pnt2d uv = edge.curve->Value(t);
      return std::max(nearest_on(*net.source, track, net.net->Value(uv.X(), uv.Y()), t).second,
                      nearest_on(*net.net, track, net.source->Value(uv.X(), uv.Y()), t).second);
    }));
  }
  return worst;
}

} // namespace

gp_Pnt2d ParameterMap::operator()(const gp_Pnt2d& uv) const {
  return gp_Pnt2d(u_angular ? angular(uv.X(), u_knots, u_periodic) : uv.X(),
                  v_angular ? angular(uv.Y(), v_knots, v_periodic) : uv.Y());
}

double ParameterMap::back(double t, bool u) const {
  const std::vector<double>& knots = u ? u_knots : v_knots;
  if (!(u ? u_angular : v_angular) || t <= knots.front() || t >= knots.back()) {
    return t;
  }
  std::size_t span = 0;
  while (span + 2 < knots.size() && t > knots[span + 1]) {
    ++span;
  }
  const double a = knots[span];
  const double b = knots[span + 1];
  const double s = (t - a) / (b - a);
  return 0.5 * (a + b) + 2.0 * std::atan((2.0 * s - 1.0) * std::tan(0.25 * (b - a)));
}

std::vector<FaceEdge> face_edges(const TopoDS_Face& face, const FaceNet& net) {
  const TopoDS_Face forward = TopoDS::Face(face.Oriented(TopAbs_FORWARD));
  const double tu = 1.0e-7 * std::max(1.0, net.u2 - net.u1);
  const double tv = 1.0e-7 * std::max(1.0, net.v2 - net.v1);
  std::vector<FaceEdge> out;
  for (TopExp_Explorer it(forward, TopAbs_EDGE); it.More(); it.Next()) {
    FaceEdge edge;
    edge.edge = TopoDS::Edge(it.Current());
    if (BRep_Tool::Degenerated(edge.edge) || BRep_Tool::IsClosed(edge.edge, forward)) {
      continue;
    }
    edge.curve = BRep_Tool::CurveOnSurface(edge.edge, forward, edge.first, edge.last);
    if (edge.curve.IsNull()) {
      throw std::runtime_error("an edge has no curve on its face");
    }
    TopoDS_Vertex start;
    TopoDS_Vertex finish;
    TopExp::Vertices(edge.edge, start, finish);
    edge.ring = !start.IsNull() && start.IsSame(finish);
    std::array<bool, 4> on{!net.net->IsUPeriodic(), !net.net->IsUPeriodic(), !net.net->IsVPeriodic(),
                           !net.net->IsVPeriodic()};
    for (int i = 0; i <= 8; ++i) {
      const gp_Pnt2d uv = edge.curve->Value(edge.first + (edge.last - edge.first) * i / 8);
      on[kUStart] = on[kUStart] && std::abs(uv.X() - net.u1) <= tu;
      on[kUEnd] = on[kUEnd] && std::abs(uv.X() - net.u2) <= tu;
      on[kVStart] = on[kVStart] && std::abs(uv.Y() - net.v1) <= tv;
      on[kVEnd] = on[kVEnd] && std::abs(uv.Y() - net.v2) <= tv;
    }
    for (int side = 0; side < 4; ++side) {
      if (on[static_cast<std::size_t>(side)]) {
        edge.side = side;
      }
    }
    out.push_back(edge);
  }
  return out;
}

std::vector<double> joint_knots(const FaceNet& face, const Geom_BSplineSurface& net, bool u) {
  std::vector<double> all = u ? face.u_own : face.v_own;
  for (const double knot : u ? net.UKnots() : net.VKnots()) {
    all.push_back(face.map.back(knot, u));
  }
  std::sort(all.begin(), all.end());
  const double tiny = 1.0e-10 * (all.back() - all.front());
  std::vector<double> out;
  for (const double knot : all) {
    if (out.empty() || knot - out.back() > tiny) {
      out.push_back(knot);
    }
  }
  return out;
}

std::vector<double> joint_knots(const FaceNet& face, const Geom_BSplineSurface& net, bool u, double from, double to) {
  const std::vector<double> knots = joint_knots(face, net, u);
  const double period = (u ? net.IsUPeriodic() : net.IsVPeriodic()) ? knots.back() - knots.front() : 0.0;
  const double tiny = 1.0e-10 * (to - from);
  std::vector<double> out{from};
  const double turns = period > 0.0 ? std::floor((from - knots.front()) / period) : 0.0;
  const double most = period > 0.0 ? std::ceil((to - knots.front()) / period) : 0.0;
  for (double turn = turns; turn <= most; turn += 1.0) {
    for (const double knot : knots) {
      const double at = knot + turn * period;
      if (at > out.back() + tiny && at < to - tiny) {
        out.push_back(at);
      }
    }
  }
  out.push_back(to);
  return out;
}

std::vector<double> breaks_along(const occ::handle<Geom2d_Curve>& curve, double first, double last,
                                 const std::vector<double>& u_knots, double u_period,
                                 const std::vector<double>& v_knots, double v_period) {
  std::vector<double> breaks{first, last};
  const Geom2dAdaptor_Curve adaptor(curve, first, last);
  NCollection_Array1<double> smooth(1, adaptor.NbIntervals(GeomAbs_C2) + 1);
  adaptor.Intervals(smooth, GeomAbs_C2);
  breaks.insert(breaks.end(), smooth.begin(), smooth.end());
  const bool line = curve->IsKind(STANDARD_TYPE(Geom2d_Line));
  const int each = line ? 1 : std::max(8, 400 / (smooth.Length() - 1));
  for (const bool u : {true, false}) {
    const std::vector<double>& knots = u ? u_knots : v_knots;
    if (knots.empty()) {
      continue;
    }
    const double period = u ? u_period : v_period;
    const auto at = [&](double t) {
      const gp_Pnt2d p = curve->Value(t);
      return u ? p.X() : p.Y();
    };
    const auto slope = [&](double t) {
      gp_Pnt2d p;
      gp_Vec2d d;
      curve->D1(t, p, d);
      return u ? d.X() : d.Y();
    };
    // Pieces in which the coordinate only rises or only falls.
    const auto rising = [&](double a, double b) {
      const double fa = at(a);
      const double fb = at(b);
      const double low = std::min(fa, fb);
      const double high = std::max(fa, fb);
      const double from = period > 0.0 ? std::floor((low - knots.back()) / period) : 0.0;
      const double to = period > 0.0 ? std::ceil((high - knots.front()) / period) : 0.0;
      for (double turn = from; turn <= to; turn += 1.0) {
        for (auto it = std::lower_bound(knots.begin(), knots.end(), low - turn * period);
             it != knots.end() && *it + turn * period <= high; ++it) {
          const double knot = *it + turn * period;
          if (fa == fb) {
            continue; // along the knot
          }
          double x = a;
          double y = b;
          for (int k = 0; k < 60; ++k) {
            const double m = 0.5 * (x + y);
            ((at(m) < knot) == (fa < fb) ? x : y) = m;
          }
          breaks.push_back(fa == knot ? a : fb == knot ? b : 0.5 * (x + y));
        }
      }
    };
    for (int i = 1; i < smooth.Length(); ++i) {
      const double from = smooth(i);
      const double to = smooth(i + 1);
      for (int k = 0; k < each; ++k) {
        const double a = from + (to - from) * k / each;
        const double b = from + (to - from) * (k + 1) / each;
        const double sa = line ? 0.0 : slope(a);
        if (!line && sa * slope(b) < 0.0) {
          double x = a;
          double y = b;
          for (int n = 0; n < 50; ++n) {
            const double m = 0.5 * (x + y);
            ((slope(m) > 0.0) == (sa > 0.0) ? x : y) = m;
          }
          rising(a, x);
          rising(x, b);
        } else {
          rising(a, b);
        }
      }
    }
  }
  std::sort(breaks.begin(), breaks.end());
  std::vector<double> out{first};
  const double tiny = 1.0e-9 * (last - first);
  for (const double t : breaks) {
    if (t > out.back() + tiny && t < last - tiny) {
      out.push_back(t);
    }
  }
  out.push_back(last);
  return out;
}

std::vector<double> breaks_along(const occ::handle<Geom2d_Curve>& curve, double first, double last,
                                 const FaceNet& face, const Geom_BSplineSurface& net) {
  const std::vector<double> u = joint_knots(face, net, true);
  const std::vector<double> v = joint_knots(face, net, false);
  return breaks_along(curve, first, last, u, net.IsUPeriodic() ? u.back() - u.front() : 0.0, v,
                      net.IsVPeriodic() ? v.back() - v.front() : 0.0);
}

double largest_along(const std::vector<double>& breaks, int least, const std::function<double(double)>& value) {
  const int pieces = static_cast<int>(breaks.size()) - 1;
  const int each = std::max(4, (least + pieces - 1) / std::max(1, pieces));
  std::vector<std::pair<double, double>> places; // place, value
  for (std::size_t k = 0; k + 1 < breaks.size(); ++k) {
    for (int i = 0; i < each; ++i) {
      const double t = breaks[k] + (breaks[k + 1] - breaks[k]) * i / each;
      places.emplace_back(t, value(t));
    }
  }
  places.emplace_back(breaks.back(), value(breaks.back()));
  std::vector<std::size_t> peaks;
  double worst = 0.0;
  for (std::size_t i = 0; i < places.size(); ++i) {
    worst = std::max(worst, places[i].second);
    if ((i == 0 || places[i].second >= places[i - 1].second) &&
        (i + 1 == places.size() || places[i].second >= places[i + 1].second)) {
      peaks.push_back(i);
    }
  }
  const std::size_t tops = std::min<std::size_t>(8, peaks.size());
  std::partial_sort(peaks.begin(), peaks.begin() + static_cast<std::ptrdiff_t>(tops), peaks.end(),
                    [&](std::size_t a, std::size_t b) { return places[a].second > places[b].second; });
  for (std::size_t k = 0; k < tops; ++k) {
    const std::size_t i = peaks[k];
    double low = places[i == 0 ? 0 : i - 1].first;
    double high = places[std::min(i + 1, places.size() - 1)].first;
    for (int round = 0; round < 30; ++round) {
      const double a = low + (high - low) / 3.0;
      const double b = high - (high - low) / 3.0;
      const double fa = value(a);
      const double fb = value(b);
      worst = std::max({worst, fa, fb});
      (fa < fb ? low : high) = fa < fb ? a : b;
    }
  }
  return worst;
}

std::vector<double> stations_inside(const std::vector<double>& knots, int each, int least) {
  const int pieces = static_cast<int>(knots.size()) - 1;
  const int count = std::max(each, (least + pieces - 1) / std::max(1, pieces));
  std::vector<double> out;
  for (std::size_t k = 0; k + 1 < knots.size(); ++k) {
    for (int i = 0; i < count; ++i) {
      out.push_back(knots[k] + (knots[k + 1] - knots[k]) * (i + 0.5) / count);
    }
  }
  return out;
}

std::vector<bool> shaping_trims(const FaceNet& face, const std::vector<FaceEdge>& edges) {
  const Geom_BSplineSurface& net = *face.net;
  const auto way = [&net](bool u) {
    Way out;
    out.degree = u ? net.UDegree() : net.VDegree();
    out.knots = knots_of(u ? net.UKnots() : net.VKnots());
    out.mults = multiplicities_of(u ? net.UMultiplicities() : net.VMultiplicities());
    out.periodic = u ? net.IsUPeriodic() : net.IsVPeriodic();
    return out;
  };
  const Way u = way(true);
  const Way v = way(false);
  const Basis bu(u);
  const Basis bv(v);
  // The control points that count in the patch at `t`, and in the one
  // beside it where `t` lies on a knot.
  const auto rows = [](const Way& of, const Basis& basis, double t) {
    const double from = of.knots.front();
    const double period = of.knots.back() - from;
    if (of.periodic) {
      t -= period * std::floor((t - from) / period);
    }
    const double tiny = 1.0e-7 * period;
    std::vector<int> out;
    const auto take = [&](int span) {
      const double middle =
          0.5 * (of.knots[static_cast<std::size_t>(span)] + of.knots[static_cast<std::size_t>(span) + 1]);
      const int start = basis.at(middle, span).start;
      for (int i = 0; i <= of.degree; ++i) {
        out.push_back(basis.index(start + i));
      }
    };
    for (int span = 0; span < of.spans(); ++span) {
      if (t > of.knots[static_cast<std::size_t>(span)] - tiny && t < of.knots[static_cast<std::size_t>(span) + 1] + tiny) {
        take(span);
      }
    }
    if (of.periodic && (t < from + tiny || t > of.knots.back() - tiny)) {
      take(0);
      take(of.spans() - 1);
    }
    return out;
  };
  const std::size_t nv = static_cast<std::size_t>(net.NbVPoles());
  std::vector<bool> out(static_cast<std::size_t>(net.NbUPoles()) * nv, false);
  for (const FaceEdge& edge : edges) {
    if (edge.side >= 0) {
      continue;
    }
    const std::vector<double> breaks = breaks_along(edge.curve, edge.first, edge.last, face, net);
    for (std::size_t k = 0; k + 1 < breaks.size(); ++k) {
      const gp_Pnt2d at = face.map(edge.curve->Value(0.5 * (breaks[k] + breaks[k + 1])));
      const std::vector<int> across = rows(v, bv, at.Y());
      for (const int i : rows(u, bu, at.X())) {
        for (const int j : across) {
          out[static_cast<std::size_t>(i) * nv + static_cast<std::size_t>(j)] = true;
        }
      }
    }
  }
  return out;
}

FaceNet face_net(const TopoDS_Face& face) {
  FaceNet out;
  occ::handle<Geom_Surface> surface = BRep_Tool::Surface(face);
  if (surface.IsNull()) {
    throw std::invalid_argument("the face has no surface");
  }
  while (const occ::handle<Geom_RectangularTrimmedSurface> trimmed =
             occ::down_cast<Geom_RectangularTrimmedSurface>(surface)) {
    surface = trimmed->BasisSurface();
  }
  out.source = surface;
  BRepTools::UVBounds(face, out.u1, out.u2, out.v1, out.v2);
  bool u_closed = false;
  bool v_closed = false;
  out.natural = bounded_by_box(face, out.u1, out.u2, out.v1, out.v2, u_closed, v_closed);
  double su1 = 0, su2 = 0, sv1 = 0, sv2 = 0;
  surface->Bounds(su1, su2, sv1, sv2);
  const bool u_periodic = surface->IsUPeriodic();
  const bool v_periodic = surface->IsVPeriodic();

  occ::handle<Geom_BSplineSurface> net;
  const bool own_net = surface->IsKind(STANDARD_TYPE(Geom_BSplineSurface)) ||
                       surface->IsKind(STANDARD_TYPE(Geom_BezierSurface));
  if (own_net) {
    net = occ::down_cast<Geom_BSplineSurface>(GeomConvert::SurfaceToBSplineSurface(surface)->Copy());
    // The face's part of it where the face is that part alone; a direction
    // the face closes in stays whole.
    double a1 = su1, a2 = su2, b1 = sv1, b2 = sv2;
    bool cut = false;
    if (out.natural && !u_closed && (out.u1 > su1 + 1.0e-9 * (su2 - su1) || out.u2 < su2 - 1.0e-9 * (su2 - su1))) {
      a1 = out.u1;
      a2 = out.u2;
      cut = true;
    }
    if (out.natural && !v_closed && (out.v1 > sv1 + 1.0e-9 * (sv2 - sv1) || out.v2 < sv2 - 1.0e-9 * (sv2 - sv1))) {
      b1 = out.v1;
      b2 = out.v2;
      cut = true;
    }
    const auto clamped = [&net](bool u) {
      return u ? net->IsUPeriodic() || (net->UMultiplicity(1) > net->UDegree() &&
                                        net->UMultiplicity(net->NbUKnots()) > net->UDegree())
               : net->IsVPeriodic() || (net->VMultiplicity(1) > net->VDegree() &&
                                        net->VMultiplicity(net->NbVKnots()) > net->VDegree());
    };
    if (cut || !clamped(true) || !clamped(false)) {
      net->Segment(a1, a2, b1, b2);
    }
    out.u1 = a1;
    out.u2 = a2;
    out.v1 = b1;
    out.v2 = b2;
  } else {
    // The surface over the face's range; the whole turn from its start
    // where the face closes.
    if (u_closed && u_periodic) {
      out.u1 = su1;
      out.u2 = su2;
    }
    if (v_closed && v_periodic) {
      out.v1 = sv1;
      out.v2 = sv2;
    }
    if (!u_periodic) {
      out.u1 = std::max(out.u1, su1);
      out.u2 = std::min(out.u2, su2);
    }
    if (!v_periodic) {
      out.v1 = std::max(out.v1, sv1);
      out.v2 = std::min(out.v2, sv2);
    }
    const bool u_whole = u_closed && u_periodic;
    const bool v_whole = v_closed && v_periodic;
    occ::handle<Geom_Surface> part = surface;
    if (!u_whole && !v_whole) {
      part = new Geom_RectangularTrimmedSurface(surface, out.u1, out.u2, out.v1, out.v2);
    } else if (!v_whole) {
      part = new Geom_RectangularTrimmedSurface(surface, out.v1, out.v2, false);
    } else if (!u_whole) {
      part = new Geom_RectangularTrimmedSurface(surface, out.u1, out.u2, true);
    }
    net = occ::down_cast<Geom_BSplineSurface>(GeomConvert::SurfaceToBSplineSurface(part)->Copy());
  }
  if (u_closed && !net->IsUPeriodic()) {
    net->SetUPeriodic();
  }
  if (v_closed && !net->IsVPeriodic()) {
    net->SetVPeriodic();
  }
  set_range(*net, true, out.u1, out.u2);
  set_range(*net, false, out.v1, out.v2);
  out.net = net;
  out.u_own = knots_of(net->UKnots());
  out.v_own = knots_of(net->VKnots());

  // How the source's parameters run on the net.
  out.map.u_knots = knots_of(net->UKnots());
  out.map.v_knots = knots_of(net->VKnots());
  out.map.u_periodic = net->IsUPeriodic();
  out.map.v_periodic = net->IsVPeriodic();
  const double same = std::max(kSame, 1.0e-9 * net_size(*net));
  double best = map_error(*surface, *net, out.map, out.u1, out.u2, out.v1, out.v2);
  if (best > same && !own_net) {
    for (const auto& [u, v] : {std::pair(true, false), std::pair(false, true), std::pair(true, true)}) {
      if ((u && !weighted(*net, true)) || (v && !weighted(*net, false))) {
        continue;
      }
      ParameterMap map = out.map;
      map.u_angular = u;
      map.v_angular = v;
      const double error = map_error(*surface, *net, map, out.u1, out.u2, out.v1, out.v2);
      if (error < best) {
        best = error;
        out.map = map;
      }
      if (best <= same) {
        break;
      }
    }
  }
  if (best > std::max(kConverted, same)) {
    throw std::invalid_argument("the face's surface could not be turned into a B-spline surface");
  }
  out.conversion = best <= same ? 0.0 : best;
  return out;
}

std::array<bool, 4> collapsed_sides(const Geom_BSplineSurface& net) {
  std::array<bool, 4> out{};
  const int nu = net.NbUPoles();
  const int nv = net.NbVPoles();
  for (int side = 0; side < 4; ++side) {
    const bool u_side = side < 2;
    if (u_side ? net.IsUPeriodic() : net.IsVPeriodic()) {
      continue;
    }
    const auto pole = [&](int k) {
      return u_side ? net.Pole(side == kUStart ? 1 : nu, k) : net.Pole(k, side == kVStart ? 1 : nv);
    };
    bool point = true;
    for (int k = 2; k <= (u_side ? nv : nu) && point; ++k) {
      point = pole(k).Distance(pole(1)) <= Precision::Confusion();
    }
    out[static_cast<std::size_t>(side)] = point;
  }
  return out;
}

Refit refit(const TopoDS_Face& of, const FaceNet& face, const NetFit& fit, const BorderHolds& holds,
            BorderHold trims) {
  for (const int degree : {fit.u_degree, fit.v_degree}) {
    if (degree < 0 || degree > kMostDegree) {
      throw std::invalid_argument("a rebuilt face's degree is 1 to " + std::to_string(kMostDegree));
    }
  }
  for (const int spans : {fit.u_spans, fit.v_spans}) {
    if (spans < 0 || spans > kMostSpans) {
      throw std::invalid_argument("a rebuilt face has 1 to " + std::to_string(kMostSpans) + " patches each way");
    }
  }
  Refit out;
  out.face = face;
  Way u = way_of(*face.net, true, fit.u_degree, fit.u_spans);
  Way v = way_of(*face.net, false, fit.v_degree, fit.v_spans);
  if (u.exact && v.exact) {
    // The same surface: degrees raised, knots inserted, weights kept.
    const occ::handle<Geom_BSplineSurface> net = occ::down_cast<Geom_BSplineSurface>(face.net->Copy());
    if (u.degree > net->UDegree() || v.degree > net->VDegree()) {
      net->IncreaseDegree(u.degree, v.degree);
    }
    for (const bool along_u : {true, false}) {
      const Way& way = along_u ? u : v;
      if (way.spans() == (along_u ? net->NbUKnots() : net->NbVKnots()) - 1) {
        continue;
      }
      NCollection_Array1<double> knots(1, way.spans() + 1);
      NCollection_Array1<int> mults(1, way.spans() + 1);
      for (int i = 0; i <= way.spans(); ++i) {
        knots(i + 1) = way.knots[static_cast<std::size_t>(i)];
        mults(i + 1) = 1;
      }
      const double tolerance = 1.0e-9 * (way.knots.back() - way.knots.front());
      along_u ? net->InsertUKnots(knots, mults, tolerance, false) : net->InsertVKnots(knots, mults, tolerance, false);
    }
    out.face.net = net;
    out.exact = true;
    return out;
  }
  u.exact = u.exact && !face.map.u_angular && !weighted(*face.net, true);
  v.exact = v.exact && !face.map.v_angular && !weighted(*face.net, false);
  const std::array<bool, 4> points = collapsed_sides(*face.net);
  // The sides the face has an edge at; a side it is trimmed off is free.
  const std::vector<FaceEdge> edges = face_edges(of, face);
  std::array<bool, 4> with_edge{};
  for (const FaceEdge& edge : edges) {
    if (edge.side >= 0) {
      with_edge[static_cast<std::size_t>(edge.side)] = true;
    }
  }
  std::array<bool, 2> open_seam{};
  for (const bool along_u : {true, false}) {
    Way& way = along_u ? u : v;
    if (way.exact) {
      continue; // every row is held already
    }
    const char* const direction = along_u ? "U" : "V";
    if (way.periodic) {
      if (smooth_seam(face, along_u)) {
        if (way.count() <= way.degree) {
          throw std::invalid_argument(std::string("the face closes in ") + direction + ": a degree of " +
                                      std::to_string(way.degree) + " needs at least " +
                                      std::to_string(way.degree + 1) + " patches there");
        }
        continue;
      }
      // A crease at the seam: an open fit whose ends meet.
      way.periodic = false;
      way.mults.front() = way.degree + 1;
      way.mults.back() = way.degree + 1;
      way.left = 1;
      way.right = 1;
      open_seam[along_u ? 0 : 1] = true;
      continue;
    }
    const std::size_t start = along_u ? kUStart : kVStart;
    const auto held = [&](std::size_t side) {
      return with_edge[side] ? std::min(static_cast<int>(holds[side]), way.degree + 1) : 0;
    };
    way.left = held(start);
    way.right = held(start + 1);
    if (way.left + way.right > way.count()) {
      throw std::invalid_argument(std::string("the rebuilt face has too few control points in ") + direction +
                                  " to keep its borders; use more patches or a higher degree");
    }
    // A side that is a point stays one, and round there where that fits.
    for (int& end : {std::ref(way.left), std::ref(way.right)}) {
      const std::size_t side = &end == &way.left ? start : start + 1;
      while (points[side] && end < 2 && way.left + way.right < way.count()) {
        ++end;
      }
    }
  }
  const occ::handle<Geom_BSplineSurface> net = fitted(face, u, v);
  for (int side = 0; side < 4; ++side) {
    if (!points[static_cast<std::size_t>(side)]) {
      continue;
    }
    const bool u_side = side < 2;
    const int along = u_side ? net->NbVPoles() : net->NbUPoles();
    const gp_Pnt tip = u_side ? face.net->Pole(side == kUStart ? 1 : face.net->NbUPoles(), 1)
                              : face.net->Pole(1, side == kVStart ? 1 : face.net->NbVPoles());
    for (int k = 1; k <= along; ++k) {
      u_side ? net->SetPole(side == kUStart ? 1 : net->NbUPoles(), k, tip)
             : net->SetPole(k, side == kVStart ? 1 : net->NbVPoles(), tip);
    }
  }
  if (open_seam[0]) {
    net->SetUPeriodic();
  }
  if (open_seam[1]) {
    net->SetVPeriodic();
  }
  out.face.net = net;
  out.face.map = ParameterMap();
  out.face.conversion = 0.0;
  check_borders(edges, out.face, *net, holds, trims);
  return out;
}

double largest_deviation(const TopoDS_Face& face, const FaceNet& net) {
  const Geom_BSplineSurface& surface = *net.net;
  const bool u_free = surface.IsUPeriodic();
  const bool v_free = surface.IsVPeriodic();
  std::optional<BRepTopAdaptor_FClass2d> inside;
  double u1 = net.u1, u2 = net.u2, v1 = net.v1, v2 = net.v2;
  if (!net.natural) {
    inside.emplace(face, 1.0e-9);
    BRepTools::UVBounds(face, u1, u2, v1, v2);
    if (!u_free) {
      u1 = std::max(u1, net.u1);
      u2 = std::min(u2, net.u2);
    }
    if (!v_free) {
      v1 = std::max(v1, net.v1);
      v2 = std::min(v2, net.v2);
    }
  }
  double best = 0.0;
  const auto deviation = [&](double u, double v) {
    if (u < u1 || u > u2 || v < v1 || v > v2 ||
        (inside && inside->Perform(gp_Pnt2d(u, v)) == TopAbs_OUT)) {
      return -1.0;
    }
    const gp_Pnt is = surface.Value(u, v);
    const gp_Pnt was = net.source->Value(u, v);
    // No point is farther from the other surface than from this one.
    const double most = is.Distance(was);
    if (most <= 0.5 * best) {
      return most;
    }
    const double value = std::max(distance_from(*net.source, is, u, v, net, u_free, v_free),
                                  distance_from(surface, was, u, v, net, u_free, v_free));
    best = std::max(best, value);
    return value;
  };
  // Between the knots of both nets, and on the range's ends.
  const auto places_along = [](const std::vector<double>& knots, double a, double b) {
    const std::size_t pieces = knots.size() - 1;
    std::vector<double> out = stations_inside(knots, pieces <= 40 ? 6 : pieces <= 100 ? 4 : 3, 48);
    out.push_back(a);
    out.push_back(b);
    std::sort(out.begin(), out.end());
    return out;
  };
  const std::vector<double> along_u = places_along(joint_knots(net, surface, true, u1, u2), u1, u2);
  const std::vector<double> along_v = places_along(joint_knots(net, surface, false, v1, v2), v1, v2);
  struct Place {
    double value, u, v;
    std::size_t i, j;
  };
  std::vector<Place> places;
  for (std::size_t i = 0; i < along_u.size(); ++i) {
    throw_if_cancelled();
    for (std::size_t j = 0; j < along_v.size(); ++j) {
      const double value = deviation(along_u[i], along_v[j]);
      if (value >= 0.0) {
        places.push_back({value, along_u[i], along_v[j], i, j});
      }
    }
  }
  // The largest ones climbed to their peaks, each from another place.
  std::sort(places.begin(), places.end(), [](const Place& a, const Place& b) { return a.value > b.value; });
  std::vector<Place> tops;
  for (const Place& place : places) {
    if (tops.size() == 12 || place.value < 0.5 * places.front().value) {
      break;
    }
    if (std::none_of(tops.begin(), tops.end(), [&](const Place& top) {
          return std::max(top.i, place.i) - std::min(top.i, place.i) <= 2 &&
                 std::max(top.j, place.j) - std::min(top.j, place.j) <= 2;
        })) {
      tops.push_back(place);
    }
  }
  double worst = 0.0;
  for (const Place& top : tops) {
    Place at = top;
    const auto width = [](const std::vector<double>& along, std::size_t k) {
      return std::max(k > 0 ? along[k] - along[k - 1] : 0.0, k + 1 < along.size() ? along[k + 1] - along[k] : 0.0);
    };
    double du = width(along_u, top.i);
    double dv = width(along_v, top.j);
    for (int round = 0; round < 24; ++round) {
      bool moved = false;
      for (const auto& [a, b] : {std::pair(du, 0.0), std::pair(-du, 0.0), std::pair(0.0, dv), std::pair(0.0, -dv)}) {
        const double value = deviation(at.u + a, at.v + b);
        if (value > at.value) {
          at.value = value;
          at.u += a;
          at.v += b;
          moved = true;
        }
      }
      if (!moved) {
        du *= 0.5;
        dv *= 0.5;
      }
    }
    worst = std::max(worst, at.value);
  }
  return std::max(worst, edge_deviation(face, net));
}

} // namespace mitcad::geometry::detail
