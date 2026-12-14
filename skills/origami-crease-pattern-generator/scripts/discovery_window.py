"""A view fixed to the paper can expose a false 'opening' between two free tips."""

import math

import numpy as np
from shapely import LineString, Polygon, union_all

from discovery_sheet import position


def window(state, support, points, azimuth, elevation):
    """Projected negative space along a segment. A covered segment is not an opening."""
    material = np.array(support["base"], float)
    xyz = np.array([position(state, p) for p in support["base"]])
    frame = np.linalg.lstsq(material - material[0], xyz - xyz[0], rcond=None)[0]
    if (
        not np.allclose(frame @ frame.T, np.eye(2), atol=1e-6, rtol=0)
        or np.max(abs((material - material[0]) @ frame - (xyz - xyz[0]))) > support["unit"] * 1e-6
    ):
        return None
    x, y = frame
    z = np.cross(x, y)
    a, t = math.radians(azimuth), math.radians(elevation)
    # Point the unpainted normal down to display negative heights as crests.
    side = math.cos(a) * x + math.sin(a) * y
    normal = math.cos(t) * side + math.sin(t) * z
    up = math.sin(t) * side - math.cos(t) * z
    axes = np.array([np.cross(up, normal), up, normal])
    unit = support["unit"] / math.sqrt(2)

    def project(face):
        return (np.asarray(face) - xyz[0]) @ axes[:2].T / unit

    projected = project(points)
    line = LineString(projected)
    polygons = [Polygon(project(face)) for face in state["pose"]]
    cover = union_all([p for p in polygons if p.area > 1e-10], grid_size=1e-9)
    span = 0.0 if line.length < 1e-8 else line.difference(cover, grid_size=1e-9).length
    return dict(
        axes=axes.tolist(),
        adjusted=False,
        azimuth=azimuth,
        elevation=elevation,
        open_span=span * unit,
        projected_span=line.length * unit,
        fraction=min(1.0, span),
        open_camera_only=True,
    )
