# ROI Matcher

ROI Matcher helps you place a region of interest in the same anatomical area on two different types of scans, such as an MRI and a CT, when aligning the scans by registration is difficult. You find the matching level by eye and place an ROI on each scan. The app saves a separate mask beside each source image, on that image’s original voxel grid. The scans can have different resolutions and fields of view.

## Before you start

- Use two 3D NIfTI files ending in `.nii` or `.nii.gz`.
- **Check the voxel dimensions in both NIfTI headers.** The header must state the correct physical size of each voxel along all three axes, including the spacing between slices, and declare the spatial units. The app uses those values to draw and save a box in millimetres. If the header is wrong, a box labelled `20 mm` can cover the wrong amount of tissue.

## Install on a Mac

These steps are for macOS 14 or newer. You only need to install the app once per copy of the project folder.

1. Install **Python 3.12** using the macOS installer from [Python.org](https://www.python.org/downloads/macos/). If you already have Python 3.12, skip the installer.
2. Sign in to GitHub and check that you can open the [ROI Matcher repository](https://github.com/mcgarrysd/roi-matcher). If you cannot see it, ask the repository owner for access.
3. Open **Terminal** using Spotlight. Run `git --version`. If macOS prompts you to install command line tools, complete that installation and run `git --version` again.
4. If Git is already set up to access private GitHub repositories, skip this step. Otherwise, install the [GitHub command-line tool](https://github.com/cli/cli/blob/trunk/docs/install_macos.md) and run the two lines below. Follow the browser prompts after the first line and sign in with the GitHub account that can access ROI Matcher.

   ```sh
   gh auth login --hostname github.com --git-protocol https --web
   gh auth setup-git --hostname github.com
   ```

5. Paste these commands into Terminal one line at a time, pressing Return after each line. The first line of output should start with `Python 3.12`. If it doesn’t, check that Python 3.12 was installed and reopen Terminal before continuing.

   ```sh
   python3.12 --version
   cd ~/Downloads
   git clone https://github.com/mcgarrysd/roi-matcher.git
   cd roi-matcher
   python3.12 -m venv .venv
   source .venv/bin/activate
   python -m pip install '.[desktop]'
   ```

   The `.venv` folder keeps the app’s Python packages together. After activation, you should see `(.venv)` at the start of the Terminal prompt. Wait for the installation command to finish before opening the app.

## Open the app

Run these commands in Terminal each time you start a new session:

```sh
cd ~/Downloads/roi-matcher
source .venv/bin/activate
roi-matcher
```

Choose the first scan in the file picker, then choose the second. To practise first, open these two files from the `roi-matcher` folder, in this order:

1. `fixtures/desktop-demo/mri/synthetic_mri.nii.gz`
2. `fixtures/desktop-demo/ct/synthetic_ct.nii.gz`

These scans are synthetic. The small ridge on the thigh bone is centred at **slice 41** on the MRI and **slice 59** on the CT. Try those slices to see how the same feature can appear at different slice numbers.

## Match an ROI and save it

1. **Find the same anatomical level.** Move the slider under each top image independently. Use a landmark you can see on both scans. The lower panes show the leg from the side or front, and the dashed line marks the level of the top slice. The button at the bottom switches both lower panes between coronal and sagittal. Scroll over an image to zoom and use **Reset view** to fit it again.
2. **Choose the ROI mode.** For **3D box**, enter the width, height, and depth in millimetres using the dimensions specified for your study. Click once to place the box on each top image. Each box stays in place as you browse other slices. To move it, click **Clear box** on that scan and place it again. For **Full slice**, use each slider to select a whole slice. A click in this mode adjusts the lower view.
3. **Check both overlays.** The shaded area shows what will be saved. For a box, review its depth in the lower view. If the app reports that a box extends outside the image, reduce its size if your study allows it or clear it and choose a valid location.
4. **Click Save mask pair.** The app shows the locations of both saved files. For example, `thigh_mri.nii.gz` produces `thigh_mri_matched_roi.nii.gz` in the same folder. If either base output name exists, both new names get the same local hour-and-minute suffix, such as `_1532`. A later save with that suffix replaces those suffixed files, even on another date. Rename or move any masks you need to keep before saving another pair with the same suffix.

To work on another pair, close the window and run `roi-matcher` again in the same Terminal session. If you see `command not found: roi-matcher`, return to the project folder and run `source .venv/bin/activate` before launching.

## License

ROI Matcher is licensed under the [GNU General Public License v3.0](LICENSE).
