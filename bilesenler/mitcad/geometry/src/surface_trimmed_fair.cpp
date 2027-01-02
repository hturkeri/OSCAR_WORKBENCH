// SPDX-License-Identifier: MIT
// Fair Surface on a trimmed face (surface_fills.hpp, fair_surface): the
// control points that shape the surface along any of the face's edges are
// held, so the face keeps every edge and its tangent planes there exactly;
// the rest are faired as those of a whole face are. A net too coarse to
// leave enough points free is refined first (the same surface).
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <stdexcept>
#include <string>
#include <vector>

#include <BRepTools.hxx>
#include <BRepTopAdaptor_FClass2d.hxx>
#include <BRep_Tool.hxx>
#include <Geom2d_Curve.hxx>
#include <GeomConvert.hxx>
#include <Geom_BSplineSurface.hxx>
#include <Geom_Surface.hxx>
#include <NCollection_Array1.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <gp_Pnt2d.hxx>

#include "face_select.hpp"
#include "surface_chains.hpp"
#include "util.hpp"

namespace mitcad::geometry::detail {
namespace {

std::size_t at(int i) { return static_cast<std::size_t>(i); }

// The flat knots of one way.
std::vector<double> flat_knots(const Geom_BSplineSurface& net, bool along_u) {
  std::vector<double> flat;
  const int n = along_u ? net.NbUKnots() : net.NbVKnots();
  for (int k = 1; k <= n; ++k) {
    flat.insert(flat.end(), at(along_u ? net.UMultiplicity(k) : net.VMultiplicity(k)),
                along_u ? net.UKnot(k) : net.VKnot(k));
  }
  return flat;
}

// The control points of a face's net: which hold its edges, and where each
// lies in the parameters.
struct Net {
  int nu = 0;
  int nv = 0;
  std::vector<double> u, v; // the poles' places (their knots' averages)
  std::vector<char> held;
  int free_inside = 0; // free poles over the face
  int inside = 0;      // poles over the face

  std::size_t index(int i, int j) const { return at(i) * at(nv) + at(j); }
};

std::vector<double> pole_places(const std::vector<double>& flat, int degree) {
  std::vector<double> places;
  for (std::size_t i = 0; i + at(degree) + 1 < flat.size(); ++i) {
    double sum = 0.0;
    for (int k = 1; k <= degree; ++k) {
      sum += flat[i + at(k)];
    }
    places.push_back(sum / degree);
  }
  return places;
}

Net net_of(const Geom_BSplineSurface& surface, const TopoDS_Face& face, bool keep_tangents) {
  Net net;
  net.nu = surface.NbUPoles();
  net.nv = surface.NbVPoles();
  const std::vector<double> ku = flat_knots(surface, true);
  const std::vector<double> kv = flat_knots(surface, false);
  net.u = pole_places(ku, surface.UDegree());
  net.v = pole_places(kv, surface.VDegree());
  net.held.assign(at(net.nu) * at(net.nv), 0);
  const int border = keep_tangents ? 2 : 1;
  // The rows that shape the surface over [low, high] of one way: at the
  // range's end the outer rows alone.
  const auto rows = [border](const std::vector<double>& flat, int degree, int count, double low, double high) {
    const double tiny = 1.0e-7 * (flat.back() - flat.front());
    if (high <= flat.front() + tiny) {
      return std::pair{0, border - 1};
    }
    if (low >= flat.back() - tiny) {
      return std::pair{count - border, count - 1};
    }
    int first = count;
    int last = -1;
    for (int i = 0; i < count; ++i) {
      if (flat[at(i)] < high + tiny && flat[at(i + degree + 1)] > low - tiny) {
        first = std::min(first, i);
        last = std::max(last, i);
      }
    }
    return std::pair{first, last};
  };
  for (TopExp_Explorer it(face, TopAbs_EDGE); it.More(); it.Next()) {
    const TopoDS_Edge& edge = TopoDS::Edge(it.Current());
    double first = 0.0;
    double last = 0.0;
    const occ::handle<Geom2d_Curve> curve = BRep_Tool::CurveOnSurface(edge, face, first, last);
    if (curve.IsNull()) {
      throw std::runtime_error("fair surface: an edge has no curve on its face");
    }
    constexpr int kSteps = 400;
    gp_Pnt2d before = curve->Value(first);
    for (int i = 1; i <= kSteps; ++i) {
      const gp_Pnt2d next = curve->Value(first + (last - first) * i / kSteps);
      const auto [i1, i2] =
          rows(ku, surface.UDegree(), net.nu, std::min(before.X(), next.X()), std::max(before.X(), next.X()));
      const auto [j1, j2] =
          rows(kv, surface.VDegree(), net.nv, std::min(before.Y(), next.Y()), std::max(before.Y(), next.Y()));
      for (int a = i1; a <= i2; ++a) {
        for (int b = j1; b <= j2; ++b) {
          net.held[net.index(a, b)] = 1;
        }
      }
      before = next;
    }
  }
  // The net's own border stays, as a whole face's does.
  for (int i = 0; i < net.nu; ++i) {
    for (int j = 0; j < net.nv; ++j) {
      if (i < border || j < border || i >= net.nu - border || j >= net.nv - border) {
        net.held[net.index(i, j)] = 1;
      }
    }
  }
  BRepTopAdaptor_FClass2d over(face, 1.0e-9);
  for (int i = 0; i < net.nu; ++i) {
    for (int j = 0; j < net.nv; ++j) {
      if (over.Perform(gp_Pnt2d(net.u[at(i)], net.v[at(j)])) == TopAbs_IN) {
        ++net.inside;
        net.free_inside += net.held[net.index(i, j)] == 0 ? 1 : 0;
      }
    }
  }
  return net;
}

// Each span of the net's knots within the face's range split into `parts`.
occ::handle<Geom_BSplineSurface> refined(const occ::handle<Geom_BSplineSurface>& surface, int parts, double u1,
                                         double u2, double v1, double v2) {
  occ::handle<Geom_BSplineSurface> fine = occ::down_cast<Geom_BSplineSurface>(surface->Copy());
  if (parts == 1) {
    return fine;
  }
  for (const bool along_u : {true, false}) {
    const double low = along_u ? u1 : v1;
    const double high = along_u ? u2 : v2;
    std::vector<double> added;
    const int n = along_u ? surface->NbUKnots() : surface->NbVKnots();
    for (int k = 1; k < n; ++k) {
      const double a = along_u ? surface->UKnot(k) : surface->VKnot(k);
      const double b = along_u ? surface->UKnot(k + 1) : surface->VKnot(k + 1);
      if (b <= low || a >= high) {
        continue;
      }
      for (int i = 1; i < parts; ++i) {
        added.push_back(a + (b - a) * i / parts);
      }
    }
    if (added.empty()) {
      continue;
    }
    NCollection_Array1<double> knots(1, static_cast<int>(added.size()));
    NCollection_Array1<int> mults(1, static_cast<int>(added.size()));
    for (int k = 1; k <= knots.Length(); ++k) {
      knots(k) = added[at(k - 1)];
      mults(k) = 1;
    }
    along_u ? fine->InsertUKnots(knots, mults, 1.0e-12, false) : fine->InsertVKnots(knots, mults, 1.0e-12, false);
  }
  return fine;
}

// The free poles stepped down the net's bending as fair_net steps a whole
// face's (surface_fills.cpp), the net's uneven spacing counted, so that a
// flat or evenly sloped net stays as it is.
bool fair(Geom_BSplineSurface& surface, const Net& net, const Fairing& fairing, long iterations) {
  std::vector<gp_XYZ> poles(net.held.size());
  for (int i = 0; i < net.nu; ++i) {
    for (int j = 0; j < net.nv; ++j) {
      poles[net.index(i, j)] = surface.Pole(i + 1, j + 1).XYZ();
    }
  }
  const std::vector<gp_XYZ> original = poles;
  // How much each neighbour counts one way: a straight line through the
  // neighbours gives the pole.
  const auto shares = [](const std::vector<double>& places) {
    std::vector<double> ahead(places.size(), 0.5);
    for (std::size_t i = 1; i + 1 < places.size(); ++i) {
      const double whole = places[i + 1] - places[i - 1];
      ahead[i] = whole > 0.0 ? (places[i] - places[i - 1]) / whole : 0.5;
    }
    return ahead;
  };
  const std::vector<double> su = shares(net.u);
  const std::vector<double> sv = shares(net.v);
  const auto bend = [&](const std::vector<gp_XYZ>& grid, int i, int j) {
    return (grid[net.index(i - 1, j)] * (1.0 - su[at(i)]) + grid[net.index(i + 1, j)] * su[at(i)] +
            grid[net.index(i, j - 1)] * (1.0 - sv[at(j)]) + grid[net.index(i, j + 1)] * sv[at(j)]) *
               0.5 -
           grid[net.index(i, j)];
  };
  const double step = 0.25 * fairing.strength;
  std::vector<gp_XYZ> first(poles.size());
  for (long round = 0; round < iterations; ++round) {
    if (round % 64 == 0) {
      throw_if_cancelled();
    }
    double farthest = 0.0;
    for (int i = 1; i < net.nu - 1; ++i) {
      for (int j = 1; j < net.nv - 1; ++j) {
        first[net.index(i, j)] = bend(poles, i, j);
      }
    }
    for (int i = 1; i < net.nu - 1; ++i) {
      for (int j = 1; j < net.nv - 1; ++j) {
        const std::size_t k = net.index(i, j);
        if (net.held[k] != 0) {
          continue;
        }
        gp_XYZ offset = poles[k] - bend(first, i, j) * step - original[k];
        const double length = offset.Modulus();
        if (length > fairing.tolerance) {
          offset *= fairing.tolerance / length;
        }
        farthest = std::max(farthest, (original[k] + offset - poles[k]).Modulus());
        poles[k] = original[k] + offset;
      }
    }
    if (farthest <= 1.0e-9 * fairing.tolerance) {
      break;
    }
  }
  bool moved = false;
  for (int i = 0; i < net.nu; ++i) {
    for (int j = 0; j < net.nv; ++j) {
      const std::size_t k = net.index(i, j);
      if (net.held[k] == 0 && (poles[k] - original[k]).Modulus() > 1.0e-12) {
        moved = true;
        surface.SetPole(i + 1, j + 1, gp_Pnt(poles[k]));
      }
    }
  }
  return moved;
}

} // namespace

TopoDS_Face faired_trimmed_face(const Shape& body, int f, const Fairing& fairing) {
  const TopoDS_Face face = TopoDS::Face(body.face(f).Oriented(TopAbs_FORWARD));
  double u1 = 0, u2 = 0, v1 = 0, v2 = 0;
  BRepTools::UVBounds(face, u1, u2, v1, v2);
  occ::handle<Geom_BSplineSurface> whole = GeomConvert::SurfaceToBSplineSurface(BRep_Tool::Surface(face));
  whole = occ::down_cast<Geom_BSplineSurface>(whole->Copy());
  if (whole->IsUPeriodic() || whole->IsVPeriodic()) {
    whole->Segment(u1, u2, v1, v2);
  }
  // Refined until a third of the poles over the face are free.
  constexpr int kMostPoles = 60000;
  occ::handle<Geom_BSplineSurface> surface;
  Net net;
  int parts = 0;
  for (const int tried : {1, 2, 4, 8, 16, 32}) {
    const occ::handle<Geom_BSplineSurface> fine = refined(whole, tried, u1, u2, v1, v2);
    if (tried > 1 && fine->NbUPoles() * fine->NbVPoles() > kMostPoles) {
      break;
    }
    const Net next = net_of(*fine, face, fairing.keep_edges);
    surface = fine;
    net = next;
    parts = tried;
    if (3 * net.free_inside >= net.inside && net.free_inside >= 9) {
      break;
    }
  }
  const std::string name = primary_name(body, f);
  if (net.free_inside == 0) {
    throw std::invalid_argument(
        face_error(name,
                   "fair surface: the face's edges leave no control points free to move; its trims lie too close "
                   "together for its surface",
                   "fair surface: every control point of face " + name + " holds one of its edges"));
  }
  // Bending falls with the fourth power of the spacing: as many more steps
  // on a finer net as give the smoothing asked, as far as the time allows.
  constexpr double kMostWork = 4.0e8;
  const double wanted = static_cast<double>(fairing.iterations) * std::pow(parts, 4);
  const long rounds = std::max<long>(
      fairing.iterations, static_cast<long>(std::min(wanted, kMostWork / static_cast<double>(net.held.size()))));
  if (!fair(*surface, net, fairing, rounds)) {
    return TopoDS_Face();
  }
  TopoDS_Face result = retrimmed(body.face(f), surface, "fair surface");
  // The edges are held by construction; measured all the same.
  for (TopExp_Explorer it(face, TopAbs_EDGE); it.More(); it.Next()) {
    double first = 0.0;
    double last = 0.0;
    const occ::handle<Geom2d_Curve> curve =
        BRep_Tool::CurveOnSurface(TopoDS::Edge(it.Current()), face, first, last);
    for (int i = 0; i <= 50; ++i) {
      const gp_Pnt2d uv = curve->Value(first + (last - first) * i / 50);
      gp_Pnt p, q;
      gp_Vec pu, pv, qu, qv;
      whole->D1(uv.X(), uv.Y(), p, pu, pv);
      surface->D1(uv.X(), uv.Y(), q, qu, qv);
      const gp_Vec n = pu.Crossed(pv);
      const gp_Vec m = qu.Crossed(qv);
      const bool turned = fairing.keep_edges && n.Magnitude() > 1.0e-9 && m.Magnitude() > 1.0e-9 &&
                          n.Angle(m) > kBorderAngle;
      if (p.Distance(q) > kBorderGap || turned) {
        throw std::runtime_error(placed_error("fair surface: the face could not keep its edges",
                                              "fair surface: face " + name + " moved " +
                                                  std::to_string(p.Distance(q)) + " mm at an edge",
                                              {face_place(name), point_place(p)}));
      }
    }
  }
  return result;
}

} // namespace mitcad::geometry::detail
