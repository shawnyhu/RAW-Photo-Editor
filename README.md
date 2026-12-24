# RAW Photo Editor

A lightweight, open-source RAW photo editor for Blender. Develop, composite and batch-export photographs offline.

Each photo has its own Blender scene and compositor stack. Keep the original RAW file intact, revisit an adjustment, or add your own nodes before export. One installer (about 76 MB) includes the RAW decoder, offline portrait models and Spektrafilm Lite for both supported platforms.

[Download the extension](https://github.com/shawnyhu/RAW-Photo-Editor/releases/latest) · [User guide](docs/workflow.md) · [Changelog](CHANGELOG.md)

For development on a new machine, start with the [developer handoff / 开发交接](docs/development.md). The [development log / 开发日志](docs/development-log.md) explains past design decisions and the tests that cover them.

## Workflow

- **Develop RAW files.** Set white balance and exposure, or load a camera profile. Work with smaller previews and export from the full-resolution original. For Sony α7 V Compressed (HQ) ARW files, choose **LibRaw**.
- **Meter the scene.** [Smart Exposure](docs/workflow.md#smart-exposure) considers local contrast, faces and bright areas in a single click. Analysis runs offline.
- **Crop and correct perspective.** Straighten to a fixed aspect ratio, place guides along architectural edges, or use automatic line detection.
- **Retouch portraits.** [Select face and body skin](docs/workflow.md#retouch), choose individual faces and [paint mask corrections](docs/workflow.md#edit-skin-mask). Soften blemishes and under-eye shadows, control texture and balance skin tones.
- **Build a look.** Pair film and print stocks in Spektrafilm Lite, then use Blender’s compositor for masks and blends. Lite runs entirely from the installed extension.
- **Edit a series.** Copy adjustments between selected photos and batch-export the results. Optionally [limit memory use or save a recovery snapshot](docs/workflow.md#copy-save-and-export).

## Installation

Requires **Blender 5.3 or later** on **Windows x64** or **macOS 14 or later on Apple Silicon**. Choose **Preferences → Get Extensions → Install from Disk**, select the `raw_photo_editor-<version>.zip` installer, then select **Open Photo Workspace**.

If you used the earlier `blender_raw` extension, disable it in **Preferences → Add-ons** before enabling `raw_photo_editor`. Set any custom add-on preferences again in the new entry.

**Opening an older project?** Version 1.3 bypasses retired Spektrafilm OFX nodes in editable groups. Keep a copy of the original project. [Read the migration notes](docs/workflow.md#opening-projects-with-spektrafilm-ofx) before saving or exporting.

## Build from source

The matching `raw_photo_editor-source-*.zip` includes the Windows decoder wheel and native source archives. Extract it and run:

```sh
blender -b --factory-startup --offline-mode --command extension build --source-dir blender_raw
```

The Git checkout includes all six dependency wheels. To rebuild the Windows RAW decoder itself, use the [decoder workflow](.github/workflows/prepare-decoder.yml).

## Licensing and redistribution

The extension code is GPL-3.0-or-later except where a file specifies another license. The [third-party notices](blender_raw/vendor/THIRD_PARTY.md) list the licenses, corresponding source and rebuild instructions for the bundled components. These include the [GPLv3 film renderer and CC BY-SA 4.0 stock data](blender_raw/vendor/spektrafilm/NOTICE.md), [portrait models](blender_raw/vendor/portrait/NOTICE.md) and [LibRaw bridge](blender_raw/vendor/nikon_he/README.md).

When sharing a build, provide its matching source and retain these notices and the stock changelog. Run the [distribution checks](docs/development.md#发行包与许可检查) before publishing.

Maintained by **ShawnHu**. [GPL-3.0-or-later](LICENSE) · [Third-party licenses and credits](blender_raw/vendor/THIRD_PARTY.md)
