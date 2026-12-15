"""Four-pane desktop viewer for matching and exporting NIfTI ROIs."""

import argparse
import sys
from typing import Literal

from PySide6 import QtCore, QtWidgets
from nibabel.filebasedimages import ImageFileError
import numpy as np
import pyqtgraph as pg

from .core import LoadedImage, RoiSelection, display_roi_slices, load_image
from .export import save_mask_pair


Plane = Literal["coronal", "sagittal"]
Mode = Literal["box", "full_slice"]
DEFAULT_BOX_MM = (28.0, 20.0, 36.0)


def emphasize(widget, point_size):
    font = widget.font()
    font.setPointSize(point_size)
    font.setBold(True)
    widget.setFont(font)


class ZoomViewBox(pg.ViewBox):
    """Use wheel zoom while keeping mouse drags from moving the image."""

    def mouseDragEvent(self, event, axis=None):
        event.accept()


class SliceView(pg.GraphicsLayoutWidget):
    """Display grid-aligned mm coordinates with voxel centres at index × spacing."""

    clicked = QtCore.Signal(float, float)

    def __init__(self):
        super().__init__()
        self.setBackground("#0a0f15")
        self.setMinimumSize(220, 160)
        self.view = ZoomViewBox(enableMenu=False)
        self.view.setAspectLocked(lock=True, ratio=1)
        self.addItem(self.view)
        self.image = pg.ImageItem(axisOrder="row-major")
        self.view.addItem(self.image)

        self.overlay = QtWidgets.QGraphicsRectItem()
        self.overlay.setPen(pg.mkPen("#83e4d4", width=1.5, cosmetic=True))
        self.overlay.setBrush(pg.mkBrush(131, 228, 212, 70))
        self.overlay.setZValue(1)
        self.overlay.hide()
        self.view.addItem(self.overlay, ignoreBounds=True)

        pen = pg.mkPen("#edf3f8", width=1, style=QtCore.Qt.PenStyle.DashLine)
        self.marker = pg.InfiniteLine(angle=0, pen=pen)
        self.marker.setZValue(2)
        self.marker.hide()
        self.view.addItem(self.marker, ignoreBounds=True)
        self.fit_to_pane = True
        self.view.sigResized.connect(self._fit_after_resize)
        self.view.sigRangeChangedManually.connect(self._keep_zoom)
        self.scene().sigMouseClicked.connect(self._click_image)

    def set_slice(self, data, spacing, levels):
        """Receive data in (horizontal, vertical) index order."""
        dx, dy = spacing
        nx, ny = data.shape
        self.image.setImage(np.ascontiguousarray(data.T), autoLevels=False, levels=levels)
        self.image.setRect(QtCore.QRectF(-dx / 2, -dy / 2, nx * dx, ny * dy))

    def reset_view(self):
        self.fit_to_pane = True
        self._fit_after_resize()

    def _fit_after_resize(self):
        if not self.fit_to_pane or self.image.image is None:
            return
        bounds = self.image.mapRectToParent(self.image.boundingRect())
        self.view.setRange(rect=bounds, padding=0.04)

    def _keep_zoom(self):
        self.fit_to_pane = False

    def set_overlay(self, axes, fixed_index, spacing, region):
        horizontal, vertical, fixed = axes
        if region is None or not region[fixed].start <= fixed_index < region[fixed].stop:
            self.overlay.hide()
            return
        dx, dy = spacing[horizontal], spacing[vertical]
        xs, ys = region[horizontal], region[vertical]
        self.overlay.setRect(
            (xs.start - 0.5) * dx, (ys.start - 0.5) * dy,
            (xs.stop - xs.start) * dx, (ys.stop - ys.start) * dy,
        )
        self.overlay.show()

    def _click_image(self, event):
        if event.isAccepted() or event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        scene_point = event.scenePos()
        if self.view.sceneBoundingRect().contains(scene_point) and self.image.contains(self.image.mapFromScene(scene_point)):
            point = self.view.mapSceneToView(scene_point)
            self.clicked.emit(point.x(), point.y())


def default_levels(data):
    """Choose one robust intensity window per volume so scrolling keeps it stable."""
    strides = tuple(slice(None, None, max(1, size // 64)) for size in data.shape)
    sampled = data[strides]
    finite = sampled[np.isfinite(sampled)]
    if not finite.size:
        return 0.0, 1.0
    # A large, constant background can dominate the low percentile. Keep the
    # window on the remaining intensities when there are enough to sample.
    above_floor = finite[finite > finite.min()]
    if 0.05 * finite.size <= above_floor.size <= 0.95 * finite.size:
        finite = above_floor
    low, high = map(float, np.percentile(finite, (1, 99)))
    if low == high:
        low, high = float(finite.min()), float(finite.max())
    if low == high:
        return low, low + max(1.0, abs(low) * 1e-6)
    return low, high


class ScanPane(QtWidgets.QWidget):
    """Independent navigation and ROI placement for one volume."""

    selection_changed = QtCore.Signal()

    def __init__(self, image: LoadedImage):
        super().__init__()
        self.loaded_image = image
        self.mode: Mode = "box"
        self.plane: Plane = "coronal"
        self.size_mm = DEFAULT_BOX_MM
        self.box_center: tuple[float, float, int] | None = None
        nx, ny, nz = image.display_data.shape
        self.cut_xy = (nx // 2, ny // 2)
        self.levels = default_levels(image.display_data)

        self.axial = SliceView()
        self.secondary = SliceView()
        self.secondary_title = QtWidgets.QLabel()
        self.slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slider.setRange(0, nz - 1)
        self.slider.setValue(nz // 2)
        self.slider.setAccessibleName(f"Axial slice for {image.source_path.name}")
        self.slice_label = QtWidgets.QLabel()
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.hide()
        self.clear_button = QtWidgets.QPushButton("Clear box")
        self.clear_button.clicked.connect(self.clear_box)
        reset = QtWidgets.QPushButton("Reset view")
        reset.clicked.connect(self.reset_views)

        layout = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel(image.source_path.name)
        title.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        title.setToolTip(str(image.source_path))
        emphasize(title, 16)
        emphasize(self.secondary_title, 13)
        emphasize(self.slice_label, 13)
        layout.addWidget(title)
        layout.addWidget(QtWidgets.QLabel("Axial · anterior ↑ · right →"))
        layout.addWidget(self.axial, 1)
        navigation = QtWidgets.QHBoxLayout()
        navigation.addWidget(self.slice_label)
        navigation.addWidget(self.slider, 1)
        navigation.addWidget(self.clear_button)
        navigation.addWidget(reset)
        layout.addLayout(navigation)
        layout.addWidget(self.secondary_title)
        layout.addWidget(self.secondary, 1)
        layout.addWidget(self.status)

        self.slider.valueChanged.connect(self._update_selection)
        self.axial.clicked.connect(self.place_at_mm)
        self.refresh()
        self.reset_views()

    @property
    def selection(self) -> RoiSelection | None:
        if self.mode == "full_slice":
            return RoiSelection.full_slice(self.slider.value())
        if self.box_center is not None:
            return RoiSelection.box(self.box_center, self.size_mm)
        return None

    def place_at_mm(self, x_mm: float, y_mm: float):
        if self.mode == "box" and self.box_center is not None:
            return
        nx, ny, _ = self.loaded_image.display_data.shape
        sx, sy, _ = self.loaded_image.spacing_mm
        x, y = x_mm / sx, y_mm / sy
        if not (-0.5 <= x < nx - 0.5 and -0.5 <= y < ny - 0.5):
            return
        self.cut_xy = (int(np.floor(x + 0.5)), int(np.floor(y + 0.5)))
        if self.mode == "box":
            self.box_center = (x, y, self.slider.value())
        self._update_selection()

    def clear_box(self):
        self.box_center = None
        self._update_selection()

    def set_plane(self, plane: Plane):
        if plane != self.plane:
            self.plane = plane
            self.refresh()
            self.secondary.reset_view()

    def set_roi(self, mode: Mode, size_mm: tuple[float, float, float]):
        if self.mode != mode and mode == "box" and self.box_center is not None:
            x, y, _ = self.box_center
            self.cut_xy = (int(np.floor(x + 0.5)), int(np.floor(y + 0.5)))
        self.mode = mode
        self.size_mm = size_mm
        self._update_selection()

    def reset_views(self):
        self.axial.reset_view()
        self.secondary.reset_view()

    def _update_selection(self):
        self.refresh()
        self.selection_changed.emit()

    def refresh(self):
        image = self.loaded_image
        data = image.display_data
        sx, sy, sz = image.spacing_mm
        z = self.slider.value()
        x, y = self.cut_xy
        self.slice_label.setText(f"Slice {z + 1} / {data.shape[2]}")
        self.axial.set_slice(data[:, :, z], (sx, sy), self.levels)
        if self.plane == "coronal":
            axes, cut = (0, 2, 1), y
            self.secondary_title.setText("Coronal · superior ↑ · right →")
            self.secondary.set_slice(data[:, y, :], (sx, sz), self.levels)
        else:
            axes, cut = (1, 2, 0), x
            self.secondary_title.setText("Sagittal · superior ↑ · anterior →")
            self.secondary.set_slice(data[x, :, :], (sy, sz), self.levels)
        self.secondary.marker.setValue(z * sz)
        self.secondary.marker.show()

        region = None
        selection = self.selection
        message = ""
        try:
            if selection is not None:
                region = display_roi_slices(image, selection)
        except ValueError as error:
            message = str(error)
        self.status.setText(message)
        self.status.setVisible(bool(message))
        self.clear_button.setEnabled(self.mode == "box" and self.box_center is not None)
        self.axial.set_overlay((0, 1, 2), z, image.spacing_mm, region)
        self.secondary.set_overlay(axes, cut, image.spacing_mm, region)


class DesktopPanes(QtWidgets.QWidget):
    """Two scan panes with shared ROI and secondary-view controls."""

    def __init__(self, left: LoadedImage, right: LoadedImage):
        super().__init__()
        self.setWindowTitle("ROI Matcher")
        self.left = ScanPane(left)
        self.right = ScanPane(right)
        self.plane: Plane = "coronal"
        self.plane_button = QtWidgets.QPushButton("Switch to sagittal")
        self.plane_button.clicked.connect(self._switch_plane)
        self.save_button = QtWidgets.QPushButton("Save mask pair")
        emphasize(self.save_button, 13)
        self.save_button.clicked.connect(self.save_pair)
        self.mode = QtWidgets.QComboBox()
        self.mode.addItem("3D box", "box")
        self.mode.addItem("Full slice", "full_slice")
        self.dimensions = []

        controls = QtWidgets.QHBoxLayout()
        controls.addWidget(QtWidgets.QLabel("ROI mode"))
        controls.addWidget(self.mode)
        for axis, value in zip(("Width", "Height", "Depth"), DEFAULT_BOX_MM, strict=True):
            field = QtWidgets.QDoubleSpinBox()
            field.setRange(0.01, 10000)
            field.setValue(value)
            field.setSuffix(" mm")
            field.setAccessibleName(axis)
            controls.addWidget(QtWidgets.QLabel(axis))
            controls.addWidget(field)
            self.dimensions.append(field)
        controls.addStretch(1)
        help_button = QtWidgets.QPushButton("Help")
        help_button.clicked.connect(self.show_help)
        controls.addWidget(help_button)

        pair = QtWidgets.QHBoxLayout()
        pair.addWidget(self.left, 1)
        pair.addWidget(self.right, 1)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addLayout(pair, 1)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(self.plane_button)
        actions.addStretch(1)
        actions.addWidget(self.save_button)
        layout.addLayout(actions)

        self.mode.currentIndexChanged.connect(self._set_roi)
        for field in self.dimensions:
            field.valueChanged.connect(self._set_roi)
        for pane in (self.left, self.right):
            pane.selection_changed.connect(self._update_save_button)
        self._update_save_button()

    def _selected_pair(self):
        left, right = self.left.selection, self.right.selection
        if left is None or right is None:
            return None
        try:
            display_roi_slices(self.left.loaded_image, left)
            display_roi_slices(self.right.loaded_image, right)
        except ValueError:
            return None
        return (self.left.loaded_image, left), (self.right.loaded_image, right)

    def _update_save_button(self):
        self.save_button.setEnabled(self._selected_pair() is not None)

    def save_pair(self):
        pair = self._selected_pair()
        if pair is None:
            return
        dialog = QtWidgets.QMessageBox(self)
        dialog.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        try:
            paths = save_mask_pair(*pair)
        except (ImageFileError, OSError, ValueError) as error:
            dialog.setIcon(QtWidgets.QMessageBox.Icon.Warning)
            dialog.setWindowTitle("Could not save mask pair")
            dialog.setText("Could not save mask pair")
            dialog.setInformativeText(str(error))
        else:
            dialog.setIcon(QtWidgets.QMessageBox.Icon.Information)
            dialog.setWindowTitle("Mask pair saved")
            dialog.setText("Mask pair saved")
            dialog.setInformativeText("\n".join(str(path) for path in paths))
        dialog.exec()

    def _switch_plane(self):
        self.plane = "sagittal" if self.plane == "coronal" else "coronal"
        next_plane = "sagittal" if self.plane == "coronal" else "coronal"
        self.plane_button.setText(f"Switch to {next_plane}")
        for pane in (self.left, self.right):
            pane.set_plane(self.plane)

    def _set_roi(self):
        mode = self.mode.currentData()
        size = tuple(field.value() for field in self.dimensions)
        for field in self.dimensions:
            field.setEnabled(mode == "box")
        for pane in (self.left, self.right):
            pane.set_roi(mode, size)

    def show_help(self):
        QtWidgets.QMessageBox.information(
            self, "ROI Matcher help",
            "Use each axial slider to find the same anatomical level by eye. The dashed line "
            "marks the axial slice in the coronal or sagittal view.\n\n"
            "In 3D box mode, set width, height, and depth, then click once on each axial image. "
            "Use Clear box to place it again. In Full slice mode the selection follows the slider "
            "and a click chooses where to view the secondary plane.\n\n"
            "Use the wheel or trackpad to zoom, and click Reset view to fit the images.\n\n"
            "Save mask pair writes a mask beside each input. If either name is taken, both masks "
            "receive the same hour-and-minute suffix. Saving with that suffix again replaces that pair.",
        )


def main():
    """Open the ROI Matcher desktop app."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("left_image", nargs="?")
    parser.add_argument("right_image", nargs="?")
    args = parser.parse_args()
    app = QtWidgets.QApplication([sys.argv[0]])
    images = []
    for side, path in (("left", args.left_image), ("right", args.right_image)):
        if path is not None:
            try:
                images.append(load_image(path))
            except (ImageFileError, OSError, ValueError) as error:
                parser.error(str(error))
            continue
        while True:
            chosen, _ = QtWidgets.QFileDialog.getOpenFileName(
                None, f"Open {side} image", "", "NIfTI images (*.nii *.nii.gz)",
            )
            if not chosen:
                return 0
            try:
                images.append(load_image(chosen))
            except (ImageFileError, OSError, ValueError) as error:
                QtWidgets.QMessageBox.warning(None, "Could not open image", str(error))
            else:
                break
    viewer = DesktopPanes(*images)
    viewer.resize(1150, 800)
    viewer.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
