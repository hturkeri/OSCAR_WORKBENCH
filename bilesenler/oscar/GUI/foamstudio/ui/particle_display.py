"""Particle display data; sample parcels without merging coincident positions."""
import numpy as np
import pyvista as pv

PARTICLE_FIELDS = {"Temperature [K]": "T", "Diameter [m]": "d",
                   "Speed [m/s]": "U", "Droplets per parcel": "nParticle",
                   "Age [s]": "age"}

def particle_points(cloud, color, stride=1):
    indices = np.arange(0, cloud.n_points, max(1, int(stride)))
    indices = indices[np.isfinite(cloud.points[indices]).all(axis=1)]
    points = pv.PolyData(cloud.points[indices])
    field = PARTICLE_FIELDS.get(color)
    if field and field in cloud.point_data:
        values = np.asarray(cloud.point_data[field])[indices]
        if values.ndim == 2:
            values = np.linalg.norm(values, axis=1)
        points["_particle_color"] = values
        return points, color
    return points, None
