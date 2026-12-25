"""Shadow maps (render domain internal).

Real depth-map shadowing: every cast_shadow light renders the
scene geometry depth from the light's point of view once per
frame; shading then tests each pixel against that map (PCF
soft edges), so geometry shadows itself and other geometry --
unlike the ground-hull approximation, which remains the fallback
when no light has cast_shadow on.

Directional lights use an orthographic map fitted to the scene
bounds; SpotLights use a perspective map from the cone apex.
Coordinates are camera space (after orbit rotation), matching
the rasterizer's pixel positions.
"""
import math

import numpy as np


def _basis(forward):
    forward = np.asarray(forward, float)
    forward = forward / max(np.linalg.norm(forward), 1e-9)
    helper = np.array([0.0, 1.0, 0.0])
    if abs(np.dot(forward, helper)) > 0.9:
        helper = np.array([1.0, 0.0, 0.0])
    right = np.cross(helper, forward)
    right /= max(np.linalg.norm(right), 1e-9)
    up = np.cross(forward, right)
    return right, up, forward


class ShadowMap:
    """Depth map for one light plus PCF sampling."""

    def __init__(self, light, triangles, size=512):
        """triangles: list of (3,3) camera-space vertex arrays."""
        self.light = light
        self.size = int(size)
        self.bias = getattr(light, "shadow_bias", 2.0)
        self.softness = int(getattr(light, "shadow_softness", 1))
        self.depth = np.full((self.size, self.size), np.inf)
        self.perspective = hasattr(light, "target")
        if self.perspective:
            self.origin = np.asarray(light.position, float)
            forward = np.asarray(light.target, float) - self.origin
            self.right, self.up, self.forward = _basis(forward)
            self.tan_angle = math.tan(math.radians(light.angle)) or 1e-6
            self.center = None
            self.extent = None
        else:
            direction = np.asarray(light.direction_to_light, float)
            direction /= max(np.linalg.norm(direction), 1e-9)
            self.right, self.up, self.forward = _basis(-direction)
            self.origin = None
            points = np.concatenate(triangles) if triangles \
                else np.zeros((1, 3))
            coords = np.stack([points @ self.right,
                               points @ self.up,
                               points @ self.forward], axis=1)
            self.center = (coords[:, :2].max(axis=0)
                           + coords[:, :2].min(axis=0)) / 2
            span = coords[:, :2].max(axis=0) - coords[:, :2].min(axis=0)
            self.extent = max(float(span.max()) / 2, 1.0) * 1.05
        for tri in triangles:
            self._rasterize(np.asarray(tri, float))

    def _project(self, points):
        """points (N,3) -> (u, v in 0..1, depth)."""
        if self.perspective:
            rel = points - self.origin
            z = rel @ self.forward
            z_safe = np.maximum(z, 1e-6)
            u = 0.5 + (rel @ self.right) / (z_safe * self.tan_angle) / 2
            v = 0.5 - (rel @ self.up) / (z_safe * self.tan_angle) / 2
            return u, v, z
        u = 0.5 + (points @ self.right - self.center[0]) \
            / (2 * self.extent)
        v = 0.5 - (points @ self.up - self.center[1]) \
            / (2 * self.extent)
        return u, v, points @ self.forward

    def _rasterize(self, tri):
        u, v, depth = self._project(tri)
        if self.perspective and (depth <= 0).any():
            return
        x = u * (self.size - 1)
        y = v * (self.size - 1)
        area = (x[1] - x[0]) * (y[2] - y[0]) \
            - (x[2] - x[0]) * (y[1] - y[0])
        if abs(area) < 1e-9:
            return
        min_x = max(0, int(math.floor(x.min())))
        max_x = min(self.size - 1, int(math.ceil(x.max())))
        min_y = max(0, int(math.floor(y.min())))
        max_y = min(self.size - 1, int(math.ceil(y.max())))
        if min_x > max_x or min_y > max_y:
            return
        grid_x = np.arange(min_x, max_x + 1)[None, :] + 0.5
        grid_y = np.arange(min_y, max_y + 1)[:, None] + 0.5
        w0 = ((x[1] - grid_x) * (y[2] - grid_y)
              - (x[2] - grid_x) * (y[1] - grid_y)) / area
        w1 = ((x[2] - grid_x) * (y[0] - grid_y)
              - (x[0] - grid_x) * (y[2] - grid_y)) / area
        w2 = 1.0 - w0 - w1
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        if not inside.any():
            return
        tri_depth = w0 * depth[0] + w1 * depth[1] + w2 * depth[2]
        region = self.depth[min_y:max_y + 1, min_x:max_x + 1]
        closer = inside & (tri_depth < region)
        region[closer] = tri_depth[closer]

    def sample(self, points):
        """Visibility 0..1 for camera-space points (N,3)."""
        points = np.asarray(points, float)
        u, v, depth = self._project(points)
        bias = self.bias * (depth / 600.0 if self.perspective else 1.0)
        total = np.zeros(len(points))
        taps = 0
        radius = max(0, self.softness)
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                x = np.clip((u * (self.size - 1) + dx).astype(int),
                            0, self.size - 1)
                y = np.clip((v * (self.size - 1) + dy).astype(int),
                            0, self.size - 1)
                outside = (u < 0) | (u > 1) | (v < 0) | (v > 1)
                lit = outside | (depth - bias <= self.depth[y, x])
                total += lit.astype(float)
                taps += 1
        return total / taps
