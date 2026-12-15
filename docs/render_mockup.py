"""Embed views sampled from the synthetic fixture in the desktop SVG."""

import base64
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from roi_matcher.synthetic import DEMO_BOX_MM, DEMO_CENTER_XY_MM, GRIDS, LANDMARK_Z_MM, Grid, thigh


def view_image(data, limits, x_edges, y_edges, box):
    """Return an SVG raster and a function mapping fixture mm to screen pixels."""
    x, y, width, height = box
    left, right = x_edges
    bottom, top = y_edges
    scale = min(width / (right - left), height / (top - bottom))
    w, h = (right - left) * scale, (top - bottom) * scale
    x, y = x + (width - w) / 2, y + (height - h) / 2
    low, high = limits
    gray = np.uint8(255 * np.clip((data - low) / (high - low), 0, 1))
    with BytesIO() as buffer:
        Image.fromarray(gray.T[::-1].copy()).save(buffer, format="PNG")
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")

    def point(px, py):
        return x + scale * (px - left), y + scale * (top - py)

    raster = (
        f'<image x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" '
        f'preserveAspectRatio="none" xlink:href="data:image/png;base64,{encoded}"/>'
    )
    return raster, point, scale


def edges(grid, axis):
    coordinates = grid.coordinates(axis)
    half = grid.spacing[axis] / 2
    return coordinates[0] - half, coordinates[-1] + half


def column(grid: Grid, x: int) -> str:
    slices = grid.shape[2]
    k = int(np.abs(grid.coordinates(2) - LANDMARK_Z_MM).argmin())
    cx, cy = DEMO_CENTER_XY_MM
    width, height, depth = DEMO_BOX_MM
    cut = int(np.abs(grid.coordinates(1) - cy).argmin())
    values = thigh(grid)
    limits = (0, 205) if grid.name == "synthetic_mri" else (-175, 370)
    axial, axial_point, scale = view_image(values[:, :, k], limits, edges(grid, 0), edges(grid, 1), (x + 10, 208, 578, 209))
    coronal, coronal_point, secondary_scale = view_image(values[:, cut, :], limits, edges(grid, 0), edges(grid, 2), (x + 10, 520, 578, 200))
    ax, ay = axial_point(cx, cy)
    dx, dy = width * scale / 2, height * scale / 2
    rx, ry = coronal_point(cx, grid.coordinates(2)[k])
    rx_half = width * secondary_scale / 2
    rz_half = depth * secondary_scale / 2
    spacing = " × ".join(f"{value:g}" for value in grid.spacing)
    thumb = x + 163 + 277 * k / (slices - 1)

    return f'''
    <g>
      <rect x="{x}" y="149" width="598" height="320" rx="10" class="panel"/>
      <text x="{x+16}" y="175" class="heading">{grid.name}.nii.gz</text>
      <text x="{x+16}" y="197" class="small">Axial · {spacing} mm voxels</text>
      <rect x="{x+462}" y="163" width="120" height="31" rx="6" class="field"/>
      <text x="{x+522}" y="184" text-anchor="middle">Load NIfTI</text>
      <rect x="{x+10}" y="208" width="578" height="209" rx="5" class="viewport"/>
      {axial}
      <text x="{x+25}" y="232" class="small">A</text>
      <path d="M {x+43} 234 v -12 m -4 4 l 4 -4 4 4" fill="none" stroke="#aebdcb"/>
      <rect x="{ax-dx:.3f}" y="{ay-dy:.3f}" width="{dx*2:.3f}" height="{dy*2:.3f}" fill="#83e4d4" fill-opacity=".28" stroke="#83e4d4" stroke-width="2"/>
      <path d="M {ax-5:.3f} {ay:.3f} h 10 M {ax:.3f} {ay-5:.3f} v 10" stroke="#e0fff7" stroke-width="1.5"/>
      <text x="{x+16}" y="449" class="sub">Slice {k+1} / {slices}</text>
      <line x1="{x+163}" y1="443" x2="{x+440}" y2="443" stroke="#607086" stroke-width="4" stroke-linecap="round"/>
      <line x1="{x+163}" y1="443" x2="{thumb:.3f}" y2="443" stroke="#83e4d4" stroke-width="4" stroke-linecap="round"/>
      <circle cx="{thumb:.3f}" cy="443" r="7" fill="#83e4d4"/>
      <text x="{x+582}" y="449" text-anchor="end" class="small">Reset view</text>

      <rect x="{x}" y="481" width="598" height="252" rx="10" class="panel"/>
      <text x="{x+16}" y="508" class="heading">Coronal</text>
      <rect x="{x+10}" y="520" width="578" height="200" rx="5" class="viewport"/>
      {coronal}
      <text x="{x+25}" y="545" class="small">S</text>
      <path d="M {x+43} 547 v -12 m -4 4 l 4 -4 4 4" fill="none" stroke="#aebdcb"/>
      <rect x="{rx-rx_half:.3f}" y="{ry-rz_half:.3f}" width="{rx_half*2:.3f}" height="{rz_half*2:.3f}" fill="#83e4d4" fill-opacity=".28" stroke="#83e4d4" stroke-width="2"/>
      <line x1="{x+138}" y1="{ry:.3f}" x2="{x+460}" y2="{ry:.3f}" stroke="#edf3f8" stroke-opacity=".85" stroke-dasharray="5 5" stroke-width="1.5"/>
      <text x="{x+470}" y="{ry+5:.3f}" class="small">Axial level</text>
    </g>'''


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    template = (folder / "ui-template.svg.in").read_text(encoding="utf-8")
    views = "\n".join(column(grid, x) for grid, x in zip(GRIDS, (32, 650), strict=True))
    for dimension, length in zip(("WIDTH", "HEIGHT", "DEPTH"), DEMO_BOX_MM, strict=True):
        template = template.replace(f"__{dimension}__", f"{length:g}")
    (folder / "ui-mockup.svg").write_text(template.replace("__VIEWS__", views), encoding="utf-8")
