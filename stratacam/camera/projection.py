"""Perspective projection: layer xyz -> screen rectangle.

Coordinate system (scene/world space):
- x, y: layer top-left corner, in pixels on the z=0 reference plane.
- width, height: layer size on that plane.
- z: depth. Larger = farther. z=0 is the reference plane.
- focal_length: perspective focal length in pixels. A layer at depth
  z is scaled by focal_length / (focal_length + z) around the frame
  center, so farther layers look smaller and move toward center.
  Larger focal_length = flatter image.
"""
from ..shared import clamp, lerp
from .contracts import ProjectedRect


def perspective_scale(z, focal_length):
    """Screen scale of a layer at depth z. z=0 -> 1.0."""
    if focal_length <= 0:
        raise ValueError(f"focal_length must be > 0, got {focal_length}")
    return focal_length / (focal_length + z)


def world_bounds_for_screen(screen_bounds, z, focal_length,
                            frame_width, frame_height):
    """World (x, y, width, height) that projects onto screen_bounds.

    Use this when you know where a layer should appear on screen at
    depth z and want the xyz/width/height to pass to Layer.
    """
    x, y, width, height = screen_bounds
    scale = perspective_scale(z, focal_length)
    center_x = frame_width / 2 + (x + width / 2 - frame_width / 2) / scale
    center_y = frame_height / 2 + (y + height / 2 - frame_height / 2) / scale
    world_width, world_height = width / scale, height / scale
    return (center_x - world_width / 2, center_y - world_height / 2,
            world_width, world_height)


def hitchcock_depth_scale(z, state):
    """Hitchcock scale at depth z: 1.0 at subject, stretched behind.

    With scale_by_z, listed depths get their exact from->to scale
    (from applies even at hitchcock=0, before the move); depths
    between listed values interpolate linearly in z.
    """
    if state.hitchcock_scale_by_z:
        entries = state.hitchcock_scale_by_z
        if z <= entries[0][0]:
            _, from_scale, to_scale = entries[0]
        elif z >= entries[-1][0]:
            _, from_scale, to_scale = entries[-1]
        else:
            for (z0, from0, to0), (z1, from1, to1) in zip(
                    entries, entries[1:]):
                if z0 <= z <= z1:
                    fraction = (z - z0) / (z1 - z0) if z1 > z0 else 0.0
                    from_scale = lerp(from0, from1, fraction)
                    to_scale = lerp(to0, to1, fraction)
                    break
        return lerp(from_scale, to_scale, state.hitchcock)
    if state.hitchcock <= 0:
        return 1.0
    distance = clamp(abs(z - state.hitchcock_subject_z) / 60.0)
    distance = distance ** state.hitchcock_depth_curve
    if z > state.hitchcock_subject_z:
        target = lerp(1.0, state.hitchcock_background_scale, distance)
    elif z < state.hitchcock_subject_z:
        target = lerp(1.0, state.hitchcock_foreground_scale, distance)
    else:
        target = 1.0
    return lerp(1.0, target, state.hitchcock)


def blur_for_depth(z, state):
    """Depth-of-field blur radius (pixels) for a layer at depth z."""
    if state.focus_z is None or state.max_blur_px <= 0:
        return 0.0
    return state.max_blur_px * clamp(abs(z - state.focus_z) / 60.0)


def parallax_factor(z, pan_factor=None):
    """Pan shift multiplier for a depth. pan_factor overrides default."""
    if pan_factor is not None:
        return pan_factor
    return clamp(1.2 - z / 100.0, 0.2, 1.2)


def project_layer(x, y, z, width, height, frame_width, frame_height,
                  focal_length, state, screen_space=False,
                  apply_hitchcock_to_rect=True, apply_pan_to_rect=True,
                  pan_factor=None):
    """Project one layer to its screen rectangle under a CameraState.

    screen_space layers (titles/subtitles) ignore perspective, orbit
    and hitchcock: they stay glued to the screen.
    apply_hitchcock_to_rect / apply_pan_to_rect: False for
    camera_mode="content" layers, whose slab stays fixed while the
    picture inside it moves/scales (depth_scale still reports how
    much the content should scale).
    pan_factor: this layer's pan multiplier (near layers usually
    larger). None uses the default depth-based parallax factor.
    """
    depth_scale = hitchcock_depth_scale(z, state)
    if screen_space:
        return ProjectedRect(x=x, y=y, width=width, height=height,
                             depth_scale=1.0, perspective_scale=1.0,
                             blur_px=0.0)
    focal = state.focal_length or focal_length
    p_scale = perspective_scale(z, focal)
    # Physical dolly-zoom component: if focal length changed during a
    # hitchcock move, compensate so the subject keeps its size.
    if state.hitchcock > 0 and state.focal_length:
        subject_now = perspective_scale(state.hitchcock_subject_z, focal)
        subject_ref = perspective_scale(state.hitchcock_subject_z,
                                        focal_length)
        p_scale *= subject_ref / subject_now
        # Recompute relative to the reference focal length so that at
        # hitchcock=0 nothing jumps: blend by hitchcock amount.
        base = perspective_scale(z, focal_length)
        p_scale = lerp(base, p_scale, state.hitchcock)

    rect_scale = state.scale * p_scale
    if apply_hitchcock_to_rect:
        rect_scale *= depth_scale
    width_scale = rect_scale
    height_scale = rect_scale
    orbit_offset_x = 0.0
    orbit_offset_y = 0.0
    if state.orbit > 0:
        # Side-oblique: separate sideways by depth from the pivot,
        # foreshorten width/height, slight vertical shear.
        orbit_offset_x = ((state.orbit_pivot_z - z)
                          * state.orbit_separation_px_per_z * state.orbit)
        orbit_offset_y = (z - 50.0) * state.orbit_vertical_px_per_z \
            * state.orbit
        width_scale *= 1.0 - state.orbit_compress * state.orbit
        height_scale *= 1.0 - state.orbit_height_compress * state.orbit

    parallax = parallax_factor(z, pan_factor)
    pan_x = state.pan_x * parallax if apply_pan_to_rect else 0.0
    pan_y = state.pan_y * parallax if apply_pan_to_rect else 0.0
    center_x = frame_width / 2 + (x + width / 2 - frame_width / 2) * p_scale \
        * state.scale + orbit_offset_x + pan_x
    center_y = frame_height / 2 \
        + (y + height / 2 - frame_height / 2) * p_scale * state.scale \
        + orbit_offset_y + pan_y
    # Hitchcock rect scaling grows around the layer center, except the
    # subject whose depth_scale is 1.0 and therefore never moves.
    screen_width = width * width_scale
    screen_height = height * height_scale
    return ProjectedRect(
        x=center_x - screen_width / 2, y=center_y - screen_height / 2,
        width=screen_width, height=screen_height,
        depth_scale=depth_scale, perspective_scale=p_scale,
        blur_px=blur_for_depth(z, state))


def orbit_rotate_point(point, pivot, yaw_degrees, pitch_degrees):
    """Rotate a world point around a pivot for a camera orbit.

    point / pivot: (x, y, z) scene pixels (y down, z farther).
    yaw_degrees: positive yaw reveals the LEFT side of objects and
        moves near points right, matching slab orbit separation.
    pitch_degrees: positive pitch reveals TOP faces.
    Yaw is applied first, then pitch, both around pivot.
    Returns the point in camera space (same axis convention).
    """
    import math
    x = point[0] - pivot[0]
    y = point[1] - pivot[1]
    z = point[2] - pivot[2]
    if yaw_degrees:
        angle = math.radians(yaw_degrees)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        x, z = x * cos_a - z * sin_a, x * sin_a + z * cos_a
    if pitch_degrees:
        angle = math.radians(pitch_degrees)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        y, z = y * cos_a - z * sin_a, y * sin_a + z * cos_a
    return (x + pivot[0], y + pivot[1], z + pivot[2])


def project_point(point, frame_width, frame_height, focal_length,
                  state, hitchcock_scale=1.0, pan_shift=(0.0, 0.0)):
    """Project one camera-space point to screen (x, y) pixels.

    True perspective divide: screen offset from frame centre is
    scaled by focal / (focal + z), so nearer vertices of the same
    solid project larger than farther ones. hitchcock_scale is a
    uniform extra scale (dolly-zoom depth scale for the object).
    pan_shift is added in screen pixels. Returns None when the
    point is at/behind the camera plane (focal + z <= 1).
    """
    focal = state.focal_length or focal_length
    if focal + point[2] <= 1.0:
        return None
    p_scale = perspective_scale(point[2], focal)
    if state.hitchcock > 0 and state.focal_length:
        subject_now = perspective_scale(state.hitchcock_subject_z,
                                        focal)
        subject_ref = perspective_scale(state.hitchcock_subject_z,
                                        focal_length)
        compensated = p_scale * subject_ref / subject_now
        base = perspective_scale(point[2], focal_length)
        p_scale = lerp(base, compensated, state.hitchcock)
    scale = p_scale * state.scale * hitchcock_scale
    return (frame_width / 2
            + (point[0] - frame_width / 2) * scale + pan_shift[0],
            frame_height / 2
            + (point[1] - frame_height / 2) * scale + pan_shift[1])
