"""Write the two native-space masks beside their source images."""

from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import stat
from tempfile import mkdtemp
import warnings

import nibabel as nib
import numpy as np

from .core import LoadedImage, RoiSelection, create_native_mask


def _stem(source: Path) -> str:
    return source.name[:-7] if source.name.lower().endswith(".nii.gz") else source.name[:-4]


def _output_paths(sources: tuple[Path, Path], when: datetime) -> tuple[tuple[Path, Path], bool]:
    def names(suffix):
        return tuple(source.parent.resolve() / f"{_stem(source)}_matched_roi{suffix}.nii.gz" for source in sources)

    base = names("")
    if base[0].name.casefold() == base[1].name.casefold() and base[0].parent.samefile(base[1].parent):
        raise ValueError("The two source images must produce different mask paths.")
    suffixed = any(os.path.lexists(path) for path in base)
    paths = names(when.strftime("_%H%M")) if suffixed else base
    source_paths = {source.resolve() for source in sources}
    for path in paths:
        if path.resolve() in source_paths:
            raise ValueError("A mask path would replace a source image.")
        if path.exists() and any(source.exists() and path.samefile(source) for source in source_paths):
            raise ValueError("A mask path refers to a source image.")
    return paths, suffixed


@dataclass
class _StagedMask:
    destination: Path
    directory: Path
    had_previous: bool = False
    published: bool = False

    @property
    def mask(self):
        return self.directory / "mask.nii.gz"

    @property
    def backup(self):
        return self.directory / "previous.nii.gz"

    def stage(self, image, selection):
        mask = create_native_mask(image, selection)
        nib.save(mask, self.mask)
        reloaded = nib.load(self.mask)
        if (
            reloaded.get_data_dtype() != np.uint8
            or not np.array_equal(reloaded.affine, mask.affine)
            or not np.array_equal(np.asanyarray(reloaded.dataobj), np.asanyarray(mask.dataobj))
        ):
            raise OSError(f"Could not verify the staged mask for {self.destination}")

    def publish(self, allow_replace):
        if allow_replace and os.path.lexists(self.destination):
            if not stat.S_ISREG(self.destination.lstat().st_mode):
                raise OSError(f"Cannot replace a non-regular file at {self.destination}")
            os.link(self.destination, self.backup, follow_symlinks=False)
            self.had_previous = True
            self.mask.replace(self.destination)
        else:
            # A new name must still be free when it is published.
            os.link(self.mask, self.destination)
        self.published = True

    def rollback(self):
        if self.had_previous:
            self.backup.replace(self.destination)
        else:
            self.destination.unlink()

    def discard(self):
        self.mask.unlink(missing_ok=True)
        self.backup.unlink(missing_ok=True)
        self.directory.rmdir()


def save_mask_pair(
    left: tuple[LoadedImage, RoiSelection],
    right: tuple[LoadedImage, RoiSelection],
    *,
    now: datetime | None = None,
) -> tuple[Path, Path]:
    """Stage and verify both masks, then publish both or roll back on failure."""
    pair = (left, right)
    sources = tuple(image.source_path for image, _ in pair)
    paths, allow_replace = _output_paths(sources, now if now is not None else datetime.now())
    staged = []
    retained_backups = []
    try:
        for (image, selection), path in zip(pair, paths, strict=True):
            item = _StagedMask(path, Path(mkdtemp(prefix=".roi-matcher-", dir=path.parent)))
            staged.append(item)
            item.stage(image, selection)
        for item in staged:
            item.publish(allow_replace)
    except Exception as error:
        details = []
        for item in reversed(staged):
            if item.published:
                try:
                    item.rollback()
                except OSError as rollback_error:
                    details.append(f"{item.destination}: {rollback_error}")
                    if item.had_previous:
                        retained_backups.append(item.directory)
                        details.append(f"Previous version retained at {item.backup}")
        if details:
            raise OSError("Save failed and rollback was incomplete.\n" + "\n".join(details)) from error
        raise
    finally:
        for item in staged:
            if item.directory not in retained_backups:
                try:
                    item.discard()
                except OSError as error:
                    warnings.warn(f"Could not remove temporary mask files in {item.directory}: {error}", stacklevel=2)
    return paths
