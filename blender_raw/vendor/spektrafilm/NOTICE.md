# Spektrafilm renderer for RAW Photo Editor

On 2027-01-01 RAW Photo Editor revised the Windows Vulkan host in
`adaptive-tiles.patch`. Edge tiles use the working space freed by clipping
the outer filter margin to the image. The planner keeps the original
neighbourhood, absolute coordinates, device and memory checks and explicit
tile overrides. No shader or profile changes. Rebuild with `build_windows.py`.

On 2027-01-01 RAW Photo Editor changed the Metal host for memory-protected
full-size previews. The direct DIR Production particle pass and the final
pointwise print or scan pass now submit groups of rows using the original
full-frame buffers and absolute film coordinates. Spatial filters still run
on the full image. When a protected preview has finished using its DIR
and grain scratch, it marks those completed buffers purgeable at the same
synchronization points as portrait rendering. The bridge exposes command
timings and dispatch counts.
The corresponding sources are `photo_bridge.mm`, `metal_memory.hpp` and
`metal_pipelines.py`. Rebuild with `build_macos.py`. No shader changes.

On 2026-12-29 RAW Photo Editor changed the Windows Vulkan host. Apply
`pipeline-cache.patch` and then `adaptive-tiles.patch` after `grain-support.patch`.
The renderer may reuse a device-specific Vulkan pipeline cache in worker
processes. It sizes tiles against memory headroom and restricts horizontal
DIR dispatch to the samples required by the vertical filter. The SPIR-V,
film profiles, Production grain coordinates and Metal renderer are unchanged.
The cache is local runtime data and is not distributed.

On 2026-12-29 RAW Photo Editor changed the Metal Production grain buffers
to contiguous FP32 planes, one per active channel and emulsion layer.
`metal-grain.patch` contains the corresponding host and kernel changes.
`metal_pipelines.py` also marks completed portrait scratch resources
discardable after GPU synchronization and exposes command timings to tests.
The scratch counter reports only the shared portion of reused buffers.
Rebuild with `build_macos.py` and keep the Metal source and library together.

Earlier on 2026-12-29 RAW Photo Editor modified the Apple Silicon bridge and
memory policy to account for live portrait compositor buffers before
allocating Production scratch. The corresponding source is included in
`photo_bridge.mm`, `metal_memory.hpp` and `metal_pipelines.py`. Run
`build_macos.py` on macOS to rebuild the Metal library. That change preserved the shader and
profiling tables.

The Apple Silicon Metal and Windows x64 Vulkan builds use Aedan Diez's GPL-3.0 renderers from
[spektrafilm-ofx at 86476af](https://github.com/chaert-s/spektrafilm-ofx/tree/86476afc5b077de77e2278e3658d1ba9309892a1),
based on the [spektrafilm simulation by Andrea Volpato](https://github.com/andreavolpato/spektrafilm).
The original 20 film and eight paper tables derive from Andrea Volpato's profiles.
The May 14, 2026 source snapshots in `core-source.tar.gz` retain their original
GPLv3 metadata. Volpato's [May 28, 2026 license](SPEKTRAFILM_LICENSE.txt) covers
the profiles and direct encodings such as lookup tables under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). We preserve both
notices and the upstream attribution in `THIRD_PARTY_NOTICES.txt`.
The table generator uses Colour's colorimetric and
spectral reference data (`LICENSE.colour-science`).

**CIE standard observer.** The renderer includes the x̄, ȳ and z̄ matching functions
of the CIE 1931 2° observer. Source: International Commission on Illumination (CIE),
Vienna, 2019, [dataset DOI 10.25039/CIE.DS.xvudnb9b](https://doi.org/10.25039/CIE.DS.xvudnb9b).
The generator selects 380–780 nm at 5 nm intervals via Colour, converts the
samples to numeric arrays and compiles them into the renderer. These sampled
tables are distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/),
as specified in the [dataset metadata](https://files.cie.co.at/Publications-datasets/CIE_xyz_1931_2deg.csv_metadata.json). The project GPL text is in
the extension's LICENSE.txt and in the source archive.

On December 28, 2026, RAW Photo Editor updated the Vulkan host in
`grain-support.patch`. Apply it after `viewport.patch`. The tile overlap and
the active work area account for the combined support of grain layers,
microstructure and final density blur. Keep the curve bounds covered by
`tests/film_density_bound.py` when updating stock data.

On November 24, 2026, RAW Photo Editor adapted the native bridge and resource
loading for the extension. On November 27, 2026, it updated the stock tables,
black-and-white processing and default selection in both renderers. The
[stock changelog](CHANGELOG.txt) records the data changes.

RAW Photo Editor generated the runtime tables from the public source data,
added the small `photo_bridge.mm` entry point, and changed resource lookup and
shader compilation in `extension.patch`. Original profile values are preserved.
The public source provides filtered-enlarger print timing. This package is an
independent build. It uses no resources extracted from installed apps or OFX
distributions.

On December 24, 2026, RAW Photo Editor added a scoped batch renderer to
`photo_bridge.mm` and the corresponding Windows exports in `photo_film.def`.
The session owns a single native renderer and recreates it on a size, recipe
or frame change. Both builds apply `frame-resources.patch` to the shared app
bridge to release transient GPU buffers after each successful render.
The Mac device probe checks Metal and command queue availability.
In `extension.patch`, older SDKs retain the existing fallback for GPU timer
diagnostics when the macOS 26 timestamp frequency API is unavailable.
The updated `windows.patch` validates the Vulkan device, tables and SPIR-V
headers. Both defer pipeline creation to the render worker. The upstream source archives,
shaders, data sets and their licenses are unchanged.

On December 24, 2026, RAW Photo Editor added the separate
`photo_film_render_preview` entry point in `photo_bridge.mm` and `photo_film.def`.
An isolated preview worker may reuse compiled pipelines between recipes for the
same size and frame. Export sessions retain their original recipe checks.

On December 28, 2026, RAW Photo Editor extended interactive reuse in
`photo_bridge.mm` to previews of different sizes within one frame.
Both backends release transient storage after synchronous readback.
`metal_pipelines.py` clears dimension-dependent Gaussian filters on resize.
Errors discard the renderer. Export size, frame and recipe checks remain in force.

On December 26, 2026, RAW Photo Editor corrected RGB grain lookup and
particle area calibration for 23 film profiles with channel-first emulsion
tables. Both builds apply `grain-layout.patch` and run `grain_layout.py`
to identify the layout from the measured density and its fitted components.
The shaders use the resulting per-stock masks for both layer interpolation
and layer maxima. The same test selects the axes in `pack_stock_grain.py`.
The source profile JSON, compiled library tables and stock indices are unchanged.
The shipped Vulkan grain shader was rebuilt with glslangValidator 15.2.0
using `glslangValidator -V shaders/vulkan/SpektraGrain.comp -o shaders/SpektraGrain.comp.spv`.

On December 28, 2026, RAW Photo Editor added the preview entry point
`photo_film_render_detail` to `photo_bridge.mm` and `photo_film.def`. Both
build scripts apply `viewport.patch` to the GPL renderer sources after
`grain-layout.patch`. The Metal host and kernel pass full image dimensions
and the top-left origin of the crop to the grain calculation. Vulkan uses
the existing grain shader's coordinate fields, including any internal tile
offset. Both derive physical pixel size from the full frame. The patch
preserves the original full-frame API, stock tables and particle model.

On December 27, 2026, RAW Photo Editor extended `metal_pipelines.py` to reuse
completed DIR and grain scratch allocations for subsequent Production passes
on protected Metal frames. Reuse is limited to the direct DIR path with
synchronous command completion. The shader source and film data are unchanged.

On December 27, 2026, RAW Photo Editor modified the Metal host code through
`metal_pipelines.py` and `metal_memory.hpp` to select shared scratch buffers
and split command submissions according to the frame size and device budget.
The renderer can retry an allocation failure once using the same input.
The source archives, shaders and calibration tables are unchanged.

On December 26, 2026, RAW Photo Editor added optional renderer preparation
to `photo_bridge.mm` and `photo_film.def`. The Metal build now runs
`metal_pipelines.py` to prepare common states and create the remaining
states on demand within the renderer lock. Both backends skip unused padding
in Production grain dispatches. In `windows.patch`, bounded DIR dispatches
keep the full sampled neighborhood and original tile positions. The shader
sources, calibration tables, stock data and licenses remain unchanged.

Additional colour film and motion-picture print stocks come from
[Negs by Noah Haasis](https://github.com/noahhaasis/negs/tree/2f5b5703d807e9490801d9155ac30b2c19460551/data).
Their profiles and calibration data are CC BY-SA 4.0. They include work by Noah
Haasis, Andrea Volpato and MUAStudio Inc. (Fotufilm). Each JSON records the
individual author, measurements, source and fitting assumptions. See the
[stock changelog](CHANGELOG.txt) and the upstream notices under
`Legal/Negs/` in `additional-stock-data.tar.gz`. Four further stocks come from the
CC BY-SA 4.0 profiles in [The Dyeworks 2.2.3 by Celian Le Bolloch](https://github.com/natcelian/spektrafilm.exe/releases/tag/2.2.3).
See `Legal/Dyeworks/` in the same archive.

The archive also preserves two unmodified Negs preparation scripts,
`Sources/Negs/scripts/bw_expansion/extract_sources.py` and `prepare.py`.
These are [GPLv3 software](https://github.com/noahhaasis/negs/blob/2f5b5703d807e9490801d9155ac30b2c19460551/LICENSE).
See the [upstream license notes](https://github.com/noahhaasis/negs/tree/2f5b5703d807e9490801d9155ac30b2c19460551#license)
and the [included GPL text](../../LICENSE.txt).

Both native builds extract that archive and apply `stock-tables.patch` to the
pinned generator. Additional film and print IDs are appended. Their TH-KG3
enlarger filters are required for every selectable colour pair. Previously shipped
pairs use their original table and original indices. To recreate this data
archive from the pinned Negs checkout and the Dyeworks release data, run
`python pack_stock_data.py /path/to/negs /path/to/dyeworks-input`. The second
directory contains the four stock JSONs, `neutral_print_filters.json`, `couplers.toml`
and the release's `CHANGELOG.txt` and `SPEKTRAFILM_LICENSE.txt`. Run
`python pack_stock_grain.py` to regenerate the new stocks' particle areas from
the supplied layer curves and RMS granularity and to generate `stock_defaults.json` using the
[upstream grain model](https://github.com/andreavolpato/spektrafilm/blob/28bf883e1672e884307edc75852549376e13644e/src/spektrafilm/model/grain.py).

Beta.6 appends eight B&W films and two B&W print materials from the same pinned
Negs revision. Double-X 5222, Tri-X Reversal 7266 and Kodak 2302 retain Andrea
Volpato's source profiles. HP5 Plus, FP4 Plus, Delta 3200, T-Max 100 and Acros II
retain the Fotufilm/Negs conversions and their recorded development conditions.
Tri-X 400 in D-76 for eight minutes and Ilford Multigrade RC Deluxe grade 2 are
explicitly experimental, source-based preparations by spektrafilm-rs contributors.
Their conditions, point extractions, fitting assumptions and original attribution
are retained under `Sources/Negs/` in the data archive. The manufacturer PDF/raster
excerpts are not redistributed here; their original rights remain in force.

The experimental Ilford profile supports normalized printing of neutral B&W
negatives at fixed grade 2 without preflash. Its unit spectral weights do not
characterize colour-negative printing, absolute paper speed, spectral filtration,
other contrast grades, paper tint or texture. Both B&W prints are restricted to
B&W negatives. Tri-X Reversal 7266 is scanned directly. The neutral `[0, 50, 50]`
enlarger setting for B&W carries no chromatic-calibration claim; unsupported
colour/B&W matrix entries are rejected by the application.

`stock_defaults.json` supplies recommendations for all 64 film choices and
compatibility metadata for all 14 prints. Source normal development times are
used when supplied; other B&W families use the floor-middle entry, matching
Negs. Some source JSON curve caches differ from their fitted models; following
Negs' `load_profile`, the B&W runtime and grain calibration refresh the layers
and total density from the authoritative normal-CDF model at the selected time.
Single-channel optical density is preserved, with no invented RGB dye
layers. Four-component characteristic-curve and grain models retain all four
components; the fourth grain component uses the finest supplied particle scale.
These fitted components are not measurements of physical emulsion layers.
The source RMS inversion and grain defaults follow Negs; Verita 200D has no
stock-specific RMS preset and is explicitly marked as using the upstream
generic schema defaults. Recommendations use the original 20 profiles' matching
legacy DIR matrices, and the remaining profiles' corresponding source matrices.
Existing saved recipe values are independent of these selection-time
recommendations. Stock-specific grain and halation values load with their
effects initially disabled. Diffusion starts disabled as well.

For the four original slide stocks, the Python adapter supplies the stock-specific DIR
matrices from the pinned table generator's `_dir_coupler_defaults()` when the
recipe does not explicitly provide them. This avoids applying the app bridge's
fixed negative-film matrix to reversal film. Preset matrix overrides are
preserved. The adjustment is shared by Metal and Vulkan. The original profile
values remain unchanged when rebuilding the native libraries with added stocks.

### Rebuilding for Apple Silicon

`core-source.tar.gz` contains the corresponding upstream Objective-C++ code,
Metal kernel, native headers, table generator, and its source profiles and tables.
On an Apple Silicon Mac with the macOS command-line SDK, patch, and Python 3.13,
install `numpy==2.5.5 scipy==1.18.1 colour-science==0.4.7` in a build environment.
Run `python build_macos.py` in this directory. The script extracts and patches a
temporary copy, regenerates the runtime resources and compiles an ad-hoc signed
arm64 dylib targeting macOS 14 or later. Users need only the files distributed in
the extension. Metal compiles the included kernel source on the installed GPU.

### Rebuilding for Windows x64

`vulkan-source.tar.gz` contains the upstream Vulkan renderer, its ten GLSL sources,
and `SpektraVulkanCopyHarness.cpp` from the same revision as `core-source.tar.gz`.
`windows.patch` connects the shared app bridge to Vulkan, loads resources relative
to the DLL, checks device limits, and exposes the device used by the renderer.
Its print/scan shader computes black and white reference luminances for the
active film and paper and interprets the scanner levels in sRGB, as Metal does.
Images over 2,097,152 pixels use upstream overlapping tiles. Vulkan downloads only
the required rows from each tile and copies its center directly into the final image.
When the full FP32 source exceeds the device storage buffer range, the renderer
uploads the original pixels for each working tile. Print-only processing always
uses tile-local input in this path. The tile planner bounds the center based on
the storage range for the working buffers while retaining the complete overlap.
On devices with small limits, very wide combinations of spatial effects can
still exceed the available range. The renderer reports that limitation without
silently clipping the overlap or reducing the image resolution.
Grain Synthesis uses the upstream full-frame path and its memory requirements depend on image size.

Use 64-bit Python 3.13, Git, [LLVM-MinGW UCRT x86_64](https://github.com/mstorsjo/llvm-mingw/releases/tag/20261117),
and the Vulkan SDK. Set `VULKAN_SDK` to the SDK root, put the compiler and SDK
binary directories on PATH, then run from this directory:

```powershell
py -3.13 -m venv build-env
.\build-env\Scripts\python -m pip install numpy==2.5.5 scipy==1.18.1 colour-science==0.4.7
.\build-env\Scripts\python build_windows.py --test
```

The distributed binary used Clang 23.1.6, [glslang 16.6.0](https://github.com/KhronosGroup/glslang/releases/tag/16.6.0),
and [Vulkan headers 1.4.341.0](https://github.com/KhronosGroup/Vulkan-Headers/tree/vulkan-sdk-1.4.341.0).
For standalone SDK components, set `--glslang glslang`, `--vulkan-include` to
the headers' `include` directory, and `--vulkan-lib` to the loader import library.
The import library can be built from the [loader export list](https://github.com/KhronosGroup/Vulkan-Loader/blob/vulkan-sdk-1.4.341.0/loader/vulkan-1.def)
with `llvm-dlltool -m i386:x86-64 -D vulkan-1.dll -d vulkan-1.def -l vulkan-1.lib`.
The script checks both generated float tables against the shipped Mac tables. With
`--test` it runs the upstream copy/core tests, compares a multi-tile render with
full-frame GPU output, then probes the built DLL.

The extension contains `photo_film.dll`, compiled SPIR-V in `shaders/`, and
the two shared float tables. The DLL links the C++ runtime statically and uses
the system Vulkan loader supplied with the graphics driver. The build tools and
SDK are needed only when rebuilding. Runtime notices accompany the binary in
`LICENSE.llvm` and `LICENSE.mingw-w64`.
