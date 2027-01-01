# Changelog

## 1.5.1-beta.43 — 2027-01-01

- On Windows, eligible JPEGs can keep the fitted photo on screen until the full Film Simulation result is ready. This skips an intermediate full-size composite. Vulkan can also process fewer overlapping tiles when the device has enough memory.
- On Mac, large previews under memory protection submit the grain and final colour calculations in smaller batches. Zooming back to 1:1 after a slow frame can reuse the scan already in progress.
- The moving bar in the top header now shows the target resolution below it during a full Film scan. Changing the seconds counter no longer triggers redraws of the entire photo during that scan. Narrow views give the node name priority.
- A pan arriving with an older region can still use the waiting renderer. Switching film stocks during a long software Vulkan scan can retire obsolete work earlier.

## 1.5.1-beta.40 — 2027-01-01

- Grain-free Film detail on Mac now reads a little more of the original beyond the soft border. This corrects a small difference at the edge of the preview.
- After a slow frame the progress bar shows current activity as soon as the header can draw again. The photo and node caption still refresh independently.

## 1.5.1-beta.39 — 2027-01-01

- On Mac, zoomed Film detail now lines up the filter input with the full image. This keeps the same pixel positions and physical film size as you pan, including when grain is off. The crop and final renderer are unchanged.
- The progress bar can refresh on consecutive display frames that take 50–100 ms. Longer frames still leave room for input.

## 1.5.1-beta.38 — 2027-01-01

- On Windows, eligible six-effect previews can read the original while Film renders the fitted image. On Mac, the Viewer can show a verified fitted Film scan without loading the same full Reader twice.
- Panning reuses covered areas and skips drawing fully hidden tiles. A matching crop from the full scan can replace early detail with the full image’s automatic levels. The previous detail stays visible during upload. An unavailable crop falls back to the full Viewer.
- The progress bar shares redraws with the editor and leaves time for input after a slow frame. The node label and actual count still update below the bar.

## 1.5.1-beta.36 — 2027-01-01

- The moving progress bar follows the top edge of the Viewer. It can refresh separately from the photograph. The active node, tile count and elapsed seconds stay directly below it. With a hidden or bottom header the complete indicator stays inside the image area.

## 1.5.1-beta.35 — 2027-01-01

- The progress indicator follows the actual window refresh rate. During zooming and panning it uses existing redraws, and after a slow frame it gives the editor time to handle input. Simultaneous preview jobs share the label below the bar. Waiting jobs no longer hide the active node.
- An in-flight full scan can survive a delayed return from Fit to 1:1. Its photo, controls and current view are revalidated before display.

## 1.5.1-beta.34 — 2027-01-01

- The top left of the photo viewer now shows a live activity bar, the running node or compositor stage, elapsed time and available tile counts. It clears when the preview settles.
- At 1:1, large eligible views request the center first, then expand to the visible area. Panning changes the priority of pending work. The viewer uploads exact portions of a shared scan in short batches to one texture for consistent filtering. Full-frame effects and exports retain their original processing.

## 1.5.1-beta.33 — 2027-01-01

- On supported Macs, the standard six-effect preview can display a finished full-size Film scan without loading the same large JPEG's linear Reader image again during the redraw. This applies after a verified detail tile on compatible photos over 24 MP and up to 33 MP. Disabling Film, changing the graph, saving or rendering restores normal evaluation. Film processing and export quality are unchanged.

## 1.5.1-beta.32 — 2027-01-01

- On a Mac, if the warm renderer has accepted the first detail tile of a compatible large JPEG, it has up to 1.5 extra seconds to show that detail before the full Reader takes over. The UI stays available during this grace period. Unclaimed requests and stopped workers keep the original deadline.

## 1.5.1-beta.31 — 2027-01-01

- On compatible Mac JPEG previews over 24 MP and up to 33 MP, Blender can use the verified Reader dimensions while displaying the completed Film scan. This avoids loading a second full image on the UI thread just to size the canvas. Pixel edits and exports still use the full source.
- A quick return to 1:1 can also reuse a scan that finishes during the brief pause at Fit. A new edit, photo, export or competing render takes priority.

## 1.5.1-beta.30 — 2027-01-01

- Returning to 1:1 within a brief pause at Fit can keep the same large JPEG scan on a Mac. A different photo, a changed source or a new grade discards the previous detail.

## 1.5.1-beta.29 — 2027-01-01

- On Macs, zooming into a compatible JPEG over 24 MP and up to 33 MP can keep the first detailed area in view while Film finishes in the background. The full Reader and Film result then update together, avoiding an intermediate full-size composite.

## 1.5.1-beta.28 — 2027-01-01

- When a large Mac preview cannot fit in memory, the editor can release inactive photo buffers one at a time and recheck available memory. The current view and other open windows stay protected.
- For compatible JPEGs, a settled fitted preview can prepare the original on disk while waiting for enough memory for a full composite. Zooming to actual pixels can then start directly from the prepared file.

## 1.5.1-beta.27 — 2027-01-01

- On Mac, zooming to actual pixels during an unsuccessful background read can now start a normal read immediately. Repeated foreground failures still pause retries.
- Skipping through photos now limits unrequested original previews to eight files and 512 MiB per session. On reaching the limit, the editor waits for normal preview demand before reading more originals.

## 1.5.1-beta.26 — 2027-01-01

- On Apple Silicon, compatible six-card previews can prepare the original in a low-priority Reader process during the first fitted Film scan. The same full-resolution read can serve a later zoom.
- On Macs with enough free cache space, the Reader can exchange full-resolution JPEG and camera RGB data using uncompressed float EXRs. Film and Reader share a 2 GiB session budget. Packing cache images keeps the normal lossless compression.

## 1.5.1-beta.25 — 2027-01-01

- Compatible Film previews can start in a lightweight worker while the Reader is developing the image. The editor keeps the native Film renderer available for the next scan and switches to background Blender when an effect needs a scene snapshot.
- When the fitted preview has been drawn and the original is ready, full-resolution refinement can start sooner. Changing the photo, view or controls keeps the normal checks in place.

## 1.5.1-beta.24 — 2027-01-01

- When you zoom in during a full Film preview, the visible area can appear as soon as the entire scan passes validation. Auto Level still uses the black and white points from the whole photo.
- On a return to a cached mid-sized photo, the editor gives the fitted image a chance to draw before requesting another full composite.

## 1.5.1-beta.23 — 2027-01-01

- The Image Editor can check a composited photo’s dimensions using the native display geometry. This avoids copying a full frame from the GPU just to check its size during zoom, Fit and preview handoff. Ambiguous views still use Blender’s image dimensions.

## 1.5.1-beta.22 — 2027-01-01

- Eligible six-card previews keep the fitted photo visible while Film processes the full decode. Reader and Film switch together after validation, so a photo switch or a zoom can take priority over an intermediate composite.

## 1.5.1-beta.21 — 2027-01-01

- Windows keeps the normal preview queue when Film reports a software or unknown Vulkan adapter. This avoids restarting a busy software renderer on early photo switches. Compatible hardware can still overlap the full Film scan with Reader composition.

## 1.5.1-beta.20 — 2027-01-01

- Zooming while Blender prepares the original-size Reader can now request the visible area from the full Film scan. The Viewer checks the scene, source and settings before displaying the result.
- On Windows software Vulkan, an early switch can cancel the upcoming full scan while keeping the renderer ready for the next photo. The time available to switch includes input preparation.

## 1.5.1-beta.19 — 2027-01-01

- At Fit, eligible six-card photos can start their full-resolution Film scan while Blender is still compositing the original-size Reader. This uses the existing warm renderer and respects memory limits and foreground zoom requests.
- Film histogram samples use the platform's SHA-256 implementation when available, reducing work on the UI thread while keeping the same integrity checks.

## 1.5.1-beta.18 — 2027-01-01

- Returning to a completed photo at Fit can keep its gallery thumbnail. This avoids copying a full-resolution frame back to the CPU when the same edit was already shown. Interrupted switches and changed edits keep the usual checks.

## 1.5.1-beta.17 — 2027-01-01

- Switching back to a photo can reuse more of its decoded image data. Removed previews and scans that no longer fit in memory no longer take up slots in the recent image cache. Memory limits and rendered pixels are unchanged.

## 1.5.1-beta.16 — 2027-01-01

- Switching photos just after 1:1 detail appears can now keep the Film renderer ready for the next photo. A direct preview can stop writing the previous photo after the GPU finishes. Late results are discarded even if you switch back immediately.

## 1.5.1-beta.15 — 2027-01-01

- Going back to Fit, changing an adjustment or starting an export withdraws an unread 1:1 crop request. The full Film scan can finish without writing the unwanted crop.

## 1.5.1-beta.14 — 2027-01-01

- Hide temporary 1:1 detail as soon as a native preview card is disabled, muted or reordered, or the exposure changes during compositing. This fixes a brief flash of the previous grade.
- While waiting for the visible part of the full scan, check for new pixels frequently and spend less time inspecting unchanged nodes.

## 1.5.1-beta.13 — 2027-01-01

- When zooming to 1:1 during a full Film scan, the Viewer can show the area under inspection as soon as Film finishes. This uses the full scan’s grain, spatial effects and automatic black and white points while Blender composites the whole photo. No extra renderer is needed for this path.
- A pan can update the pending area. Switching photos, editing the image or starting an export discards the temporary display.

## 1.5.1-beta.12 — 2026-12-29

- Zooming or panning during a Film scan now starts a separate detail renderer only when the visible region is likely to finish first. The estimate adapts to recent renders on this computer.
- Switching photos before the previous direct scan reaches the device can reuse the warm Film renderer. The Viewer discards the old request.
- Replacing a draft skips loading the previous full-size scan. Retouch masks use their correct color space on first load.

## 1.5.1-beta.11 — 2026-12-29

- Keep a Film renderer and its GPU resources ready between eligible previews. Release it for export, memory pressure and idle timeouts.
- Prioritize the visible region when zooming to 1:1 during a full scan. Only a matching, production-quality tile can cover the viewport while the full Viewer finishes.
- Transfer eligible opaque Film previews as full-precision RGB strips and restore opaque alpha for reuse. Transparent images keep their RGBA path. The uncompressed cache allowance is 2 GiB per session and turns off when packing caches. Eligible thumbnail updates can reuse the verified Fit result without copying the native Viewer.

## 1.5.1-beta.10 — 2026-12-29

- Export can reuse a finished full-size Film scan from the current session. It develops the original, verifies the complete input pixels, recipe, frame, renderer resources and cached file, then runs the remaining effects and output conversion. Drafts and viewport tiles never qualify.
- When zoom and pan arrive together, the Viewer waits briefly for the drawn viewport before choosing its first detail tile. Equivalent in-flight Film requests can share one verified scan.
- Retouch processes the vertical part of its guided filter in strips. The detection models, working resolution and precision stay the same.

## 1.5.1-beta.9 — 2026-12-29

- Film previews can pass exact whole-frame endpoints and a bounded RGB histogram to Auto Level. Opening Levels and zooming into a finished scan can skip another full-image read. New Levels cards also need two fewer whole-frame measurements.
- Film can reuse a verified, unpainted portrait mask in the active preview. Export still evaluates the original full-resolution detector. Retouch skips an unused blur when spot, eye and tone corrections are zero.
- A neutral Developer, inactive Retouch and unchanged Transform can feed an opaque linear RGB decode directly into Film during export. Exposure adjustments, transparent photos and transformed images keep their existing compositor path. Film stocks, sampling and grain settings are unchanged.

## 1.5.1-beta.8 — 2026-12-29

- The Viewer no longer waits for cancelled preview processes to exit. Export cancellation reports its progress while keeping recovery files safe. Export and thumbnail workers run at lower scheduling priority.
- Verify Film and mask files in their worker before handing the result to Blender. The Viewer can reuse a previously displayed six-node Fit for eligible photos above 12 MP until the native frame is ready.
- Film Simulation on Windows adjusts Vulkan tiles to memory availability, avoids redundant diffusion work and can reuse driver pipeline data. Film recipes, grain sampling and full-resolution output settings are unchanged.

## 1.5.1-beta.7 — 2026-12-29

- With Live Preview enabled, changing a film stock or exposure can now show a quick Film preview while the full scan develops. The Viewer header identifies the temporary draft. Software Vulkan can interrupt an outdated scan. Metal and hardware Vulkan reuse the warm renderer across edits.
- Reuse the reduced linear Film input for subsequent draft adjustments. The finished preview and exports still use the complete input and the selected grain settings.
- The photo Viewer can show the last completed edit when revisiting a compatible six-node photo at Fit. The native image takes over automatically.

## 1.5.1-beta.6 — 2026-12-29

- The regular photo Viewer now refines a settled photo to native resolution at Fit when resources allow. Zooming to 1:1 can use the same decode. The independent Quick Cull mode has been removed.
- With the Sample tool in the photo Viewer, press **Up** or **Left** for the previous photo and **Down** or **Right** for the next. The Viewer follows the Gallery filters and preserves compatible pinned focus.
- The active photo has priority over queued work for other photos. Linked RAWs reuse matching cached pixels immediately. As-shot RAW development can share an identical Reader result with verified calibration.

## 1.5.1-beta.5 — 2026-12-29

- Use **Quick Cull** in the photo workspace to review original previews without opening every photo for development. Rate, pick and advance, or pin a reference and hold the mouse on either photo to inspect both previews at the same point.
- The review order stays fixed until you finish. Undo an individual mark during review, keep the original selection with **Done**, or use **Select Picks** to select just the picks from this review.
- The Gallery highlights active filters, reports how many selected photos are hidden and offers **Select Only Visible** and **Clear Filters**.

## 1.5.1-beta.4 — 2026-12-29

- On Windows with Blender 5.3, standard photo effects now use native Blender groups for interactive evaluation. This keeps the compositor worker out of the Python node checks that could generate repeated context warnings.
- Open **Film Simulation → Devices** on Windows to identify the selected Vulkan adapter, Blender display adapter and scene compositor setting. A warning identifies common software Vulkan drivers.
- On Apple Silicon, Production grain stores the active layers in contiguous full-precision planes. A protected portrait render can discard temporary Metal resources after their last GPU operation completes.
- On macOS 26, returning to a cached photo over 12 MP with focus locked at 1:1 now requests a fresh Viewer evaluation after Blender finishes any pending composite. This extends the existing macOS 15 safeguard.

## 1.5.0 — 2026-12-29

- Start a photo project with **File → New → Raw Photo Editor**. Existing projects can still open the photo workspace from the Window menu.
- Preview resolution now follows the view. Point at a detail and press **Z** or double-click to inspect it at 1:1. Repeat to fit. Pin the focus position and use the arrow keys to compare nearby shots.
- With compatible settings, Film Simulation shows a sharp local preview while the full scan finishes. Panning and revisiting unchanged photos can reuse recent pixels. The editor checks the original, edits and display settings before reuse. Exports always use full development.
- On Apple Silicon, Film Simulation can reuse full-precision temporary buffers when portrait exports approach the Metal memory budget. On macOS Sequoia, returning to a pinned large image refreshes the active preview effects.

## 1.5.0-beta.24 — 2026-12-29

- On macOS Sequoia, refresh enabled preview effects when revisiting a cached large image with Keep Focus. Blender could finish switching scenes while the native Viewer still showed the previous photo. If Blender is busy, wait until it releases the graph before asking for an update.

## 1.5.0-beta.23 — 2026-12-29

- Start a 1:1 Film detail as soon as a linked LibRaw photo finishes developing with the default camera profile, camera white balance and automatic exposure off. Recheck the source, grade and display before keeping the result. Single-channel, tiled and non-rendered views skip the early overlay.
- Reuse up to 32 MiB of decoded scanlines for the first pan. Large photos can now reuse the same worker for a second bounded crop, without starting a concurrent renderer. Full-size RAW previews use faster lossless EXR compression.
- On slower Windows systems, give an in-flight RAW crop and its first pan time to finish before the Reader starts a competing full-frame composite.
- Reduce temporary memory during skin detection and guided filtering. On Apple Silicon, check the live memory footprint before allocating Production grain buffers for masked portraits. Reuse the existing full-precision scratch buffers under pressure.

## 1.5.0-beta.21 — 2026-12-28

- On macOS, show the first **1:1** detail and accept pans while the full image is waiting to enter the compositor. This applies to linked, already developed photos such as JPEGs in the standard single-Viewer workflow with automatic exposure off. The editor checks the source, edits and display settings again during the handoff.
- Reduce the work needed to prepare opaque Film details for display and redraw only the affected Viewer region.
- On macOS, free reloadable source and portrait mask buffers once Film has captured its input for a standard six-effect JPEG export. The full-resolution Film settings and grain calculation are unchanged.

## 1.5.0-beta.20 — 2026-12-28

- Revisit details in large photos with **Keep 1:1 Focus**. The editor checks memory before capturing a finished crop. Repeated visits can reuse that crop without reading the whole Viewer again.
- Reduce repeated checks and thumbnail work during pinned switches. Give full-size Film previews more time on slower devices while keeping the draft timeout unchanged.
- On macOS with Blender 5.3, evaluate standard photo cards through Blender's built-in groups to avoid Python callbacks on the compositor worker. Saving restores the editable graph.
- Load portrait models during full-resolution decoding when memory allows. Resize only the part of a skin mask that can contribute to the output, with the same filter and full image coordinates.

## 1.5.0-beta.19 — 2026-12-28

- With **Keep 1:1 Focus** on, revisit recent details while Blender finishes the new frame. The Viewer can reuse a matching opaque crop from the same six effects in Standard sRGB. It discards the temporary display on edits, undo, redo or a change of view.
- Retry a missed compositor update once after rapid arrow-key switches to keep the last photo at 1:1.

## 1.5.0-beta.18 — 2026-12-28

- Restore pinned focus as soon as the selected photo finishes compositing. Keep the current framing when a cached photo already matches it, avoiding repeated zoom and pan adjustments.
- Align local Film Simulation reads to ZIP compression blocks. Read larger batches on wide photos, with a 20 MiB limit per temporary row buffer.

## 1.5.0-beta.17 — 2026-12-28

- Press **Z** over a detail in the photo Viewer to center it at **1:1**. Press **Z** again to fit the photo. Existing Image Editor Z assignments take priority. Double-click still works.
- Send pans sooner when the Film renderer is available. Continuous dragging now updates the requested region even before the mouse stops.
- Keep the visible texture when a late crop arrives after panning back. Recover the detail queue when a worker exits without writing a result.

## 1.5.0-beta.16 — 2026-12-28

- Reduce extra Film Simulation work around 1:1 crops on Windows with Production grain enabled. Keep the same visible region and grain coordinates during pans.
- Fix Vulkan tile seams when a preset combines strong dye-cloud blur and final grain blur. Both previews and exports now reserve space for the two successive filters. The common 64-pixel overlap stays in use when sufficient.

## 1.5.0-beta.13 — 2026-12-28

- Reuse Film Simulation pipelines when switching between Fit, 1:1, a pan and the settled view. Keep full float precision and use faster lossless compression for interactive Film previews.
- Cancel obsolete detail decodes on photo changes and export. A previous photo's decoder error no longer delays refinement of the current one.

## 1.5.0-beta.12 — 2026-12-28

- Keep local detail available when you zoom while the first Film preview is still rendering on a slower device. Only the matching live scan can extend the wait.
- Fix 1:1 magnification on linear RGB DNGs whose decoder returns the original size even when asked for a half-size preview.

## 1.5.0-beta.11 — 2026-12-28

- Pin the position beside **1:1** to compare the same detail with Left and Right. The pin starts off. Photos with incompatible geometry open at Fit.
- Prepare the first Film detail while the Reader decodes and skip surplus pixels around Production grain tiles. Full-size JPEG previews use faster lossless EXR compression.
- Give a matching initial Film scan a chance to finish when zooming immediately. Retry an interrupted adjacent JPEG read once after the foreground settles.

## 1.5.0-beta.10 — 2026-12-28

- Use Blender’s CPU compositor for previews when Windows reports Microsoft Basic Render Driver through D3D12. Hardware-backed D3D12 displays keep their device selection. Film Simulation and full development use the same renderers as before.

## 1.5.0-beta.9 — 2026-12-28

- Pan during an active Reader composite. The existing Film worker can accept another visible crop while it is waiting for the full image. It uses the previously validated recipe and avoids starting another process during compositing.

## 1.5.0-beta.8 — 2026-12-28

- Count the short interval for an immediate pan from the first visible detail. Limit how long a hidden Viewer can hold up the full scan.
- Match the Fit button to the zoom gesture near 1:1. Disable zoom in an unrelated photo window and avoid taking double-clicks during playback, popups and modal tools.
- Keep arrow keys from changing Blender’s frame while Edit Skin Mask waits for the detector.

## 1.5.0-beta.7 — 2026-12-28

- Inspect a second detail with the warm renderer when panning immediately after the first tile appears. This reuses the same whole-photo levels and avoids an intermediate file. Later pans keep the independent worker and memory limits.
- Double-click or choose **1:1** to request detail without waiting for the wheel debounce. The button changes to **Fit** at actual pixels.
- Use the left and right arrows in the photo Viewer to move through filtered photos. Idle JPEG read-ahead follows the direction of travel.
- Leave skin detection idle for unused default Retouch cards. Select the card, adjust it or open the brush to request the mask. Linked masks and exports keep their existing processing.

## 1.5.0-beta.6 — 2026-12-28

- Double-click a point in the photo workspace to see it at 1:1 in the visible part of the editor. Double-click again to fit.
- Pan across a compatible live Film preview to inspect another detail while the whole frame finishes. Recent details stay available for the return trip. Production grain follows the original film coordinates on Metal and Vulkan.
- After the first tile, a neutral Retouch node can prepare its skin mask alongside Film when both read the same developed image and no adjustment uses the mask. This also applies to first fit and photo switching, with a 12 MP limit.
- Use Blender's CPU compositor when the display renderer identifies itself as llvmpipe, softpipe or SwiftShader. Other displays keep the existing device policy.

## 1.5.0-beta.5 — 2026-12-28

- The 1:1 overlay measures global levels in strips, discards abandoned tiles and hides stale detail as soon as edits invalidate it. A failed Film scan releases the pending zoom transition.

## 1.5.0-beta.4 — 2026-12-28

- At 1:1, compatible Film Simulation stacks show full-density detail in the visible area while the full preview finishes. This temporary layer uses the whole photo's exposure and the previous whole-frame levels. Grain, optical effects, active retouching and spatial transforms retain the full-frame path.
- The Gallery can read one nearby linked JPEG during idle time. Switching photos rechecks the original and settings before using any staged pixels.
- The photo workspace waits for the Reader before attaching the Viewer on a cold open. This avoids empty composites during node creation and reduces exposure to a Python context race in Blender 5.3.

## 1.5.0-beta.3 — 2026-12-28

- Zoom and pan to inspect a photo. The editor automatically refines the visible image and keeps the subject in place. Click **1:1** to check focus or fit the photo again. The Gallery no longer asks for Proxy, Half or Full.
- Opening a photo fits the developed image even when Blender first displays an empty canvas. White balance and LUT variants load with their Reader, and sampling, mask and crop tools can finish before the source changes.
- Revisiting a view can reuse previously rendered film and skin masks. Pausing Film holds its scan and keeps zoom navigation available. An inactive Developer with an unavailable LUT no longer blocks the active view.
- Large RAW previews process highlight corrections in strips. The editor limits inactive image buffers by size and count. Exports continue to use full-resolution development.

## 1.4.2-beta.1 — 2026-12-27

- Choose **File → New → Raw Photo Editor** to create an empty photo project. Blender handles unsaved changes through its usual save prompt. **Window → Open Photo Workspace** still opens the editor in the current project.
- On Apple Silicon, protected Film Simulation renders can reuse temporary Metal buffers after earlier film passes finish. Centered background exports can release a large decoded image after capture and pass an opaque result back to Blender in full float precision when it fits the released space. The film and grain calculations are unchanged.

## 1.4.1 — 2026-12-27

- On Apple Silicon, Film Simulation automatically selects shared Metal buffers and smaller command submissions when a large image is likely to exceed the device's recommended working set. A regular render that encounters a GPU allocation failure can retry once. Mixed batches return to normal scheduling for smaller photos. You can launch Blender normally.
- The release includes the beta improvements to Film Simulation startup, full-resolution compositing, empty Retouch masks, float image exchange and cleanup between photos. Film calibration, shader calculations, Production grain and export resolution are unchanged.

## 1.4.1-beta.3 — 2026-12-27

- Background exports now release private node groups after each photo, including failed renders. Repeated exports no longer accumulate copies of the workflow or references to old temporary images. Shared groups still in use stay intact.
- An optional [macOS launcher](tools/Blender-Large-Photos.command) in the source distribution enables shared Metal scratch memory and split submissions for large photographs. The 7 GiB test host completed the 24 MP test with these settings after the default run ran out of memory. Normal Blender launches keep their defaults.

## 1.4.1-beta.2 — 2026-12-27

- Background exports with a standard photo workflow capture the film input position once. Centered scans no longer need the upstream effects to run again for placement. Translated scans retain their live position.
- Retouch processes guided-filter sums in strips. After full detection, an unedited selection with three exactly empty mask channels can skip resizing, writing and applying a blank mask.
- Opaque temporary RGBA film results up to 16 megapixels can pass directly to Blender in 32-bit float. Transparent images, larger images and low-memory exports keep the file exchange path.

## 1.4.1-beta.1 — 2026-12-26

- Film Simulation prepares the native renderer while the export worker develops the photo or the preview worker captures its input. Metal prepares 19 common compute pipelines and creates others on demand.
- Production grain skips unused padding on Metal and Vulkan. Vulkan also avoids excess work at tile edges. Film calibration, grain coordinates, shader arithmetic and export precision stay unchanged.
- Film input and output process transparency in 64-row strips to reduce peak temporary memory on large photos.

## 1.4.0 — 2026-12-26

### Film Simulation, previews and stability

- Windows can now render large photos on Vulkan devices whose storage buffer limit is smaller than the full image. The renderer uploads overlapping tiles at full resolution and preserves the original grain coordinates.
- Large JPEG previews convert overlapping image strips in parallel. Large RGB JPEGs with embedded profiles reuse exact color conversions when many pixels share the same value. Full-resolution development writes float EXR scanlines in batches. The preview worker can use more memory.
- **Film Simulation** replaces the Spektrafilm Lite label. **Camera Diffusion** is now **Diffusion**. Grain uses Production for both previews and exports. The node no longer applies Scanner adjustments. Existing projects and presets still open, but these changes can affect their appearance.
- Corrected the color channel and emulsion layer order for 23 films including Fujifilm Eterna 250. Recalibrated the recommended grain particle sizes for those films. Saved explicit particle sizes are preserved.
- **Auto Level** recovers automatically after opening a project, waiting for a preview or encountering a temporary read error. Removed the manual refresh button. Moving Midtones preserves the relative positions of Shadows and Highlights on either side. Moving Shadows or Highlights changes just that control. Auto continues to set only black and white.
- Preview updates wait for Blender to finish compositing before replacing images. Background previews write the photo scene and its dependencies to an uncompressed snapshot. This avoids saving and compressing the entire project on a preview timer.

### One-click setup

- Choose **Add Scene Effect → Add Photo Workflow** to fill in missing stages and arrange **Raw Reader → Raw Developer → Retouch → Transform → Film Simulation → Auto Level** on the current photo. Existing cards keep their settings and switches. Other effects follow in their previous relative order. Undo restores the previous stack in one step.

### Gallery and image loading

- The file browser and Photo Gallery now share 320 px thumbnails for linked JPEG, PNG, TIFF, BMP and WebP files. The Gallery batches uncached images, prioritizes the visible area and keeps a separate slot available for the photo you open.
- Large JPEG previews use less memory by converting and filtering overlapping strips in linear light. Embedded ICC profiles are processed in parallel in the background decoder.
- When Reader and Developer need identical pixels, the Developer uses the loaded image immediately. Switching photos in a large project also avoids repeatedly scanning the same effect stacks.

### Photo workflow

- Import JPEG, PNG, TIFF, BMP and WebP alongside RAW originals. Raw Reader and Raw Developer handle developed images automatically, including orientation, embedded RGB and grayscale ICC profiles, and alpha. Pasting adjustments keeps each destination's source. Export checks protect originals from accidental overwrite.
- Adjust manual exposure by one third of a stop in either direction or reset compensation to zero with the three buttons under the value.
- **Transform** replaces the **Crop & Perspective** label. Rotate 90° in either direction, flip horizontally or vertically, and keep using crop and perspective guides. Existing projects keep their node type.
- In the photo workspace, **Add Scene Effect** and **Compositor** share a row. The seven photo effects follow workflow order. **System Effects** groups Blender’s own categories. **Custom Compositor** is the single entry point for editable local compositor groups.

### Auto Level

- Adjust five input levels directly on the card. Overlaid RGB distributions have a neutral shared fill. Lines connect the fixed output marks to the moving input handles. Drag handles, hold Shift for smaller moves or type precise values below the graph.
- **Auto** continues to stretch only the visible black and white points. Turning it off freezes the preview values. Moving an inner handle explicitly enables a manual tonal adjustment. Copying with Auto enabled measures each destination independently.
- Existing animated black and white points continue to drive a manually shaped five-point curve when editing a legacy node.

## 1.3.0 — 2026-12-24

### Smart Exposure, interactive previews and export options

- Click **Smart Exposure** in Raw Developer to meter the scene with up to 96 zones, offline face detection and highlight protection. Manual exposure compensation and existing metering choices are preserved.
- Spektrafilm Lite keeps a preview worker ready between edits. During repeated adjustments it can show a temporary 640 px preview, then automatically refresh at the selected preview resolution.
- Enable **Low Memory Export** for large photos. It limits worker threads and skips unused 3D rendering in compatible scenes. Full pixel dimensions, color settings and file quality are preserved. Exports can take longer.
- Enable **Keep Recovery Snapshot** to resume cancelled, interrupted or failed exports from the Photo Gallery after restarting Blender. Recovery preserves existing files. The local snapshot can contain embedded originals. It stays on disk until completion or explicit removal.

### Batch rendering and Retouch

- Reuse the native Lite renderer during batch exports with matching dimensions, settings and frame. Release temporary GPU buffers after each image. Opening the node menu now checks Metal or Vulkan support without compiling all rendering pipelines.
- Reduce full-resolution Retouch memory use when whitening is off and the internal graph is unchanged. Reuse the white balance preview for automatic and sampled RAW development when the crop matches.
- Use **Select Failed Exports** in the Gallery to select visible photos that failed in the last batch. Review filenames and overwrite settings before exporting again.
- Label exports that finish after switching projects and clean up stalled preview decoders when closing a file.

### RAW processing and reliability

- Accelerated RAW highlight recovery and reduced temporary memory used to pass large images to Spektrafilm Lite. Unsupported image dimensions are checked before reading the full frame.
- Fixed stale Film previews after removing a cached image. Live previews regenerate the image and paused previews show their input.
- Keep the metered exposure when macOS uses an alias for the temporary folder during export.
- Cancelling a preview or batch export now cleans up intermediate renders. The export worker releases decoded image buffers after failed items as well as successful ones.

### Migration from Spektrafilm OFX

- Removed the Spektrafilm OFX node, OpenFX host, plugin folder preferences and external renderer. **Spektrafilm Lite** retains its bundled renderer, film stocks and personal presets.
- Older editable projects open with OFX nodes bypassed. Their saved settings and connections remain available. Keep the original project and use [1.2.1](https://github.com/shawnyhu/RAW-Photo-Editor/releases/tag/v1.2.1) with the original plugin to reproduce its appearance.
- Added distribution checks for bundled source, native build files, license texts, attributions and shader sources.

## 1.2.1 — 2026-12-24

- **LibRaw** develops Sony ARW6 Compressed and Compressed (HQ) RAW files. The α7 V (ILCE-7M5) HQ sample exports at 7008 × 4672 with the camera crop and recorded white balance. The file browser and gallery can use its embedded JPEG independently.
- **Add Scene Effect → Retouch** detects skin offline. Choose **Face & Body**, **Face Only** or **Color Range**. The status bar shows progress and the face count. **Auto Level** now sits next to Retouch in the main menu.
- **Natural Retouch** starts with 8% smoothing, 98% texture retention and 10% blemish correction. Adjust fine lines, uneven tone, under-eye shadows and whitening separately. Existing projects keep their slider values.
- In **Edit Skin Mask**, select people by face or thumbnail, adjust each person’s coverage and paint with Add, Erase or Restore. The project saves edits for full-resolution export. Pasting adjustments onto another photo starts with a fresh selection.

## 1.1.2 — 2026-12-20

- **Raw Developer → Auto Exposure** keeps the **Meter** menu visible in both the effect card and the compositor node. **As Shot** grays out the menu while leaving **Exposure** compensation available. Clear **As Shot** to start metering in **Spot** mode.

## 1.1.1 — 2026-11-28

- Switching films in **Spektrafilm Lite** keeps the effect switches, Grain Model and diffusion filter. Other settings, including particle area, halation strength and the recommended print, follow the selected film. **Film Defaults** still restores the full recommendation.

## 1.1.0 — 2026-11-27

Install `raw_photo_editor-1.1.0.zip` from **Preferences → Get Extensions → Install from Disk** in Blender 5.3 or later on Apple Silicon or Windows x64.

- **Spektrafilm Lite** now offers 64 films and 14 print materials. Choose a film to load its recommended settings and compatible prints. Seven black-and-white negatives support two silver prints, and Tri-X 7266 supports direct reversal scanning. Tri-X 400 / D-76 and Ilford Multigrade RC Deluxe Grade 2 are experimental.
- **Personal Presets** save custom looks across projects. RGB to Raw, Film Format and Push / Pull are editable, and **Film Defaults** restores the selected stock’s recommendation.
- **Auto Level** adapts to each photo when copying adjustments or exporting at full resolution. Film grain and negative RGB values preserve visible black. Drag the histogram markers for manual control. Existing beta.7 projects upgrade on open and retain manual values and animation.
- **Crop & Perspective** supports vertical, horizontal and combined corrections. RAW preview can start while gallery thumbnails are being generated. The photo workspace also gains native adjustment cards and a choice of canvas backgrounds.
- On Apple M1 Ultra, all 672 legacy color pairs and 168 grain and halation cases matched the beta.5 Metal output pixel for pixel. All 15 black-and-white paths and 24 black-and-white grain cases passed, along with both full-resolution photo exports in the Auto Level regression.

## 1.0.2-beta.8 — 2026-11-27

- Fixed Auto Level lifting black and washing out film images when grain or color processing produced negative RGB values. Automatic endpoints now stay within 0–1: negative values cannot lift black, and super-white values cannot pull white down. RGB channels still share one range. Manual negative/HDR endpoints remain available.
- Existing beta.7 Auto Level cards upgrade in place when a project is opened, including background exports. Manual settings, animation and independent copies are preserved. Input/output histograms and Auto-to-Manual switching use the corrected endpoints.
- Added actual black/white invariants, a synthetic project saved by beta.7, and real-photo regression support. Windows CPU/GPU checks cover the reported negative-tail failure; private photographic evidence is kept outside public packages.

## 1.0.2-beta.7 — 2026-11-27

- Added **Adjust → Auto Level**. Auto is a persistent switch: the native compositor recomputes a shared RGB black/white range from each card's current input. Copies adapt to their destination photographs, and final exports analyze their full-resolution input.
- The card displays input and output histograms. **Edit Histogram** provides draggable black/white points over the input distribution. Dragging switches to Manual and keeps the other endpoint; turn Auto back on to resume automatic adjustment. Mode and manual values support copying, Undo and saving with the project.
- Transparent pixels do not determine the automatic range. Alpha is preserved, and uniform or fully transparent inputs pass through unchanged in Auto. Scopes show linear RGB from the current preview; automatic processing measures every pixel of the actual render input.

## 1.0.2-beta.6 — 2026-11-27

- Film and Print now open brand-column menus with readable stock names and the current selection marked. Print choices are filtered to supported materials for the selected film.
- Selecting any film loads its complete recommended starting settings: print material or direct slide scanning, development calibration, DIR, grain and halation parameters. Diffusion and scanner settings reset to neutral defaults. Grain and halation start disabled; their physical stock settings are ready when enabled. The reset icon beside **Film Defaults** reapplies the selected film's starting settings. Live Preview and upstream RAW development are preserved.
- Added eight black-and-white films and two black-and-white print materials, bringing Lite to **64 films and 14 print materials**. Black-and-white uses single-channel exposure and silver density, with the source's reference development curve and grain layers. Tri-X 7266 uses direct reversal scanning. Tri-X 400 / D-76 and Ilford Multigrade RC Deluxe grade 2 retain their source's experimental status; the latter models a fixed paper grade and normalized black-and-white printing.
- DIR calibration is internal to the film model and no longer appears as an editable Lite panel. Existing projects and saved personal looks retain their stored settings; the new defaults apply when a film is explicitly selected or restored.
- Restored the native **RGB to Raw**, **Film Format** and **Film Push / Pull Stops** controls. They retain imported settings, participate in personal presets, and persist with the project.
- Removed the four bundled creative presets. **Presets** is now the user's personal library; existing saved copies remain available for applying, renaming and deleting.

## 1.0.2-beta.5 — 2026-11-27

- Spektrafilm Lite ships four built-in presets: **FUJI Pro 400H**, **FUJI Provia100f**, **KODAK Ektar 100** and **KODAK Portra 800**. Open **Presets → Built-in Presets** on any Lite node to apply one. Save an edited version under a name in your personal library.
- The Film and Print selectors now contain **56 films and 12 print materials**. Added 32 film profiles from Negs, Kodak Vision2 50D/100T/500T and UltraMax 800 from The Dyeworks, and four Fujifilm Eterna-CP print films. Selecting an added film loads its DIR, halation and grain defaults together with its compiled spectral and development data; selecting print material uses the corresponding calibrated print filters. All data ship with Lite for offline use.
- Retained the original 20 film and 8 print indices. Added profiles include their source metadata, licenses and adaptation notes. UltraMax 800 uses its own characteristic curves with UltraMax 400 spectral data; rendered results follow Lite's model.

## 1.0.2-beta.4 — 2026-11-27

- In **Spektrafilm Lite → Presets**, save the current node settings under a name, apply a saved look, rename it or delete it. The library is shared across projects and Blender versions on the same user account. Applying a look preserves the destination node's Live Preview setting.
- Grid starts off in newly created Photo Workspace image viewers. The viewer saves subsequent changes to Grid with the project.

## 1.0.2-beta.3 — 2026-11-27

- In the photo editor, **Add Scene Effect → Adjust** contains nine native color adjustment cards. Spektrafilm Lite and OFX have their own section. Use **Custom Compositor** for an editable node group.
- **Raw Developer** groups its controls under **Camera & Look**, **White Balance** and **Auto Exposure**. Exposure compensation is the first control in Auto Exposure. Turn off **As Shot** to start in **Spot** metering mode. Existing exposure values and keyframes keep their original socket.
- In the photo viewer sidebar, open **Editor → Canvas Background** to choose black, dark gray or light gray. The workspace saves the selected color. Black is the default.

## 1.0.2-beta.2 — 2026-11-26

- Choose **Vertical**, **Horizontal**, or **Both** in Crop & Perspective. **Edit Guides** and **Auto Detect** use the selected direction. Existing crops open with their original four-guide correction.
- Auto Detect checks for well-supported, separated lines and declines excessive corrections. An unsuccessful detection preserves the current crop and perspective.
- Drag a single guide corner farther when correcting steep perspective. The crop fits inside the usable part of the source image. Guide handles keep their offset from the pointer during a drag.

## 1.0.2-beta.1 — 2026-11-25

- Start a selected photo's RAW preview while Gallery thumbnails are being generated. One thumbnail worker can run alongside interactive development.
- Resolve linked originals, camera profiles and LUTs for the selected render graphs when starting an export. Cross-photo Readers and render-only effects are included.
- Index existing original paths once per multi-file import so duplicate checks scale to larger galleries.

## 1.0.1 — 2026-11-24

RAW Photo Editor is a lightweight, open-source RAW photo editor that runs offline inside Blender. This release includes non-destructive RAW development, crop and perspective correction, Spektrafilm Lite and full-resolution batch export for Windows x64 and Apple Silicon.

Install `raw_photo_editor-1.0.1.zip` from **Preferences → Get Extensions → Install from Disk** in Blender 5.3 or later. If upgrading from the old `blender_raw` extension, disable it before enabling `raw_photo_editor`.

- Read official OFX help and factory look menus from the installed plug-in. Saved recipes keep their control IDs and numeric mappings.
- Windows RAW decoding uses LLVM OpenMP. Apple Silicon uses the existing decoder.
- Removed four bundled DCP files. Current automatic calibration and user-selected DCP, ICC and LUT inputs are still available. Older recipes that specifically used a bundled DCP can select the original profile externally.
- Added the CIE standard-observer credit and license, and a source distribution for public release.

## 1.0.0 — 2026-11-24

First stable release of Blender Photo Editor for Blender 5.3 on Windows x64 and Apple Silicon.

- **Crop & Perspective** adds free cropping, six fixed aspect ratios, an original-ratio lock and a landscape/portrait toggle. Rotate to straighten and use **Fit** to keep the largest frame inside the image.
- **Four Guides** uses two horizontal and two vertical references to correct the entire photograph. **Auto Detect** finds candidate lines and lets you refine them by hand.
- **Photo Gallery** keeps an independent compositor stack for each photo. The stable toolset includes RAW development, Spektrafilm Lite, optional official OFX processing, copying adjustments, and full-resolution batch export.
- **Upgrading** from the crop demo or 0.20.3 uses the same extension ID and photo-scene format. For projects made in 0.18.x or earlier, start a new Photo Workspace and reimport the originals.
