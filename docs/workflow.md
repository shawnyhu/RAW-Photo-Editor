# Photo workspace guide

This guide covers **RAW Photo Editor 1.5.1-beta.43**.

## Originals and adjustments

Choose **File → New → Raw Photo Editor** to start an empty, untitled project with the gallery on the left, the image in the middle and the effect stack on the right. Blender’s usual save prompt applies to unsaved changes. Choose **Cancel** to keep working in the current file.

To edit photos in an existing project, choose **Window → Open Photo Workspace**.

Click **Import** in **Photo Gallery**. You can select RAW files, JPEG, PNG, TIFF, BMP and WebP images together. Use **File Format** to filter the gallery by extension. Select a thumbnail to activate that photo’s scene. Every photo starts with **Raw Reader → Raw Developer**. The reader chooses the input processing automatically.

Use **Add Scene Effect** above the stack to add a card. In a narrow panel the button reads **Add Effect**. Click **Compositor** beside it to open or close the selected effect’s node group.

In Photo Gallery a highlighted filter icon means filters are active. Open **Filter** to see how many photos match and how many selected photos are hidden. **Select Only Visible** selects all matches, including rows outside the viewport, and deselects the rest. With zero matches it leaves the selection unchanged. **Clear Filters** or the **×** next to the filter icon restores all rows while keeping the selection.

### Viewing and checking focus

Select a photo to fit it in the Viewer. With the sampling tool active and the pointer over the photo, press **↑** or **←** for the previous photo and **↓** or **→** for the next. The arrows follow the Gallery filters and stop at the first and last match. An existing Image Editor shortcut takes precedence.

The first preview fits the editor. Pause on a photo and the Viewer automatically develops it at the original resolution, keeping your framing. Continue browsing or zoom and pan while **Refining** appears. Going to **1:1** can reuse the same full-size read, even if it is still running. At Fit the entire photo remains visible. Use **1:1** to see individual pixels.

During zoom and preview changes, the editor checks the displayed image size without requesting a full copy of the pixels when both axes match the scene. If the view is still resizing or the dimensions differ, it checks the image directly. This is automatic and leaves the rendering settings unchanged.

On supported photos between 2 and 12 megapixels, the fitted image stays visible while Film Simulation processes the full resolution. Zoom, pan or move to another photo at any time. The Viewer checks that the photo and settings still match before showing the full result. If you are dragging, it waits until you finish the gesture.

This happens automatically with a single Standard/sRGB Viewer, all six workflow cards, **As Shot** exposure, inactive Retouch and unchanged Transform. Reader and Developer must share the same decode, with enough free memory and a running Film renderer. Mac supports ordinary images and compatible camera RAW files. On Windows this also works with JPEGs using hardware or software Vulkan. Compatible Windows RAW files require hardware Vulkan for this shortcut. Other configurations use the regular preview queue.

When you return to a photo at Fit, the Viewer can briefly show a reduced copy of a completed edit. It checks the linked file, adjustments and display settings first. On eligible photos over 4 and up to 12 megapixels, the editor gives this image the first redraw before it requests a fresh composite. The cache holds up to four photos in 32 MiB. It works in one Standard/sRGB Viewer with the six workflow cards, unchanged Transform and inactive Retouch. Other configurations use the normal Viewer.

For photos over 4 and up to 12 megapixels, a completed, uninterrupted return to the same Fit can keep the existing gallery thumbnail. This saves a full-frame readback. Blender still renders the native Viewer.

Above 12 megapixels, eligible photos with **As Shot** exposure reuse the earlier Fit after the original-size render has confirmed the same settings. This avoids reading the full canvas again. Fine texture, grain and automatic levels can look different in a small preview. Wait for the native image to judge them at **1:1**. This temporary display never enters an export.

Blender can also keep a recent decoded image in memory so returning to it skips a file read. Closed previews and oversized buffers that have already been dropped free their slots immediately. The editor limits inactive decoded buffers to 384 MiB and protects images still in use.

When memory or space for the preview cache is tight, the Viewer can keep a smaller preview and load the extra detail as you zoom. A full Film scan can still take time, especially on large images.

With the regular image sampling tool, point at a detail in the photo Viewer and press **Z** or double-click. The editor centers it in the visible area at 1:1. Repeat to fit. If your Image Editor already uses **Z** for another command, such as Zoom Border in the Industry Compatible keymap, use double-click. The **1:1** button's tooltip lists the available gestures.

Click **1:1** in the Image Editor header to inspect detail at one developed pixel per display pixel. Click it again to return to the whole photo. In a narrow editor, use Blender’s operator search for **Fit / Actual Pixels**. The button reads **Fit** at actual pixels. The editor selects the preview resolution automatically. A previous selection saved in an older project does not lock the Viewer to that size.

In the Raw Photo Editor workspace, the upper left of the Viewer shows a moving bar while the preview is being prepared. The label below names the active node or stage. During a full Film scan with a top header it shows the requested pixel dimensions, such as **6048×4032**. The photo may still be coming into focus. Other stages show elapsed time. A narrow editor can hide this extra information. Two labels such as **Reader + Film** indicate simultaneous jobs. **Compositing** covers the pass Blender reports as a single job. A fraction such as **2/5** counts completed parts of the current preview task. The moving highlight shows activity, including when a renderer cannot report a percentage. The bar normally runs along the bottom edge of the top header, just above the label. If you hide the header or move it to the bottom, the bar stays inside the top left of the image area. The indicator clears automatically when the preview settles. During a slow draw it yields time for input. A busy Blender window or graphics driver can still delay a refresh.

With the standard sRGB view and a compatible live Film Simulation, zoom to **1:1** and pause briefly. The part of the photo you are inspecting can come into focus while the rest is still developing. Production grain stays anchored to the image. You can pan or move to another photo at any time.

On a large enough view, the first pass can concentrate on the center, then expand to the surrounding area. Panning changes which part gets priority. The editor can also draw a single finished crop in smaller sections, starting near the focus. Neighboring sections share border samples. This keeps fine lines continuous even between whole-pixel zoom factors. All parts use the same exposure and level settings. Effects that need the full photograph, such as halation and diffusion, wait for the matching full scan.

On photos up to 24 MP, the editor uses recent render times and available memory to decide whether a second renderer can prepare a small area sooner. If the full Film scan is likely to finish first, the editor can show the visible part of that scan while Blender composites the whole photo. This path includes the actual grain, halation, diffusion and automatic black and white points from the full image. For opaque Film previews, you can see that detail before the histogram finishes updating. On larger photos the original worker can prepare one more small area before starting the full scan.

On Mac, zoomed detail uses the same filter grid and physical film size as the full image, with or without grain. When a full scan is nearly ready, the editor can replace the first detail with the visible area from that scan. It keeps the earlier image on screen until the new area has finished uploading. If you move again before the replacement arrives, only the matching area can take over. On a Mac this can also work on a 24–33 MP JPEG while the editor is holding a detailed view at 1:1.

The full Viewer takes over automatically. If you change exposure or disable or reorder a card mid-render, the old detail disappears while the new preview develops. Wait for the progress indicator to disappear before judging automatic levels, since an earlier tile can still use the small preview’s levels. Active Retouch adjustments, changes to framing, custom graphs or limited memory can require the full preview. Saving and exporting never use the temporary overlay.

With Live Preview on, the editor can start the Film renderer while the Reader develops the photo. If the adjustments before Film require Blender to render the scene, the editor switches workers automatically. When the fitted image is on screen and the original is ready, the Viewer can start refining sooner. Continue browsing as usual.

On Windows and Mac, when a compatible six-card setup can share the Reader decode with Raw Developer, the editor can begin reading the original in the background during the fitted Film preview. This short head start is limited to photos of roughly 2 to 12 megapixels. You can zoom, switch photos or start an export as usual. Larger photos wait for the fitted preview to settle.

If your Mac has too little memory for the full preview, the editor can release reloadable buffers from other photos one at a time and check memory again. For compatible JPEGs over 12 MP and up to about 33 MP, it can also prepare the original on disk while the fitted image stays in view. Press **Z** as usual. If the read is still running, the editor can use the same read. The full Film preview still needs time to render. RAW files keep their usual full-resolution decoding path.

If an early read fails while you zoom in, the editor can try the regular read immediately. To limit disk use during fast browsing, it stops starting early reads when unrequested files reach eight items or the remaining allowance is too small for another photo. This separate 512 MiB allowance counts compressed and uncompressed files. A full-resolution preview request releases its entry. No extra controls are needed.

On a Mac, when you zoom into a compatible JPEG over 24 MP and up to 33 MP, the first detailed area can stay visible while Film scans the full image. With a warm renderer and enough memory, the editor updates Raw Reader and Film together when the scan is ready. With all six standard effects enabled and no Retouch or Transform edits, the editor can now show the finished scan without also loading the full Reader image into Blender during the redraw. Turning off Film Simulation or changing the workflow brings the live input back automatically. You may still notice a pause while Blender loads the scan and composites the final preview. Saving and rendering use the normal effect chain.

If the shared renderer has already picked up a slow first tile, the editor can give it an extra 1.5 seconds to appear. You can continue to pan, edit or change photos. This grace period does not change the resolution or Film settings.

If you briefly return to Fit and zoom back in within 1.5 seconds, the editor can reuse the same detail and scan, even if it finishes during that brief pause. It hides the detail at Fit and checks the photo and adjustments again on return. If you stay at Fit, the zoom request cannot force the full image to load. The usual memory checks still apply.

The editor keeps the Film renderer ready for a short time after a preview. If you switch photos while the renderer is still reading the previous image, it can skip the old scan. If Film has already finished and the editor is writing preview files, it can drop that output and keep the renderer ready for the next photo. This happens automatically. When memory is tight it can release the renderer or wait for the full image instead of preparing a second region. The editor can write up to 2 GiB of uncompressed preview files per session to shorten loading delays. Film and, on Macs, eligible full-resolution Reader previews share this allowance. The Reader uses the same full-precision pixels for both formats. It keeps lossless ZIP compression when space is low or **Pack Cache Images** is on. The allowance covers newly written uncompressed files only. Other cache files still use disk space.

For a sequence with similar framing, enable **Keep 1:1 Focus** using the pin beside the zoom button. Double-click a detail such as an eye, then press **Down** or **Right** to inspect the same position in the next shot. The pin follows the center of the visible area, including when the sidebar is open. It uses the position within the frame, so a moving subject may need a small pan. Different aspect ratios, reflected or cropped frames and paused Film scans open at Fit. Clicking a Gallery thumbnail still fits the image. The pin is off by default and is not saved in the project.

With the pin on, wait for the full preview to settle once, then use the arrow keys to revisit the same detail. The editor can show a saved portion of the finished six-effect preview while Blender composites the photo again. This works in a single Viewer at 1:1 with Standard sRGB, linked originals and unchanged framing and edits.

The cache holds up to four recent crops within 64 MiB. A crop can use up to 32 MiB. Above 12 megapixels, capturing a crop requires a temporary read of the full Viewer. The editor checks available memory first and skips this step if memory is tight or the temporary buffer would exceed 1 GiB. You can keep browsing normally. The cache also skips transparent areas, active retouching, transformed frames and custom graphs. Undo, redo and opening another project clear it. Exports always use the full render.

When idle, the Gallery can prepare one adjacent linked 8-bit RGB JPEG up to 24 MP in the direction you are browsing. Changing the original or development settings invalidates a mismatched preview. Larger images and other formats open on demand.

An inactive Retouch card with its default settings can show **Skin detection on demand**. Select the card, change an adjustment, or click **Edit Skin Mask** to run the detector. The brush opens automatically when its mask is ready. Press **Esc** to cancel while waiting.

Allow Film Simulation and Retouch to finish before judging grain or masking. If you pause Film with a scan already visible, it keeps that scan until you resume live preview. A crop, color sample, mask stroke or level drag can temporarily delay the next resolution change. At Fit the Viewer can keep the full frame ready for another look, releasing it under memory pressure.

Keep the full original linked or packed. At high magnification a large photo may need a full decode and another film scan. A smaller image can show different grain, histogram extremes or metering. **Export** always uses full development and the effects enabled for rendering, regardless of the current zoom.

### RAW files

New RAW photos use **LibRaw**. In **Raw Developer → Camera & Look**, choose **Custom DCP** or **Custom ICC** to load a compatible camera profile. Apple Silicon also offers **Apple RAW (Core Image)**.

For Sony α7 V Compressed (HQ) RAW, import the original `.ARW` and leave **Camera & Look** on **LibRaw**. The file browser and gallery use the embedded JPEG when available. Editing and full-resolution export use the sensor data and the camera's image area. If an older project uses Apple RAW, select **Use LibRaw for Reader** and also set the Developer's camera input to **LibRaw**.

### JPEG, PNG, TIFF, BMP and WebP

The import dialog accepts `.jpg`, `.jpeg`, `.jpe`, `.jfif`, `.png`, `.tif`, `.tiff`, `.bmp` and `.webp`. Use RGB or grayscale images, optionally with alpha, up to 256 megapixels. Import reads the first image in a file. For a multipage TIFF or animated WebP, export separate stills first if you need every page or frame.

The file browser and Gallery share thumbnails for linked images. If you have already seen a thumbnail in the file browser, the Gallery can display it without decoding the original again. On a new import, visible images are processed first. You can open a photo while the remaining thumbnails load.

The reader applies EXIF orientation and converts the image to scene-linear Rec.709. It uses a supported embedded RGB or grayscale ICC profile when present, then falls back to recognized linear or gamma information for images without a profile. Untagged integer images default to sRGB and untagged floating-point images to linear Rec.709. An unusable embedded profile can block decoding. In that case, convert a copy to sRGB and embed the matching profile before importing.

**Raw Developer** shows the image format and color information in place of camera controls. The image skips RAW decoding and camera calibration, including any DCP or camera ICC settings pasted from another photo. **Look → Custom 3D LUT** still accepts a `.cube` file. Match **LUT Space** to the table’s encoding, **sRGB** or **Linear Rec.709**.

Under **White Balance**, **As Shot** preserves the colors already in the file. **Auto** estimates a correction. Use the eyedropper on a visible, well-exposed neutral patch for **Neutral Sample**. **Custom** adjusts the existing balance relative to 5500 K and zero tint. Those values give no correction and do not indicate the camera’s original lighting.

### Exposure and preview

In **Raw Developer → Auto Exposure**, **Exposure** adds manual compensation to the meter reading. Click **−1/3** or **+1/3** below the value to change it by one third of a stop, or **0** to clear manual compensation. The range is −12 to +12 EV. The buttons work in the card and the compositor node. They leave the selected meter and its reading unchanged. A linked or driven input is controlled by its source.

With **As Shot** on, automatic metering is off and the **Meter** menu stays visible but grayed out. Turn off **As Shot** to start in **Spot** mode. Use **Pick Area** to place the spot, or select **Global** to meter the whole frame. Fully transparent pixels are excluded from metering.

In the Photo Workspace image viewer, press **N**, open **Editor**, and choose **Black**, **Dark Gray** or **Light Gray** under **Canvas Background**. Black is the default. The choice follows the workspace when switching photos and is saved with the project.

New Photo Workspaces start with **Overlays → Guides → Grid** off. Turn it on there to save a different choice with the project.

### Smart Exposure

In **Raw Developer → Auto Exposure**, click **Smart Exposure** directly, even with **As Shot** on. The meter shows the reason for its decision and the exposure offset. **Exposure** remains a separate adjustment. Set it to 0 EV to see the meter alone. Choose a different meter or turn **As Shot** back on to leave Smart mode.

Smart measures up to 96 regions of the developed image. Detail, local contrast and color help identify important areas, including subjects away from the center. The offline portrait models give more weight to confirmed faces. Groups are metered together. A bright area in any color channel can reduce the lift, while tiny reflections have little effect. The meter also accounts for bright, low-contrast scenes and dark scenes with a few lights. If face detection is unavailable, the matrix meter still works.

The result is one exposure adjustment in stops across the frame. It cannot restore detail lost in the original capture. A backlit face can still require a tradeoff with bright surroundings. Film, grading and display settings downstream can also change the final brightness. Analysis runs in the background while editing. The full-resolution export measures the developed original again, so small faces and highlights can change the reading slightly. For a closer check, zoom to **1:1**.

## Transform

Choose **Add Scene Effect → Transform**. This is the former **Crop & Perspective** node. Existing projects keep their saved framing and guides. Place it near the end of the stack to frame the finished image.

**90° CCW** and **90° CW** rotate the current view counterclockwise and clockwise. **Flip Horizontal** mirrors left to right and **Flip Vertical** mirrors top to bottom. The crop and perspective guides follow the image. A quarter turn swaps width and height and exchanges the vertical and horizontal guide directions. A turn or flip on its own copies pixels without interpolation. When combined with crop, straightening or perspective, Transform applies the geometry in one sampling step.

| Control | Use |
| --- | --- |
| **Edit Crop Frame** | Drag a corner to resize or drag inside to move. Choose **Free**, **Original**, 1:1, 5:4, 4:3, 3:2, 16:9 or 2.39:1. The arrow beside the ratio swaps width and height. |
| **Rotation** and **Fit** | Straighten the image and fit the largest frame of the selected ratio. In the crop editor, use `[` and `]` for 1° steps, or hold Shift for 0.1°. |
| **Vertical**, **Horizontal**, **Both** | Choose the direction for your next edit or detection. The status above the buttons shows the correction currently applied. |
| **Edit Guides** | In **Vertical**, place the two cyan guides along upright edges, such as doorposts. In **Horizontal**, align the two amber guides with level edges, such as shelves. **Both** uses all four sides. Drag the endpoints on the oriented image. |
| **Auto Detect** | Look for two distinct, well-supported lines in each requested direction. If the scene only has reliable uprights, select **Vertical**. When the evidence is weak or the proposed warp is extreme, the current adjustment stays in place. |

Press **Enter** to apply or **Esc** to discard the current drag session. Each application replaces the node’s previous perspective correction. Choose **Both** to straighten both directions together. **Disable Perspective** keeps the crop controls available.

## Film and compositor effects

**Film Simulation** uses the bundled Spektrafilm engine. Choose a film and print stock, adjust the look, then open **Presets → Save Current as Preset** and give it a name. On any Film Simulation node, click the name in **Presets** to apply the look. The pencil renames an entry and the × deletes it from the library. Applying a look keeps the destination node's Live Preview setting. Projects retain the applied settings even if you later delete the preset.

Turn on **Live Preview** to see changes to Film Simulation. A new Film card starts paused. Pausing keeps the last completed scan if one exists. The Viewer header shows **Applying Film** for the first scan and **Updating Film** when a previous result is still visible.

At Fit, selecting another stock or changing exposure can show a draft of your latest settings. Software Vulkan can interrupt an outdated scan. Metal and hardware Vulkan keep the current renderer ready for the next scan. **Film draft · Refining** means a temporary image is on screen. Check color and framing now, then judge grain and fine detail at **1:1** when the scan finishes. The draft uses a long edge of up to 640 px. It never goes into saved projects or exports. The renderer stays ready for about 25 seconds after your last adjustment.

Presets are shared across projects and Blender versions for the current OS user. For backup or transfer to another computer, copy the **Spektrafilm Lite** folder. On macOS it is in `~/Library/Application Support/Blender/RAW Photo Editor/`. On Windows it is in `%APPDATA%\Blender Foundation\Blender\RAW Photo Editor\`.

**Presets** stores your own complete looks. Adjust a node and choose **Save Current as Preset**; apply, rename or delete saved looks in this menu. The four creative looks bundled in beta.5 have been removed. Personal copies with the same names remain in your library, and older projects retain their saved settings.

Click **Film** or **Print** to open a menu grouped into brand columns. The node includes 64 films and 14 print materials. Film choices are further grouped as color negative, slide, black-and-white negative or black-and-white reversal. The current material has a checkmark. Print offers the materials supported by the selected film.

**Grain** uses the Production model for both live renders and export. Adjust **Amount**, **Saturation** and **Particle Area** directly. The built-in calibration accounts for the layer order of each film. **Diffusion** is the former Camera Diffusion control.

**Opening older looks.** The node keeps its original Blender type and preset folder. Saved Preview and Grain Synthesis choices now render with Production. Scanner corrections, glare and sharpening are disabled, including when loading older presets. These changes and the updated color grain calculations can affect the look of existing projects. Turn on Live Preview to replace a paused scan. To use a film's recalculated particle sizes in place of old manually stored values, select **Film Defaults** on a duplicate and compare.

Changing **Film** keeps the Grain, Halation and Diffusion switches and the selected filter. The new film supplies its recommended Print or direct reversal scan, development calibration and remaining effect parameters, including grain particle area and halation strength. Click the reset icon beside **Film Defaults** to restore the complete recommendation, including the switches and modes. Applying a personal preset recalls the complete saved look. Live Preview and upstream RAW adjustments are preserved in each case.

All spectral curves, development data and print calibration ship in the offline engine. DIR is managed internally by the film model. The first 56 color film and 12 color print indices remain unchanged. The eight black-and-white films use single-channel silver density; seven negative stocks can print onto Kodak 2302 or Ilford Multigrade RC Deluxe grade 2. Tri-X Reversal 7266 defaults to a direct scan. Tri-X 400 / D-76 and Ilford grade 2 are experimental source profiles; the Ilford material represents normalized black-and-white printing at fixed grade 2. Sources, licenses and model limits are in the bundled [stock changelog](../blender_raw/vendor/spektrafilm/CHANGELOG.txt).

The film controls also include **RGB to Raw** (Hanatos 2026, Hanatos 2025 or Mallett 2019), **Film Format** (Standard 8 through IMAX 70) and **Film Push / Pull Stops** (−2 to +2). Format determines the physical scale of grain and optical effects; it keeps the image dimensions unchanged. Push/pull adjusts the film processing model. New film recommendations start at Hanatos 2026, Standard 35 and zero stops. Personal presets and old projects retain their saved choices.

### Opening projects with Spektrafilm OFX

Version 1.3 runs without a system OpenFX plugin. It bypasses old Spektrafilm OFX nodes in editable compositor groups when a file opens. Previous settings and links stay in the project. An old effect card may still appear in the stack. Leave the missing node muted so its input passes through. Inspect any linked, read-only groups in their source files.

**Keep a copy of the original before saving.** To reproduce its exact look, open the original in [1.2.1](https://github.com/shawnyhu/RAW-Photo-Editor/releases/tag/v1.2.1) with the same external plugin and settings. If you saved a bypassed copy, unmute the old node in 1.2.1. To migrate, add **Film Simulation** at the same stage, rebuild the look and compare a test export. OFX presets, plugin-specific controls and LUT export have no automatic conversion.

### Other effects

Choose **Add Scene Effect → Add Photo Workflow** to set up the current photo in one step. It puts six stages at the top of the stack in this order.

**Raw Reader → Raw Developer → Retouch → Transform → Film Simulation → Auto Level**

Only missing cards are added, using the same defaults as adding them individually. Renamed and disabled cards count. Existing settings, preview and export switches, and the active card are preserved. If you already have several cards of one type, they stay together in their original order. Other effects, including **Custom Compositor**, follow the six stages in their previous relative order. The command leaves an already complete and ordered stack alone.

Adding effects or changing their order can change the look of the photo. Use **Undo** once to restore the previous stack. If Film Simulation is missing and its renderer is unavailable, the stack stays unchanged. You can still add the other cards individually.

Open **Add Scene Effect → System Effects → Adjust** for Blender’s **Brightness/Contrast**, **Color Balance**, **Color Correction**, **Exposure**, **Gamma**, **Hue Correct**, **Hue/Saturation/Value**, **RGB Curves** and **Tonemap** cards. **System Effects** also lists available asset categories such as **Camera & Lens Effects**, **Creative** and **Utilities**. The categories depend on your asset libraries.

Choose **Custom Compositor** for masks, blends and additional image inputs. It provides one entry for editable groups without listing local non-asset groups again under **Unassigned**. The groups remain in your project. Blender’s regular scene menu keeps its own entries outside the photo workspace.

## Copy, save and export

Right-click a source thumbnail and choose **Copy Adjustments**. Select the destination photos and choose **Paste Adjustments**. Each destination keeps its own original, even across file formats. One Undo restores the batch. To reconnect a missing file, select a single linked photo, right-click it and choose **Locate Original**.

The export dialog applies its format, quality and channel settings to the selection. **Follow Scene** uses each photo’s view settings. Export uses the full-resolution development and the enabled render stack. To preserve transparency, choose a format that supports alpha and select **RGBA**.

If a full-size Film scan has finished, the standard workflow can use it again during export in the same session. The exporter verifies the input pixels, settings and scan file first. You can still change Auto Level, the output format or the color transform after Film. The exporter applies those settings to the linear result. You can export immediately at any zoom. If the scan is missing or no longer matches, Film runs automatically. Drafts, detail tiles and screen captures are excluded.

During a background export you can continue editing and switching photos. The export uses the settings captured when you started it. **Cancel Export** requests a stop and returns control to you. While **Cancelling export** is visible, the editor is waiting for the worker to release its files. Completed outputs stay on disk.

When exporting to the originals’ folder, Photo Gallery reserves the filenames of known originals, including unselected photos. For example, if the Gallery contains `chart.dng` and `chart.jpg`, exporting the DNG to JPEG there with **Batch Rename** off uses `chart-2.jpg` if available. **Overwrite Existing Files** still allows replacing other output files.

**On Windows**, open **Film Simulation → Devices** beside **Presets**. Check the first line for the Vulkan adapter selected by Film. The renderer prefers a compatible discrete GPU. A software adapter such as llvmpipe means Film is running on the CPU. Blender can use a different device for its display or compositor. The scene compositor can switch to CPU when the preview’s longest side exceeds 8192 pixels or Blender detects a software display. Film still chooses its own device.

Film selects a Vulkan tile size automatically. When the driver supports it, workers can save up to 16 MiB of pipeline data plus a small header in `%LOCALAPPDATA%\RAW Photo Editor\Vulkan`. This file contains no photo pixels. The renderer can rebuild it after a driver change or if you delete it while the editor is closed.

The panel reports device selection. To see activity during a render, check the GPU engine for Blender and its worker in Windows Task Manager. RAW decoding, portrait inference and full-precision background compositing perform CPU work even when Film is accelerated. If the expected GPU is missing, check its Vulkan driver and restart Blender after updating the driver.

**On Apple Silicon**, open Blender normally. Film Simulation checks the image size against the Metal device's recommended memory budget for each frame. Large images can use shared buffers and submit work in smaller batches. Portrait exports with a skin mask and Production grain also take memory already in use into account. If a regular render runs out of GPU memory, the renderer can retry it once with these settings. It keeps the full dimensions, film, grain and precision. This is automatic, including in batches of mixed sizes. You can retire the optional beta launcher. Very large photos can still exceed the device's limits.

**Low Memory Export** separately limits Blender worker threads to two. In compatible scenes that use an independent RAW Reader, it also skips the unused 3D pass. Other scenes keep their normal rendering path. It preserves dimensions, precision, effects and encoding settings. Allow extra time for large batches.

To protect a long batch, enable **Keep Recovery Snapshot** when starting the export. This saves a local project copy under `RawPhotoEditorExports` in Blender's user data directory. It can contain embedded originals and other private data. Allow space for the copy. Projects with active custom **File Output** nodes need a normal export because those nodes write separate files outside the batch.

After an interruption or failure, open **Photo Gallery → Resume Export** in the same Blender and extension versions. The worker uses the original settings and folder. Keep linked originals, profiles and LUTs available and unchanged. The worker skips completed entries and protects any existing destination, even if the first run allowed overwriting. Check the saved files if a name was already occupied. To use edited settings, start a new export.

Successful completion removes the snapshot. **Discard Snapshot** removes the recovery copy and its progress records without deleting the original photos or exported files.

Before updating Blender or the extension, finish any pending exports with the versions that created the snapshots. This includes snapshots created in 1.3.0-beta.4. To recover one later, reinstall the matching versions first.

After a partial export, use **Select Failed Exports** below the Gallery status to replace the current selection with visible photos that reported errors. Clear filters first if you want every failed photo. This button only changes the selection. Fix missing originals or output settings, check **Overwrite Existing Files**, then use **Export** again. Undo restores the previous selection. A metadata warning on a saved photo, an unfinished item at cancellation and photos from a different project are excluded.

For a series with the same frame, resolution and Lite recipe, the background export worker can reuse a renderer. Changing any of those settings starts a fresh renderer. Every photo is developed independently and temporary GPU buffers are released after each render. A photo without an active Lite effect or a failed export ends reuse.

Keep linked originals available or enable **Embed Originals** when portability matters. **Pack Cache Images** controls whether decoded previews travel inside the project. To revisit the previous single-tree format used in 0.18.x and earlier, use its matching historical release.

## Auto Level

Choose **Add Scene Effect → Auto Level**. Place it after the effects whose contrast you want to adjust. **Auto** starts enabled and finds one black point and one white point across the visible RGB values entering this card. It stretches that range linearly to 0–1. The three intermediate points are evenly spaced in Auto. Earlier effects change the measurement. Later effects leave it unchanged.

The card shows the **input histogram**. Choose **RGB** to overlay the three channels, or **Red**, **Green** or **Blue** to inspect one channel. This choice only changes the display. **All three channels share the same five levels.** The histogram updates automatically after upstream processing finishes, including when you reopen a project.

The fixed marks at the top indicate the output levels. Each line connects a mark to its current input handle at the bottom. A vertical line means that level is unchanged. Drag a handle, hold **Shift** for fine control or press **Esc** to cancel the drag. Click a number below the graph to enter an exact value.

**Black**, **Shadows**, **Midtones**, **Highlights** and **White** map to **0%, 25%, 50%, 75% and 100%** output, with straight lines between them. For example, setting Midtones to 0.4 maps an input of 0.4 to 0.5. The inner points stay between their neighbors. Moving either endpoint scales the three inner positions with it. Moving **Midtones** keeps Shadows at the same fraction between Black and Midtones and Highlights at the same fraction between Midtones and White. Moving **Shadows** or **Highlights** changes only that handle. Dragging and numeric entry follow the same rules.

Turning **Auto** off freezes the current preview levels. Editing a value also switches to manual control. Manual levels stay fixed when you change preview resolution, copy the card or export. Turn **Auto** back on to measure each photo independently. Auto recalculates from the full-resolution input on export, so small highlights or dark details missing from a reduced preview can shift the endpoints.

The histogram uses linear RGB in the project’s working color space. Its square-root height scale makes sparse tails easier to see. Auto limits the endpoints to 0–1 without trimming percentiles. Transparent pixels are excluded, alpha is preserved and Auto passes through an input with no usable range. For HDR images, you can enter a negative black point or a white point above one. Values outside the manual endpoints clip to black or white.

## Retouch

Choose **Add Scene Effect → Retouch**. Set white balance and exposure first, and add any film grain after Retouch. Open **Settings** and choose **Natural Retouch** for a gentle starting point. The button sets **Skin Smoothing** to 8%, **Keep Texture** to 98%, **Blemishes** to 10%, **Fine Lines** to 4%, **Even Skin Tone** to 8% and **Dark Circles** to 10% in automatic modes. **Whitening** starts at 0% with the Natural tint. This keeps the original complexion as a starting point. Existing projects keep their slider values. Applying the preset leaves the mask intact. To start from scratch, use the reset arrow. Correction strengths start at zero.

With Compositor overlays enabled, the bar above **Retouch** shows the same status as the bottom of **Settings**. Yellow means queued, blue means detecting skin, green means detection finished and red indicates an error. A green bar can report no skin or no face. Gray indicates an idle node, a missing input, a pending RAW preview or **Color Range**. Right-click the node and open **Preview Status** for the full message. Changing sliders reuses the mask, so the status can stay green while Blender updates the image. Downstream **Film Simulation** has its own **Live Preview** switch and status.

**Face & Body** selects exposed skin. **Face Only** limits the selection to confirmed faces. The bundled [YuNet and MediaPipe models](../blender_raw/vendor/portrait/NOTICE.md) run offline. They locate faces, separate skin from hair and clothing, and use facial landmarks to protect eyes, eyebrows, lips and nostrils. While detection is pending the image passes through. If no skin is found, the selection starts empty. You can still add skin by hand. **Color Range** selects warm colors without face detection or eye correction. Retouch cards saved by beta.1 open in that mode and keep their original graph until you edit them.

| Control | What to look for at 100% zoom |
| --- | --- |
| **Skin Smoothing** | Reduces uneven shading between fine surface texture and the larger shapes of the face. |
| **Keep Texture** | Raise it to retain the original fine luminance detail during smoothing. Lower it to soften pores and noise. |
| **Blemishes** | Reduces isolated changes in color and contrast using neighboring skin. Check freckles, moles and facial hair. |
| **Fine Lines** | Softens narrow shadow lines. Start low to preserve expression. |
| **Even Skin Tone** | Reduces local color differences while preserving luminance. |
| **Dark Circles** | Uses the area below each lower eyelid to soften shadows and correct color relative to nearby skin. Available in both automatic modes. |
| **Whitening** | Brightens midtones, limits the lift near highlights and balances uneven color. It includes a mild under-eye correction in automatic modes, even with **Dark Circles** at zero. |
| **Whitening Tint** | Choose Natural, Rosy, Cool or Warm. The tint follows the Whitening strength and has no effect at zero. |

Detection can miss small, occluded or strongly side-lit faces and pick up parts of the background. **Face & Body** can find skin even when no face is confirmed. Landmark protection and eye correction require a confirmed face. The blemish and line controls use local contrast and color, so check skin details you want to keep. To check the final selection in a custom graph, connect **Skin Mask** to a Viewer. Connect a grayscale image to **Mask** to limit all corrections, including hand additions. Black excludes an area, white preserves the selection and gray reduces its strength.

### Edit Skin Mask

In **Face & Body** or **Face Only**, choose **Edit Skin Mask** in the card or on the node. If detection is still pending, the editor opens when the mask is ready. The editor shows the image entering Retouch with a colored overlay. It uses a simple sRGB display for inspection. Downstream effects and a separate **Mask** input stay out of this view.

- **Inspect** with **Overlay**, **B&W** or **Photo**. Press `M` to cycle views, hold Space to check the input and press `H` to hide the guides. **Color** cycles between cyan, red and green. Overlay opacity only affects the display.
- **Choose faces** by clicking a numbered face on the photo. Click a thumbnail or double-click a face to zoom. Left and Right move between faces, the mouse wheel zooms around the pointer and the middle button pans. Press Home to fit the image.
- **Adjust coverage** with the chosen face’s strength. Shift-click any face to switch it on or off. **Only this face** turns off other automatic regions. **All faces** enables all detected faces. **Body skin** controls remaining automatic skin together, including hands and necks. A face selection follows its outline. It cannot assign a body to a particular face.
- **Paint** with **Add** (`B`), **Erase** (`E`) or **Restore** (`R`). Restore returns to the automatic selection with the current face weights. Pick a face (`F`) to confine strokes to its outline. Choose **Whole photo** to paint anywhere, including missed skin. Whole-photo additions remain independent of face switches. **Start blank** clears selections and strokes so you can paint from scratch.
- Adjust brush radius with `[` and `]`. Strength controls the effect of one stroke. Lower hardness makes a softer edge. Hold Alt to temporarily reverse Add and Erase. Undo and Redo work inside the editor with Ctrl+Z and Ctrl+Shift+Z or the corresponding Command shortcuts on Mac.
- **Apply** or Enter commits the session. Esc cancels it. **Reset** inside the editor or the small arrow beside **Edit Skin Mask** clears mask edits and keeps the retouch strengths. The main effect reset clears both.

Strokes are saved in the project in normalized image coordinates and replayed at export resolution. The editor displays a mask up to 2048 pixels on its long side. A new detection matches faces by location. If a target is missing, its local strokes are skipped. Recheck the selection after cropping or rotating upstream. Duplicating the effect on the same photo retains an independent copy. Gallery **Paste Adjustments** starts with a fresh mask for the destination photo.

Adjusting sliders or switching between the two automatic areas reuses the detection result. Changing upstream pixels, pasting onto another photo or exporting from the original causes a new analysis. The detector uses a working image up to 2048 pixels on its long side. Texture and color corrections run at the current image resolution. For a final check choose **Full**. Preview and export may differ with reduced previews. The monitor and camera switches remain independent.
