"""Geometric injection preview; angles match the solver half-angle inputs."""
import numpy as np


def injection_vectors(injection, samples=12):
    position = np.asarray(injection.position, dtype=float)
    axis = np.asarray(injection.direction, dtype=float)
    inner, outer = float(injection.inner_angle), float(injection.outer_angle)
    if position.shape != (3,) or axis.shape != (3,) or not np.isfinite(position).all() or not np.isfinite(axis).all():
        raise ValueError("Injection position and axis must contain three finite values.")
    norm = np.linalg.norm(axis)
    if norm <= 1e-15:
        raise ValueError("The injection axis cannot be zero.")
    if not (0 <= inner <= outer <= 180):
        raise ValueError("Injection half angles must satisfy 0 <= inner <= outer <= 180 degrees.")
    axis = axis / norm
    reference = np.eye(3)[np.argmin(np.abs(axis))]
    u = np.cross(axis, reference)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    rings = {}
    for name, angle in (("outer", outer), ("inner", inner)):
        if angle == 0 or (name == "inner" and inner == outer):
            continue
        theta = np.deg2rad(angle)
        phi = np.linspace(0, 2 * np.pi, samples, endpoint=False)
        rings[name] = np.cos(theta) * axis + np.sin(theta) * (np.cos(phi)[:, None] * u + np.sin(phi)[:, None] * v)
    return position, axis, rings
