"""Generate two deterministic, anatomy-inspired thigh volumes for smoke checks."""

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np


LANDMARK_Z_MM = 164.0
DEMO_CENTER_XY_MM = (21.0, -7.0)
DEMO_BOX_MM = (28.0, 20.0, 36.0)


@dataclass(frozen=True)
class Grid:
    name: str
    shape: tuple[int, int, int]
    spacing: tuple[float, float, float]
    origin: tuple[float, float, float]
    seed: int

    def coordinates(self, axis: int) -> np.ndarray:
        return self.origin[axis] + self.spacing[axis] * np.arange(self.shape[axis])


GRIDS = (
    Grid("synthetic_mri", (132, 114, 76), (1.4, 1.4, 4.0), (-91, -78, 4), 20),
    Grid("synthetic_ct", (218, 190, 112), (0.8, 0.8, 3.0), (-83, -73, -10), 21),
)


def thigh(grid: Grid) -> np.ndarray:
    """Sample a shared phantom on one grid, with modality-specific contrast."""
    x, y, z = np.ix_(*(grid.coordinates(axis) for axis in range(3)))
    t = (z - LANDMARK_Z_MM) / 150
    center_x, center_y = 7 * t, -4 * t
    taper = 1 - 0.12 * t**2 + 0.06 * t
    skin = ((x - center_x) / (65 * taper)) ** 2 + ((y - center_y) / (56 * taper)) ** 2
    fascia = ((x - center_x) / (56 * taper)) ** 2 + ((y - center_y) / (48 * taper)) ** 2

    mri = grid.name == "synthetic_mri"
    background, fat = (5, 185) if mri else (-980, -102)
    muscle = (95, 123, 107, 116, 89, 101) if mri else (47, 56, 52, 60, 42, 49)
    values = np.full(grid.shape, background, dtype=np.float32)
    values[skin <= 1] = fat
    values[fascia <= 1] = muscle[4]

    # Four anterior compartments and two posterior compartments. Their boundaries
    # are deliberately visible as narrow partitions in the demonstration slices.
    compartments = (
        (-4, 31, 16, 14, -0.22), (27, 21, 22, 17, -0.68),
        (13, 1, 23, 14, 0.17), (-33, 15, 17, 22, 0.38),
        (-20, -28, 25, 16, 0.26), (23, -27, 25, 17, -0.32),
    )
    for level, (mx, my, rx, ry, angle) in zip(muscle, compartments, strict=True):
        dx, dy = x - center_x - mx * taper, y - center_y - my * taper
        u = np.cos(angle) * dx + np.sin(angle) * dy
        v = -np.sin(angle) * dx + np.cos(angle) * dy
        region = (u / (rx * taper)) ** 2 + (v / (ry * taper)) ** 2
        values[(region < 1.12) & (fascia < 1)] = level + 0.24 * (fat - level)
        values[(region < 1) & (fascia < 1)] = level

    # A small cortical ridge identifies the same level on both grids.
    ridge = np.exp(-0.5 * ((z - LANDMARK_Z_MM) / 6) ** 2)
    shaft_x = -12 + 5 * t
    shaft_y = -7 + 2 * t**2
    bone = ((x - shaft_x) / (11 + 2.7 * ridge + 2 * t**2)) ** 2 + ((y - shaft_y) / 10) ** 2
    values[bone < 1] = 17 if mri else 520
    values[bone < 0.54] = 153 if mri else 132
    texture = 3 * np.sin(0.28 * x + 0.17 * y + 0.1 * z)
    noise = np.random.default_rng(grid.seed).normal(0, 2.8 if mri else 5, grid.shape)
    values += (texture + noise) * (skin <= 1)
    return values


def write_pair(destination: Path) -> tuple[Path, Path]:
    import nibabel as nib

    paths = tuple(destination / modality / f"{grid.name}.nii.gz"
                  for grid, modality in zip(GRIDS, ("mri", "ct"), strict=True))
    if any(path.exists() for path in paths):
        raise FileExistsError("Choose a directory without an existing synthetic fixture pair.")
    for grid, path in zip(GRIDS, paths, strict=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        # Scanner origins differ. Array geometry and match annotations are separate.
        offset = (0, 0, 0) if grid.name == "synthetic_mri" else (17, -8, 26)
        affine = np.diag((*grid.spacing, 1.0))
        affine[:3, 3] = np.array(grid.origin) + offset
        image = nib.Nifti1Image(thigh(grid), affine)
        image.set_qform(affine, code=1)
        image.set_sform(affine, code=1)
        image.header.set_xyzt_units("mm")
        nib.save(image, path)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory for the two synthetic NIfTIs")
    args = parser.parse_args()
    try:
        for path in write_pair(args.directory):
            print(path)
    except OSError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
