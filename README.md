# ROI Matcher

ROI Matcher is a Python desktop tool for manually selecting an axial level and ROI on two thigh images. Either side can load any supported modality. Save one binary mask beside each source NIfTI. The project includes the [desktop mockup](docs/ui-mockup.svg) and a synthetic thigh pair for trying both ROI modes.

## Run the desktop app

From this directory, activate the local environment and open the generated demo pair:

```sh
source .venv/bin/activate
roi-matcher \
  fixtures/desktop-demo/mri/synthetic_mri.nii.gz \
  fixtures/desktop-demo/ct/synthetic_ct.nii.gz
```

For a fresh checkout, create `.venv` with Python 3.12 or newer, activate it, run `python -m pip install -e '.[desktop,mockup]'`, and generate the pair with `roi-matcher-fixture fixtures/desktop-demo`. Run `roi-matcher` without paths to pick the two files.

## Help

1. Load two NIfTI volumes. Use the independent axial sliders to find the same anatomical level by eye. The dashed line in each secondary panel marks the current axial slice in that scan. Switch between coronal and sagittal with the shared control.
2. Choose **3D box** for a volume. Set a common width, height, and depth in millimetres and click once on each axial image. The box stays where you placed it as you scroll or zoom. Use **Clear box** to place it again. In **Full slice** mode, the selection follows each axial slider and clicking moves the secondary view through that point.
3. Select **Save mask pair** to write one mask beside each source NIfTI. If either base output name exists, both files get the same local time suffix (`HHmm`, such as `_1532`). Saving again with that suffix replaces the suffixed outputs.

## Generate the demo images

From this directory with Python 3.12 or newer:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[mockup]'
roi-matcher-fixture fixtures/demo
python docs/render_mockup.py
```

The fixture command writes `fixtures/demo/mri/synthetic_mri.nii.gz` and `fixtures/demo/ct/synthetic_ct.nii.gz`. The mockup renderer samples the same generator in memory. The phantom has a femoral shaft, anterior quadriceps compartments, and a small cortical ridge at the demonstration level. In the display, the ridge centre is MRI slice **41 of 76** and CT slice **59 of 112** (one-based, inferior to superior). The arrays have different spacing, coverage, contrast, and scanner-coordinate origins. The mockup illustrates a 28 × 20 × 36 mm box. Those dimensions and the synthetic intensities are demonstration values. Use Sean’s thigh data later to assess coverage, orientation, and usability.

## Implementation handoff

1. **Image geometry and mask core.** In `roi_matcher.core`, `load_image(path)` returns a `LoadedImage` with `source_path`, `native_image`, `display_data`, `spacing_mm`, and the forward and inverse orientation transforms. The input must be scalar 3D NIfTI with declared spatial units. Metres and microns are converted to millimetres for selection. The display uses NiBabel's effective affine and reorders or flips axes to increase towards right, anterior, and superior. The core rejects sheared affines and axes more than 5° from cardinal directions. This angle is a provisional software limit.

   Construct `RoiSelection.box((x, y, z), (width_mm, height_mm, depth_mm))` or `RoiSelection.full_slice(z)`. Display indices are zero-based, with integer coordinates at voxel centres. A box may touch the field-of-view edge, which lies half a voxel beyond the outermost centre. Inclusion is on all three axes and includes voxel centres on the boundary within a numerical tolerance of one millionth of a voxel. Empty or out-of-bounds boxes raise `ValueError`. Use `display_roi_slices(image, selection)` for the exact occupied index ranges in the preview. `create_native_mask(image, selection)` returns an unsaved binary `uint8` NIfTI in the native grid with the source affine, qform/sform, and spatial units.
2. **Desktop panes.** `DesktopPanes(left, right)` in `roi_matcher.viewer` takes two `LoadedImage` objects and exposes `left` and `right` scan panes. Each pane exposes its `loaded_image`, current `selection`, and a `selection_changed` signal. Use `display_roi_slices` to validate selections before enabling paired save. The PySide6 and PyQtGraph preview has independent sliders, a shared coronal/sagittal button below the panes, fixed translucent overlays from the mask core, aspect-locked views with wheel zoom, reset, and a Help dialog. One automatic display window per scan keeps the contrast stable as you scroll.
3. **Paired save.** `save_mask_pair(left, right)` in `roi_matcher.export` takes one `(LoadedImage, RoiSelection)` tuple per scan. It writes `<source-stem>_matched_roi.nii.gz` beside each source. If either base path exists, both names receive the same local `HHmm` suffix. The same clock minute on a later date also reuses those suffixed paths. The exporter requires distinct output paths, stages both masks before publishing, and rolls back a partial save, restoring any mask it replaced. The app reports both paths after success.
4. **Smoke check.** Install locally and launch the GUI. Match the landmark by eye, switch secondary planes, and save each ROI mode. On reload, verify voxel membership, native geometry, extent over multiple slices in the box example, and single-plane coverage in full-slice mode. Include an axis permutation or flip derived from the synthetic inputs. Test a collision on only one base path, then save again with the same time suffix to check replacement. Simulate a failed second save to check rollback, including when the first path already had a suffixed file. The synthetic trial checks software behaviour. Study-level matching remains a separate evaluation.
