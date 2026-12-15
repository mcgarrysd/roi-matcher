"""Load oriented NIfTI views and build binary masks in their native grids."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import nibabel as nib
from nibabel.orientations import apply_orientation, io_orientation, ornt_transform
import numpy as np


Vector3 = tuple[float, float, float]
NiftiImage = nib.Nifti1Image | nib.Nifti2Image
_RAS = np.array(((0, 1), (1, 1), (2, 1)))
_MM_PER_UNIT = {"meter": 1000.0, "mm": 1.0, "micron": 0.001}
_EDGE_TOLERANCE_VOX = 1e-6


@dataclass(frozen=True)
class LoadedImage:
    """Source and display arrays with reversible index transforms.

    Display indices increase towards right, anterior, and superior. Index zero
    is a voxel centre. A near-cardinal oblique volume keeps its original tilt.
    """

    source_path: Path
    native_image: NiftiImage
    display_data: np.ndarray
    spacing_mm: Vector3
    native_to_display: np.ndarray
    display_to_native: np.ndarray


@dataclass(frozen=True)
class RoiSelection:
    """One box anchored in display index space, or one axial display slice."""

    mode: Literal["box", "full_slice"]
    center_voxel: Vector3 | None = None
    size_mm: Vector3 | None = None
    axial_index: int | None = None

    @classmethod
    def box(cls, center_voxel: Vector3, size_mm: Vector3) -> "RoiSelection":
        """Place a width × height × depth box on display axes 0, 1, and 2."""
        return cls("box", center_voxel=center_voxel, size_mm=size_mm)

    @classmethod
    def full_slice(cls, axial_index: int) -> "RoiSelection":
        """Select the complete plane at a zero-based display axial index."""
        return cls("full_slice", axial_index=axial_index)


def load_image(path: str | Path) -> LoadedImage:
    """Read a scalar 3D NIfTI. Raise ValueError for unsupported geometry."""
    source_path = Path(path).absolute()
    if not source_path.name.lower().endswith((".nii", ".nii.gz")):
        raise ValueError("Choose a .nii or .nii.gz volume.")
    native = nib.load(source_path)
    if not isinstance(native, (nib.Nifti1Image, nib.Nifti2Image)):
        raise ValueError("Choose a single-file NIfTI volume.")
    if len(native.shape) != 3 or any(length <= 0 for length in native.shape):
        raise ValueError("Choose a nonempty three-dimensional NIfTI volume.")
    if native.get_data_dtype().kind not in "iuf":
        raise ValueError("Choose a volume with real scalar voxel values.")

    affine = native.affine
    if not np.all(np.isfinite(affine)):
        raise ValueError("The image affine contains non-finite values.")
    axes = affine[:3, :3]
    spacing = np.linalg.norm(axes, axis=0)
    if np.any(~np.isfinite(spacing)) or np.any(spacing <= 0):
        raise ValueError("The image affine has invalid voxel spacing.")
    directions = axes / spacing
    if not np.allclose(directions.T @ directions, np.eye(3), rtol=0, atol=1e-5):
        raise ValueError("The image affine has sheared or non-independent axes.")
    if np.any(np.max(np.abs(directions), axis=0) < np.cos(np.deg2rad(5))):
        raise ValueError("An image axis is more than 5° from a cardinal direction.")

    spatial_unit, _ = native.header.get_xyzt_units()
    if spatial_unit not in _MM_PER_UNIT:
        raise ValueError("The NIfTI must declare spatial units for selection in millimetres.")
    native_orientation = io_orientation(affine)
    to_display = ornt_transform(native_orientation, _RAS)
    to_native = ornt_transform(_RAS, native_orientation)
    data = apply_orientation(native.get_fdata(dtype=np.float32, caching="unchanged"), to_display)
    spacing_display = spacing[np.argsort(to_display[:, 0])] * _MM_PER_UNIT[spatial_unit]
    return LoadedImage(source_path, native, data, tuple(spacing_display), to_display, to_native)


def display_roi_slices(image: LoadedImage, selection: RoiSelection) -> tuple[slice, slice, slice]:
    """Return the occupied ranges on display axes in x, y, z order.

    Both preview and export can use these slices to show exactly the same voxels.
    """
    if selection.mode == "full_slice":
        index = selection.axial_index
        if (
            isinstance(index, (bool, np.bool_))
            or not isinstance(index, (int, np.integer))
            or not 0 <= index < image.display_data.shape[2]
        ):
            raise ValueError("Choose a valid zero-based axial slice index.")
        width, height, _ = image.display_data.shape
        return slice(0, width), slice(0, height), slice(index, index + 1)

    if selection.mode != "box":
        raise ValueError("Choose the 3D box or full-slice mode.")
    center = np.asarray(selection.center_voxel, dtype=float)
    size_mm = np.asarray(selection.size_mm, dtype=float)
    if center.shape != (3,) or not np.all(np.isfinite(center)):
        raise ValueError("Place the box centre in the image.")
    if size_mm.shape != (3,) or not np.all(np.isfinite(size_mm)) or np.any(size_mm <= 0):
        raise ValueError("Enter positive finite box dimensions in millimetres.")

    half_width = (size_mm / 2) / image.spacing_mm
    lower, upper = center - half_width, center + half_width
    # The field of view extends a half voxel beyond the outermost centres.
    tol = _EDGE_TOLERANCE_VOX
    if np.any(lower < -0.5 - tol) or np.any(upper > np.asarray(image.display_data.shape) - 0.5 + tol):
        raise ValueError("The box extends outside the image field of view.")
    first = np.ceil(lower - tol).astype(int)
    stop = np.floor(upper + tol).astype(int) + 1
    if np.any(first >= stop):
        raise ValueError("The box contains no voxel centres.")
    return slice(first[0], stop[0]), slice(first[1], stop[1]), slice(first[2], stop[2])


def create_native_mask(image: LoadedImage, selection: RoiSelection) -> NiftiImage:
    """Build an unsaved binary mask with the source NIfTI's native geometry."""
    region = display_roi_slices(image, selection)
    display = np.zeros(image.display_data.shape, dtype=np.uint8)
    display[region] = 1
    native_data = apply_orientation(display, image.display_to_native)

    source = image.native_image
    header = type(source.header)()
    header.set_data_shape(source.shape)
    header.set_data_dtype(np.uint8)
    # Keep even the inactive forms and the pixdim-based fallback geometry.
    # Copy only the spatial fields so descriptions, extensions, and intensity
    # scaling from the source cannot affect the mask.
    for field in (
        "pixdim", "xyzt_units", "qform_code", "sform_code",
        "quatern_b", "quatern_c", "quatern_d", "qoffset_x", "qoffset_y",
        "qoffset_z", "srow_x", "srow_y", "srow_z",
    ):
        header[field] = source.header[field]
    mask = type(source)(native_data, source.affine.copy(), header=header)
    mask.header.set_slope_inter(1.0, 0.0)
    return mask
