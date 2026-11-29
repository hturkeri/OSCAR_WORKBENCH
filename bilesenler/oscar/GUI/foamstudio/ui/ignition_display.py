"""Geometry preview of the solver ignition kernel, in case coordinates (metres)."""
import numpy as np
import pyvista as pv


def ignition_surface(ig):
    def vector(value):
        a = np.asarray(value, dtype=float)
        if a.shape != (3,) or not np.isfinite(a).all():
            raise ValueError("Ignition coordinates must contain three finite values.")
        return a
    if ig.shape == "box":
        lo, hi = vector(ig.box_min), vector(ig.box_max)
        if np.any(hi <= lo):
            raise ValueError("Box Max must exceed Box Min on every axis.")
        return pv.Box(bounds=tuple(np.column_stack((lo, hi)).ravel()))
    if not np.isfinite(ig.radius) or ig.radius <= 0:
        raise ValueError("Ignition radius must be positive and finite.")
    if ig.shape == "sphere":
        return pv.Sphere(radius=ig.radius, center=vector(ig.centre),
                         theta_resolution=48, phi_resolution=48)
    if ig.shape == "cylinder":
        a, b = vector(ig.point1), vector(ig.point2)
        length = np.linalg.norm(b-a)
        if length <= 0:
            raise ValueError("Cylinder axis points must be different.")
        return pv.Cylinder(center=(a+b)/2, direction=(b-a)/length,
                           radius=ig.radius, height=length, resolution=64, capping=True)
    raise ValueError(f"Unknown ignition shape: {ig.shape}")
