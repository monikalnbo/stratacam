"""Geometry domain public contract (v2, 0.6.0).

Other domains import ONLY from here: Geometry, Box, Cube, Sphere,
Plane, Prism, Cylinder, MeshGeometry, InstancedGeometry, Mesh,
Face, Material, Light, PointLight, Keyframe, AnimationClip,
InstanceTransform, load_obj, load_gltf, load_glb,
transform_vertices, transform_normals, vertex_normals,
rotate_point, face_normal, shade_color, shade_pixels.
"""
from .animation import AnimationClip, Keyframe
from .contracts import (AmbientLight, Face, InstanceTransform,
                        Light, Material, Mesh, PointLight,
                        SpotLight)
from .fbx import load_fbx
from .importers import load_glb, load_gltf, load_obj
from .lighting import shade_color, shade_pixels
from .shapes import (Box, Cube, Cylinder, Geometry,
                     InstancedGeometry, MeshGeometry, Plane, Prism,
                     Sphere)
from .transform import (face_normal, rotate_point,
                        transform_normals, transform_vertices,
                        vertex_normals)

__all__ = [
    "Geometry", "Box", "Cube", "Sphere", "Plane", "Prism",
    "Cylinder", "MeshGeometry", "InstancedGeometry", "Mesh",
    "Face", "Material", "Light", "PointLight", "SpotLight",
    "AmbientLight", "Keyframe",
    "AnimationClip", "InstanceTransform", "load_obj", "load_gltf",
    "load_fbx",
    "load_glb", "transform_vertices", "transform_normals",
    "vertex_normals", "rotate_point", "face_normal", "shade_color",
    "shade_pixels",
]
