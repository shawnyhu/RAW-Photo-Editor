# Photo workspace guide

## Originals and adjustments

Choose **Open Photo Workspace** and import originals into **Photo Gallery**. Selecting a thumbnail activates that photograph’s scene. The default stack contains **Raw Reader** and **Raw Developer**. Click **Compositor** beneath the effect list to inspect the selected effect’s node group.

New photos use LibRaw. Choose **Custom DCP** to load your own camera profile. Apple Silicon also offers **Apple RAW (Core Image)**. Use the Developer’s camera input, white balance and metering controls for each photo. **Proxy**, **Half** and **Full** set the interactive preview resolution.

For Sony α7 V Compressed (HQ) RAW, import the original `.ARW` and leave **Camera & Look** on **LibRaw**. The file browser and gallery use the embedded JPEG when available. Editing and full-resolution export use the sensor data and the camera's image area. If an older project uses Apple RAW, select **Use LibRaw for Reader** and also set the Developer's camera input to **LibRaw**.

In **Raw Developer**, **Camera & Look** selects the camera input and look. **White Balance** includes the picker, temperature and tint. Under **Auto Exposure**, **Exposure** applies manual compensation in stops. With **As Shot** on, the recorded exposure is used and the **Meter** menu stays visible but grayed out. Turn off **As Shot** to enable **Meter** and start in **Spot** mode. Use **Pick Area** to place the spot, or select **Global** to meter the whole frame.

In the Photo Workspace image viewer, press **N**, open **Editor**, and choose **Black**, **Dark Gray** or **Light Gray** under **Canvas Background**. Black is the default. The choice follows the workspace when switching photos and is saved with the project.

New Photo Workspaces start with **Overlays → Guides → Grid** off. Turn it on there to save a different choice with the project.

### Smart Exposure

In **Raw Developer → Auto Exposure**, click **Smart Exposure** directly, even with **As Shot** on. The meter shows the reason for its decision and the exposure offset. **Exposure** remains a separate adjustment. Set it to 0 EV to see the meter alone. Choose a different meter or turn **As Shot** back on to leave Smart mode.

Smart measures up to 96 regions of the developed RAW. Detail, local contrast and color help identify important areas, including subjects away from the center. The offline portrait models give more weight to confirmed faces. Groups are metered together. A bright area in any color channel can reduce the lift, while tiny reflections have little effect. The meter also accounts for bright, low-contrast scenes and dark scenes with a few lights. If face detection is unavailable, the matrix meter still works.

The result is one exposure adjustment in stops across the frame. It cannot restore detail lost in the original capture. A backlit face can still require a tradeoff with bright surroundings. Film, grading and display settings downstream can also change the final brightness. Analysis runs in the background while editing. The full-resolution export measures the developed original again, so small faces and highlights can change the reading slightly. For a closer check, select **Full**.

## Crop and perspective

Add **Crop & Perspective** near the end of the effect stack to frame the finished image.

| Control | Use |
| --- | --- |
| **Edit Crop Frame** | Drag a corner to resize or drag inside to move. Choose **Free**, **Original**, 1:1, 5:4, 4:3, 3:2, 16:9 or 2.39:1. The arrow beside the ratio swaps width and height. |
| **Rotation** and **Fit** | Straighten the image and fit the largest frame of the selected ratio. In the crop editor, use `[` and `]` for 1° steps, or hold Shift for 0.1°. |
| **Vertical**, **Horizontal**, **Both** | Choose the direction for your next edit or detection. The status above the buttons shows the correction currently applied. |
| **Edit Guides** | In **Vertical**, place the two cyan guides along upright edges, such as doorposts. In **Horizontal**, align the two amber guides with level edges, such as shelves. **Both** uses all four sides. Drag the endpoints on the original image. |
| **Auto Detect** | Look for two distinct, well-supported lines in each requested direction. If the scene only has reliable uprights, select **Vertical**. When the evidence is weak or the proposed warp is extreme, the current adjustment stays in place. |

Press **Enter** to apply or **Esc** to discard the current drag session. Each application replaces the node’s previous perspective correction. Choose **Both** to straighten both directions together. **Disable Perspective** keeps the crop controls available.

## Film and compositor effects

**Spektrafilm Lite** uses the bundled film engine. Choose a film and print stock, adjust the look, then open **Presets → Save Current as Preset** and give it a name. On any Lite node, click the name in **Presets** to apply the look. The pencil renames an entry and the × deletes it from the library. Applying a look keeps the destination node's Live Preview setting. Projects retain the applied settings even if you later delete the preset.

With **Live Preview** on, Lite can keep its renderer ready for the next change. Rapid adjustments can temporarily use a 640 px long edge. About 350 ms after edits stop, Lite queues a fresh render at your selected preview resolution. Rendering time depends on the device and effect stack. Saving and exporting exclude temporary drafts. The preview worker closes after about 25 seconds of inactivity.

Presets are shared across projects and Blender versions for the current OS user. For backup or transfer to another computer, copy the **Spektrafilm Lite** folder. On macOS it is in `~/Library/Application Support/Blender/RAW Photo Editor/`. On Windows it is in `%APPDATA%\Blender Foundation\Blender\RAW Photo Editor\`.

**Presets** stores your own complete looks. Adjust a node and choose **Save Current as Preset**; apply, rename or delete saved looks in this menu. The four creative looks bundled in beta.5 have been removed. Personal copies with the same names remain in your library, and older projects retain their saved settings.

Click **Film** or **Print** to open a menu grouped into brand columns. Lite includes 64 films and 14 print materials. Film choices are further grouped as color negative, slide, black-and-white negative or black-and-white reversal. The current material has a checkmark. Print offers the materials supported by the selected film.

Changing **Film** keeps the Grain, Halation, Camera Diffusion and Scanner switches as you set them. It also keeps the Grain Model and diffusion filter, even when their effects are off. The new film supplies its recommended Print or direct reversal scan, development calibration and remaining effect parameters, including grain particle area and halation strength. Click the reset icon beside **Film Defaults** to restore the complete recommendation, including the switches and modes. Applying a personal preset recalls the complete saved look. Live Preview and upstream RAW adjustments are preserved in each case.

All spectral curves, development data and print calibration ship in the offline engine. DIR is managed internally by the film model. The first 56 color film and 12 color print indices remain unchanged. The eight black-and-white films use single-channel silver density; seven negative stocks can print onto Kodak 2302 or Ilford Multigrade RC Deluxe grade 2. Tri-X Reversal 7266 defaults to a direct scan. Tri-X 400 / D-76 and Ilford grade 2 are experimental source profiles; the Ilford material represents normalized black-and-white printing at fixed grade 2. Sources, licenses and model limits are in the bundled [stock changelog](../blender_raw/vendor/spektrafilm/CHANGELOG.txt).

The film controls also include **RGB to Raw** (Hanatos 2026, Hanatos 2025 or Mallett 2019), **Film Format** (Standard 8 through IMAX 70) and **Film Push / Pull Stops** (−2 to +2). Format determines the physical scale of grain and optical effects; it keeps the image dimensions unchanged. Push/pull adjusts the film processing model. New film recommendations start at Hanatos 2026, Standard 35 and zero stops. Personal presets and old projects retain their saved choices.

### Opening projects with Spektrafilm OFX

Version 1.3 runs without a system OpenFX plugin. It bypasses old Spektrafilm OFX nodes in editable compositor groups when a file opens. Previous settings and links stay in the project. An old effect card may still appear in the stack. Leave the missing node muted so its input passes through. Inspect any linked, read-only groups in their source files.

**Keep a copy of the original before saving.** To reproduce its exact look, open the original in [1.2.1](https://github.com/shawnyhu/RAW-Photo-Editor/releases/tag/v1.2.1) with the same external plugin and settings. If you saved a bypassed copy, unmute the old node in 1.2.1. To move to Lite, add **Spektrafilm Lite** at the same stage, rebuild the look and compare a test export. OFX presets, plugin-specific controls and LUT export have no automatic conversion.

### Other effects

Open **Add Scene Effect → Adjust** to add a card for **Brightness/Contrast**, **Color Balance**, **Color Correction**, **Exposure**, **Gamma**, **Hue Correct**, **Hue/Saturation/Value**, **RGB Curves** or **Tonemap**. Edit it in the effect stack.

Add **Custom Compositor** for masks, blends and additional image inputs. Effects can be reordered and enabled separately for preview and export. Each photo keeps its own display settings.

## Copy, save and export

Right-click a source thumbnail and choose **Copy Adjustments**. Select the destination photos and choose **Paste Adjustments**. Each destination keeps its original. One Undo restores the batch.

The export dialog applies its format, quality and channel settings to the selection. **Follow Scene** uses each photo’s view settings. Export workers decode full-resolution originals independently of preview caches.

**Low Memory Export** limits Blender worker threads to two. In compatible scenes that use an independent RAW Reader, it also skips the unused 3D pass. Other scenes keep their normal rendering path. It preserves dimensions, precision, effects and encoding settings. Allow extra time for large batches.

To protect a long batch, enable **Keep Recovery Snapshot** when starting the export. This saves a local project copy under `RawPhotoEditorExports` in Blender's user data directory. It can contain embedded originals and other private data. Allow space for the copy. Projects with active custom **File Output** nodes need a normal export because those nodes write separate files outside the batch.

After an interruption or failure, open **Photo Gallery → Resume Export** in the same Blender and extension versions. The worker uses the original settings and folder. Keep linked originals, profiles and LUTs available and unchanged. The worker skips completed entries and protects any existing destination, even if the first run allowed overwriting. Check the saved files if a name was already occupied. To use edited settings, start a new export.

Successful completion removes the snapshot. **Discard Snapshot** removes the recovery copy and its progress records without deleting the original photos or exported files.

Before updating Blender or the extension, finish any pending exports with the versions that created the snapshots. This includes snapshots created in 1.3.0-beta.4. To recover one later, reinstall the matching versions first.

After a partial export, use **Select Failed Exports** below the Gallery status to replace the current selection with visible photos that reported errors. Clear filters first if you want every failed photo. This button only changes the selection. Fix missing originals or output settings, check **Overwrite Existing Files**, then use **Export** again. Undo restores the previous selection. A metadata warning on a saved photo, an unfinished item at cancellation and photos from a different project are excluded.

For a series with the same frame, resolution and Lite recipe, the background export worker can reuse a renderer. Changing any of those settings starts a fresh renderer. Every photo is developed independently and temporary GPU buffers are released after each render. A photo without an active Lite effect or a failed export ends reuse.

Keep linked originals available or enable **Embed Originals** when portability matters. **Pack Cache Images** controls whether decoded previews travel inside the project. To revisit the previous single-tree format used in 0.18.x and earlier, use its matching historical release.

## Auto Level

Choose **Add Scene Effect → Auto Level**, directly below **Custom Compositor**. The switch starts enabled. It finds a common RGB black and white point from the whole image arriving at this card, then maps that range to 0–1. Put it after the effects whose result you want to stretch. Changing earlier effects recalculates the range. Later effects do not affect its measurement. Copying an enabled Auto Level card to another photo adapts to that photo automatically.

Automatic endpoints are constrained to the visible 0–1 range. Negative film/grain values cannot lift black; values above one cannot pull white down. This is a shared-channel contrast stretch with no percentile tail trimming. Existing beta.7 cards upgrade when the project opens. Manual endpoints can still use negative values or values above one for intentional HDR normalization or lifted blacks.

The card shows the **input histogram above the output histogram**, with black/white markers on the input. Choose **Edit Histogram** to drag either marker. Dragging turns Auto off and preserves the other endpoint. **Done** or Enter accepts the edit; Esc cancels it. In Manual, the Black Point and White Point fields also accept precise values. Turn Auto back on to resume automatic adjustment.

The horizontal scale is linear RGB in the project's working color space. Auto scopes use 0–1, with out-of-range values counted at the display edges; manual endpoints may expand the axis. Histogram heights use a square-root display so sparse tails remain visible. Scopes show the current preview input; exports recompute Auto from their full-resolution input, so isolated extrema lost in a reduced preview can change the final endpoints. Manual endpoints remain fixed at every resolution. Alpha stays unchanged, transparent pixels are excluded from the range, and inputs with no usable visible RGB range pass through in Auto. Values beyond manually selected endpoints clip to black or white.

## Retouch

Choose **Add Scene Effect → Retouch** below **Auto Level**. Set white balance and exposure first, and add any film grain after Retouch. Open **Settings** and choose **Natural Retouch** for a gentle starting point. The button sets **Skin Smoothing** to 8%, **Keep Texture** to 98%, **Blemishes** to 10%, **Fine Lines** to 4%, **Even Skin Tone** to 8% and **Dark Circles** to 10% in automatic modes. **Whitening** starts at 0% with the Natural tint. This keeps the original complexion as a starting point. Existing projects keep their slider values. Applying the preset leaves the mask intact. To start from scratch, use the reset arrow. Correction strengths start at zero.

With Compositor overlays enabled, the bar above **Retouch** shows the same status as the bottom of **Settings**. Yellow means queued, blue means detecting skin, green means detection finished and red indicates an error. A green bar can report no skin or no face. Gray indicates an idle node, a missing input, a pending RAW preview or **Color Range**. Right-click the node and open **Preview Status** for the full message. Changing sliders reuses the mask, so the status can stay green while Blender updates the image. Downstream **Spektrafilm** has its own **Live Preview** switch and status.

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

After detection finishes in **Face & Body** or **Face Only**, choose **Edit Skin Mask** in the card or on the node. The editor shows the image entering Retouch with a colored overlay. It uses a simple sRGB display for inspection. Downstream effects and a separate **Mask** input stay out of this view.

- **Inspect** with **Overlay**, **B&W** or **Photo**. Press `M` to cycle views, hold Space to check the input and press `H` to hide the guides. **Color** cycles between cyan, red and green. Overlay opacity only affects the display.
- **Choose faces** by clicking a numbered face on the photo. Click a thumbnail or double-click a face to zoom. Left and Right move between faces, the mouse wheel zooms around the pointer and the middle button pans. Press Home to fit the image.
- **Adjust coverage** with the chosen face’s strength. Shift-click any face to switch it on or off. **Only this face** turns off other automatic regions. **All faces** enables all detected faces. **Body skin** controls remaining automatic skin together, including hands and necks. A face selection follows its outline. It cannot assign a body to a particular face.
- **Paint** with **Add** (`B`), **Erase** (`E`) or **Restore** (`R`). Restore returns to the automatic selection with the current face weights. Pick a face (`F`) to confine strokes to its outline. Choose **Whole photo** to paint anywhere, including missed skin. Whole-photo additions remain independent of face switches. **Start blank** clears selections and strokes so you can paint from scratch.
- Adjust brush radius with `[` and `]`. Strength controls the effect of one stroke. Lower hardness makes a softer edge. Hold Alt to temporarily reverse Add and Erase. Undo and Redo work inside the editor with Ctrl+Z and Ctrl+Shift+Z or the corresponding Command shortcuts on Mac.
- **Apply** or Enter commits the session. Esc cancels it. **Reset** inside the editor or the small arrow beside **Edit Skin Mask** clears mask edits and keeps the retouch strengths. The main effect reset clears both.

Strokes are saved in the project in normalized image coordinates and replayed at export resolution. The editor displays a mask up to 2048 pixels on its long side. A new detection matches faces by location. If a target is missing, its local strokes are skipped. Recheck the selection after cropping or rotating upstream. Duplicating the effect on the same photo retains an independent copy. Gallery **Paste Adjustments** starts with a fresh mask for the destination photo.

Adjusting sliders or switching between the two automatic areas reuses the detection result. Changing upstream pixels, pasting onto another photo or exporting from the original causes a new analysis. The detector uses a working image up to 2048 pixels on its long side. Texture and color corrections run at the current image resolution. For a final check choose **Full**. Preview and export may differ with reduced previews. The monitor and camera switches remain independent.
