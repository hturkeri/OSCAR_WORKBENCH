// SPDX-License-Identifier: MIT
#include "bridge/surface_inspection.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <gp_Trsf.hxx>

#include "mitcad/geometry/guard.hpp"
#include "mitcad/geometry/highlight_lines.hpp"
#include "mitcad/geometry/section_curvature.hpp"
#include "mitcad/geometry/surface_deviation.hpp"
#include "mitcad_bridge/kernel/surface_inspection.h"

namespace mitcad::bridge {
namespace {

std::vector<int> faces_named(const geometry::Shape& shape, rust::Slice<const rust::String> names) {
  std::vector<int> out;
  for (const rust::String& name : names) {
    const std::vector<int> found = shape.find_faces(std::string(name));
    if (found.empty()) {
      throw std::invalid_argument("a face asked about is not on the body");
    }
    out.insert(out.end(), found.begin(), found.end());
  }
  return out;
}

gp_Pnt point(const std::array<double, 3>& p) { return gp_Pnt(p[0], p[1], p[2]); }
gp_Dir direction(const std::array<double, 3>& d) { return gp_Dir(d[0], d[1], d[2]); }
std::array<double, 3> xyz(const gp_Pnt& p) { return {p.X(), p.Y(), p.Z()}; }

template <typename Triple> void push(rust::Vec<double>& out, const std::vector<Triple>& points) {
  for (const Triple& p : points) {
    out.push_back(p.X());
    out.push_back(p.Y());
    out.push_back(p.Z());
  }
}

void push(rust::Vec<std::uint32_t>& out, const std::vector<std::array<std::uint32_t, 3>>& triangles) {
  for (const std::array<std::uint32_t, 3>& t : triangles) {
    for (const std::uint32_t corner : t) {
      out.push_back(corner);
    }
  }
}

DeviationExtremeInfo extreme(const geometry::Shape& shape, const std::optional<geometry::DeviationExtreme>& found) {
  DeviationExtremeInfo info{};
  if (!found) {
    return info;
  }
  info.found = true;
  info.value = found->value;
  info.at = xyz(found->at);
  info.nearest = xyz(found->nearest);
  const auto& names = shape.face_names(found->face);
  if (!names.empty()) {
    info.face = rust::String(std::string(names.front()));
  }
  return info;
}

} // namespace

HighlightInfo highlight_lines(const geometry::Shape& shape, rust::Slice<const rust::String> faces,
                              const LightRowInfo& row, double deviation) {
  geometry::LightRow lights;
  lights.center = point(row.center);
  lights.along = direction(row.along);
  lights.across = direction(row.across);
  lights.count = static_cast<int>(row.count);
  lights.spacing = row.spacing;
  geometry::HighlightLines found;
  geometry::run_operation("highlight lines", [&] {
    found = geometry::highlight_lines(shape, faces_named(shape, faces), lights, deviation);
  });
  HighlightInfo out;
  for (const geometry::HighlightCurve& curve : found.curves) {
    HighlightCurveInfo info;
    info.line = static_cast<std::uint32_t>(curve.line);
    info.face = static_cast<std::uint32_t>(curve.face);
    info.closed = curve.closed;
    push(info.points, curve.points);
    push(info.normals, curve.normals);
    out.curves.push_back(std::move(info));
  }
  push(out.vertices, found.vertices);
  push(out.normals, found.normals);
  push(out.triangles, found.triangles);
  for (const std::uint32_t count : found.face_triangles) {
    out.face_triangles.push_back(count);
  }
  return out;
}

rust::Vec<CutCurveInfo> section_curvature(const geometry::Shape& shape, rust::Slice<const rust::String> faces,
                                          rust::Slice<const double> planes, double deviation) {
  std::vector<geometry::CuttingPlane> cuts;
  for (std::size_t i = 0; i + 5 < planes.size(); i += 6) {
    cuts.push_back({gp_Pnt(planes[i], planes[i + 1], planes[i + 2]),
                    gp_Dir(planes[i + 3], planes[i + 4], planes[i + 5])});
  }
  std::vector<geometry::CutCurve> found;
  geometry::run_operation("section curvature", [&] {
    found = geometry::section_curvature(shape, faces_named(shape, faces), cuts, deviation);
  });
  rust::Vec<CutCurveInfo> out;
  for (const geometry::CutCurve& curve : found) {
    CutCurveInfo info{};
    info.plane = static_cast<std::uint32_t>(curve.plane);
    info.closed = curve.closed;
    push(info.points, curve.points);
    push(info.normals, curve.normals);
    for (const double k : curve.curvatures) {
      info.curvatures.push_back(k);
    }
    info.length = curve.length;
    info.measured = curve.measured;
    info.largest = curve.largest;
    info.largest_at = xyz(curve.largest_at);
    push(info.inflections, curve.inflections);
    for (const geometry::CutJoint& joint : curve.joints) {
      CutJointInfo j{};
      j.at = xyz(joint.at);
      j.angle = joint.angle;
      j.curvature = joint.curvature;
      j.share = joint.share;
      j.reached = joint.reached == geometry::ContinuityClass::G2   ? 2
                  : joint.reached == geometry::ContinuityClass::G1 ? 1
                                                                   : 0;
      info.joints.push_back(j);
    }
    out.push_back(std::move(info));
  }
  return out;
}

DeviationInfo surface_deviation(const geometry::Shape& shape, rust::Slice<const rust::String> faces,
                                const geometry::Shape& reference, rust::Slice<const rust::String> reference_faces,
                                const DeviationParams& params) {
  const std::array<double, 12>& r = params.placement;
  gp_Trsf placement;
  placement.SetValues(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], r[11]);
  geometry::SurfaceDeviationOptions options;
  options.spacing = params.spacing;
  options.accuracy = params.accuracy;
  options.max_points = static_cast<int>(params.max_points);
  geometry::SurfaceDeviation found;
  geometry::run_operation("surface deviation", [&] {
    found = geometry::surface_deviation(shape, faces_named(shape, faces), reference,
                                        faces_named(reference, reference_faces), placement, options);
  });
  DeviationInfo out{};
  push(out.points, found.points);
  for (const double value : found.values) {
    out.values.push_back(value);
  }
  for (const std::uint8_t past : found.past) {
    out.past.push_back(past);
  }
  push(out.triangles, found.triangles);
  for (const std::uint32_t count : found.face_triangles) {
    out.face_triangles.push_back(count);
  }
  out.area = found.area;
  out.past_area = found.past_area;
  out.mean = found.mean;
  out.mean_magnitude = found.mean_magnitude;
  out.rms = found.rms;
  out.largest = extreme(shape, found.largest);
  out.smallest = extreme(shape, found.smallest);
  out.spacing = found.spacing;
  out.resolved = found.resolved;
  out.complete = found.complete;
  return out;
}

} // namespace mitcad::bridge
