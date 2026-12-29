# RAW Photo Editor

A lightweight, open-source photo editor for Blender. Develop RAW files, composite images and batch-export photographs offline.

Each photo has its own Blender scene and compositor stack. Keep the original intact, revisit an adjustment, or add your own nodes before export. One installer includes the RAW decoder, offline portrait models and the Film Simulation node for both supported platforms.

[Download the latest release](https://github.com/shawnyhu/RAW-Photo-Editor/releases/latest) · [User guide](docs/workflow.md) · [Changelog](CHANGELOG.md)

For development on a new machine, start with the [developer handoff / 开发交接](docs/development.md). The [development log / 开发日志](docs/development-log.md) explains past design decisions and the tests that cover them.

## Workflow

- **Import a mixed selection.** [Photo Gallery](docs/workflow.md#originals-and-adjustments) accepts RAW, JPEG, PNG, TIFF, BMP and WebP files in one batch. **Raw Reader → Raw Developer** handles the input automatically. For Sony α7 V Compressed (HQ) ARW files, choose **LibRaw**.
- **[Browse in the Viewer](docs/workflow.md#viewing-and-checking-focus).** With the sampling tool over the photo, press **↑** or **←** for the previous match and **↓** or **→** for the next. Pause on a photo and the Viewer loads the original resolution in place when memory and cache space allow.
- **[Inspect details](docs/workflow.md#viewing-and-checking-focus).** Point at a detail and press **Z** or double-click to center it at **1:1**. Repeat to fit the photo. Enable the pin beside **1:1** to compare the same area across similar shots. Export uses the full development.
- **Set up a photo in one click.** Choose [Add Scene Effect → Add Photo Workflow](docs/workflow.md#other-effects) to add missing stages and order all six cards on the current photo. Existing settings are preserved.
- **Meter the scene.** [Smart Exposure](docs/workflow.md#smart-exposure) considers contrast, faces and highlights offline. Use **−1/3**, **0** and **+1/3** under Exposure to fine-tune or reset manual compensation independently.
- **[Transform the image](docs/workflow.md#transform).** Rotate in 90° steps, flip horizontally or vertically, crop to an aspect ratio and correct perspective with guides or automatic line detection.
- **[Adjust levels](docs/workflow.md#auto-level).** Inspect the RGB histogram, fit black and white automatically or use five controls to shape contrast.
- **Retouch portraits.** [Select face and body skin](docs/workflow.md#retouch), choose individual faces and [paint mask corrections](docs/workflow.md#edit-skin-mask). Soften blemishes and under-eye shadows, control texture and balance skin tones.
- **Build a look.** Pair film and print stocks in Film Simulation, then use Blender’s compositor for masks and blends. With Live Preview on, you can see a draft of the new film while the bundled Spektrafilm engine finishes the full scan offline.
- **Edit a series.** Copy adjustments between selected photos and batch-export the results. On Apple Silicon, Film Simulation automatically manages Metal memory for large photos. Optionally [limit memory use or save a recovery snapshot](docs/workflow.md#copy-save-and-export).

## Installation

Requires **Blender 5.3 or later** on **Windows x64** or **macOS 14 or later on Apple Silicon**. Choose **Preferences → Get Extensions → Install from Disk**, select the `raw_photo_editor-<version>.zip` installer and enable the extension.

Choose **Window → Open Photo Workspace** to use the current project. Choose **File → New → Raw Photo Editor** to start a new project in the photo workspace.

If you used the earlier `blender_raw` extension, disable it in **Preferences → Add-ons** before enabling `raw_photo_editor`. Set any custom add-on preferences again in the new entry.

**Opening an older project?** Version 1.3 bypasses retired Spektrafilm OFX nodes in editable groups. Keep a copy of the original project. [Read the migration notes](docs/workflow.md#opening-projects-with-spektrafilm-ofx) before saving or exporting.

## Build from source

The matching `raw_photo_editor-source-*.zip` includes the Windows decoder wheel and native source archives. Run the following command in the extracted directory or the repository root.

```sh
blender -b --factory-startup --offline-mode --command extension build --source-dir blender_raw
```

The Git checkout includes all six dependency wheels. To rebuild the Windows RAW decoder itself, use the [decoder workflow](.github/workflows/prepare-decoder.yml).

## Licensing and redistribution

The extension code is GPL-3.0-or-later except where a file specifies another license. The [third-party notices](blender_raw/vendor/THIRD_PARTY.md) list the licenses, corresponding source and rebuild instructions for the bundled components. These include the [GPLv3 film renderer and CC BY-SA 4.0 stock data](blender_raw/vendor/spektrafilm/NOTICE.md), [portrait models](blender_raw/vendor/portrait/NOTICE.md) and [LibRaw bridge](blender_raw/vendor/nikon_he/README.md).

When sharing a build, provide its matching source and retain these notices and the stock changelog. Run the [distribution checks](docs/development.md#发行包与许可检查) before publishing.

Maintained by **ShawnHu**. [GPL-3.0-or-later](LICENSE) · [Third-party licenses and credits](blender_raw/vendor/THIRD_PARTY.md)
