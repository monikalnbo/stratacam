from .core import *
from .regions import *

def _fade(layer, a):
    if a >= 0.999:
        return layer
    alpha = layer.getchannel('A').point(lambda v: int(v * a))
    layer.putalpha(alpha)
    return layer

def side_amount(t):
    """Camera orbit to side oblique: in 5.3-6.7s, hold, back front by 8.8s
    so the Hitchcock segment reads front-on with subject bbox pinned."""
    return easeio((t - 5.3) / 1.4) * (1 - easeio((t - 7.9) / 0.9))

_PANEL_FILL = {100: 165, 80: 140, 60: 35, 40: 0, 10: 22}

def draw_slab(img, region, content, t, alpha):
    """Composite one region as a THICK slab: drop shadow, extruded right
    and bottom side faces with layered stripes, edge highlight, front face.
    Side view separates slabs laterally by depth and foreshortens width."""
    side = side_amount(t)
    x, y, w, h = region.bounds
    sep = (60 - region.z) * 2.6 * side          # far left, near right
    nw, nh = int(w * (1 - 0.22 * side)), int(h * (1 - 0.06 * side))
    nx = int(x + w / 2 + sep - nw / 2)
    ny = int(y + h / 2 + (region.z - 50) * 0.35 * side - nh / 2)
    # front face: tinted panel + region content, rounded corners
    tint = tuple(int(c * 0.16) for c in region.color)
    panel = Image.new('RGBA', (nw, nh), tint + (_PANEL_FILL.get(int(region.z), 80),))
    panel.alpha_composite(content.crop((x, y, x + w, y + h)).resize((nw, nh), Image.BILINEAR))
    mask = Image.new('L', (nw, nh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, nw, nh], radius=24, fill=255)
    panel.putalpha(np.minimum(np.array(panel.getchannel('A')), np.array(mask)).astype('uint8')
                   if False else Image.fromarray(
                       np.minimum(np.array(panel.getchannel('A')),
                                  np.array(mask)).astype('uint8')))
    # thickness: base slab + much thicker read from the side
    th = int(10 + 46 * side + (100 - region.z) * 0.12)
    tx, ty = th, int(th * 0.58)
    # drop shadow, offset grows with nearness (投影落差)
    sh = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    so = int(26 + (100 - region.z) * 0.35 + 30 * side)
    ImageDraw.Draw(sh).rounded_rectangle(
        [nx + so, ny + so + 18, nx + nw + so, ny + nh + so + 18],
        radius=28, fill=(0, 0, 0, int(125 * alpha)))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(22)))
    # extruded side faces (right + bottom), darker tint of region color
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    rc = tuple(int(c * 0.42) for c in region.color) + (int(225 * alpha),)
    bc = tuple(int(c * 0.26) for c in region.color) + (int(225 * alpha),)
    d.polygon([(nx + nw - 6, ny + 14), (nx + nw + tx, ny + 14 + ty),
               (nx + nw + tx, ny + nh + ty), (nx + nw - 6, ny + nh)], fill=rc)
    d.polygon([(nx + 14, ny + nh - 6), (nx + nw, ny + nh - 6),
               (nx + nw + tx, ny + nh + ty), (nx + 14 + tx, ny + nh + ty)], fill=bc)
    for i in range(1, 5):  # layered stripes across the extrusion = thickness
        f = i / 5
        d.line([(nx + nw - 6 + tx * f, ny + 14 + ty * f),
                (nx + nw - 6 + tx * f, ny + nh + ty * f)],
               fill=(255, 255, 255, int(70 * alpha)), width=2)
        d.line([(nx + 14 + tx * f, ny + nh - 6 + ty * f),
                (nx + nw + tx * f, ny + nh - 6 + ty * f)],
               fill=(255, 255, 255, int(50 * alpha)), width=2)
    img.alpha_composite(ov)
    img.alpha_composite(_fade(panel, alpha), (nx, ny))
    # edge highlight: front rim + outer extruded rim
    d = ImageDraw.Draw(img)
    hi = region.color + (int(235 * alpha),)
    d.rounded_rectangle([nx, ny, nx + nw, ny + nh], radius=24, outline=hi, width=4)
    d.line([(nx + nw, ny + 14), (nx + nw + tx, ny + 14 + ty)], fill=(255, 255, 255, int(230 * alpha)), width=4)
    d.line([(nx + nw + tx, ny + 14 + ty), (nx + nw + tx, ny + nh + ty)], fill=hi, width=4)
    d.line([(nx + 14, ny + nh), (nx + 14 + tx, ny + nh + ty)], fill=(255, 255, 255, int(200 * alpha)), width=3)
    d.line([(nx + 14 + tx, ny + nh + ty), (nx + nw + tx, ny + nh + ty)], fill=hi, width=3)
    if side > 0.35 and region.z not in (60, 80):  # depth tag while separated, reads the layer order
        label = f'{region.name}  z={int(region.z)}'
        tw = d.textbbox((0, 0), label, font=font(34))[2]
        lx, ly = nx + 18, (ny + nh - 74 if region.z in (60, 80) else ny + 16)
        d.rounded_rectangle([lx - 12, ly, lx + tw + 12, ly + 58], radius=12,
                            fill=(0, 0, 0, int(175 * alpha * side)))
        d.text((lx, ly + 10), label, font=font(34),
               fill=region.color + (int(255 * alpha * side),))

