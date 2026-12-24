"""Geometry domain public contract (frozen v1).

Other domains import ONLY from here: Geometry, Box, Cube, Sphere,
Plane, Prism, Cylinder, Mesh, Face, Material, Light,
transform_vertices, rotate_point, face_normal, shade_color.
"""
from .contracts import Face, Light, Material, Mesh
from .lighting import shade_color
from .shapes import Box, Cube, Cylinder, Geometry, Plane, Prism, Sphere
from .transform import face_normal, rotate_point, transform_vertices

__all__ = [
    "Geometry", "Box", "Cube", "Sphere", "Plane", "Prism",
    "Cylinder", "Mesh", "Face", "Material", "Light",
    "transform_vertices", "rotate_point", "face_normal",
    "shade_color",
]
