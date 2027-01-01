# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the built extension and create a history-free source ZIP from the same files."""
import argparse
import hashlib
import io
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tomllib
import zipfile


if not __debug__:
    raise RuntimeError("Distribution checks require Python assertions. Run without -O.")

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {
    "README.md", "CHANGELOG.md", "LICENSE", ".gitignore", ".gitattributes", "AGENTS.md",
    "docs/workflow.md", "docs/development.md", "docs/development-log.md", "docs/render-audit.md",
    "docs/benchmarks/preview-comparison.md", "docs/benchmarks/public-preview-evidence.md",
    "docs/benchmarks/1.5.1-beta.32-pipeline.csv", "docs/benchmarks/1.5.1-beta.32-reader.csv",
    "docs/benchmarks/1.5.1-beta.33-pipeline.csv", "docs/benchmarks/1.5.1-beta.33-reader.csv",
    "docs/benchmarks/1.5.1-beta.34-pipeline.csv", "docs/benchmarks/1.5.1-beta.34-reader.csv",
    "docs/benchmarks/1.5.1-beta.34-precision.csv",
    "docs/benchmarks/1.5.1-beta.35-pipeline.csv", "docs/benchmarks/1.5.1-beta.35-reader.csv",
    "docs/benchmarks/1.5.1-beta.35-precision.csv",
    "docs/benchmarks/1.5.1-beta.36-pipeline.csv", "docs/benchmarks/1.5.1-beta.36-reader.csv",
    "docs/benchmarks/1.5.1-beta.36-precision.csv",
    "docs/benchmarks/1.5.1-beta.37-pipeline.csv", "docs/benchmarks/1.5.1-beta.37-reader.csv",
    "docs/benchmarks/1.5.1-beta.37-precision.csv",
    "docs/benchmarks/1.5.1-beta.38-pipeline.csv", "docs/benchmarks/1.5.1-beta.38-reader.csv",
    "docs/benchmarks/1.5.1-beta.38-precision.csv", "docs/benchmarks/1.5.1-beta.38-fit-recheck.csv",
    "docs/benchmarks/1.5.1-beta.38-alignment.csv",
    "docs/benchmarks/1.5.1-beta.39-pipeline.csv", "docs/benchmarks/1.5.1-beta.39-reader.csv",
    "docs/benchmarks/1.5.1-beta.39-precision.csv", "docs/benchmarks/1.5.1-beta.39-support.csv",
    "docs/benchmarks/1.5.1-beta.39-fit-hold.csv",
    "docs/benchmarks/1.5.1-beta.40-pipeline.csv", "docs/benchmarks/1.5.1-beta.40-reader.csv",
    "docs/benchmarks/1.5.1-beta.40-precision.csv",
    "docs/benchmarks/1.5.1-beta.43-recheck.csv",
    "docs/benchmarks/1.5.1-beta.43-pipeline.csv", "docs/benchmarks/1.5.1-beta.43-reader.csv",
    "docs/benchmarks/1.5.1-beta.43-precision.csv", "docs/benchmarks/1.5.1-beta.43-native.csv",
    "docs/benchmarks/1.5.1-beta.31-history.csv",
    "docs/benchmarks/1.5.1-beta.31-pipeline.csv", "docs/benchmarks/1.5.1-beta.31-reader.csv",
    "docs/benchmarks/1.5.1-beta.30-pipeline.csv", "docs/benchmarks/1.5.1-beta.30-return.csv",
    "docs/benchmarks/1.5.1-beta.29-pipeline.csv", "docs/benchmarks/1.5.1-beta.29-handoff.csv",
    "docs/benchmarks/1.5.1-beta.28-during-read.csv", "docs/benchmarks/1.5.1-beta.28-during-read-reverse.csv",
    "docs/benchmarks/1.5.1-beta.28-reserve-reverse.csv",
    "docs/benchmarks/1.5.1-beta.28-pipeline.csv", "docs/benchmarks/1.5.1-beta.28-guard.csv",
    "docs/benchmarks/1.5.1-beta.28-reserve.csv", "docs/benchmarks/1.5.1-beta.28-footprint.csv",
    "docs/benchmarks/1.5.1-beta.27-pipeline.csv", "docs/benchmarks/1.5.1-beta.27-guard.csv",
    "docs/benchmarks/1.5.1-beta.26-large.csv", "docs/benchmarks/1.5.1-beta.26-idle-large.csv",
    "docs/benchmarks/1.5.1-beta.26-pipeline.csv", "docs/benchmarks/1.5.1-beta.26-dng.csv",
    "docs/benchmarks/1.5.1-beta.26-retest.csv", "docs/benchmarks/1.5.1-beta.26-reader.csv",
    "docs/benchmarks/1.5.1-beta.25-draw.csv", "docs/benchmarks/1.5.1-beta.25-timeouts.csv",
    "docs/benchmarks/1.5.1-beta.25-dng.csv", "docs/benchmarks/1.5.1-beta.25-metal.csv",
    "docs/benchmarks/1.5.1-beta.25-pipeline.csv", "docs/benchmarks/1.5.1-beta.25-retest.csv",
    "docs/benchmarks/1.5.1-beta.25-trial.csv", "docs/benchmarks/1.5.1-beta.24-dng.csv",
    "docs/benchmarks/1.5.1-beta.24-pipeline.csv", "docs/benchmarks/1.5.1-beta.24-retest.csv",
    "docs/benchmarks/1.5.1-beta.23-idle.csv", "docs/benchmarks/1.5.1-beta.23-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.23-retest.csv",
    "docs/benchmarks/1.5.1-beta.22-gaps.csv", "docs/benchmarks/1.5.1-beta.22-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.21-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.20-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.18-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.17-pipeline.csv", "docs/benchmarks/1.5.1-beta.17-reader.csv",
    "docs/benchmarks/1.5.1-beta.16-gaps.csv", "docs/benchmarks/1.5.1-beta.16-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.15-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.12-mac-control.csv",
    "docs/benchmarks/1.5.1-beta.12-pipeline.csv", "docs/benchmarks/1.5.1-beta.11-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.10-mac-control.csv",
    "docs/benchmarks/1.5.1-beta.10-pipeline.csv", "docs/benchmarks/1.5.1-beta.9-pipeline.csv",
    "docs/benchmarks/1.5.1-beta.8-interactive.csv", "docs/benchmarks/1.5.1-beta.8-stocks.csv",
    "docs/benchmarks/1.5.1-beta.7-film.csv", "docs/benchmarks/1.5.1-beta.7-vulkan.csv",
    "docs/benchmarks/1.5.1-beta.7-tiles.csv",
    "docs/benchmarks/1.5.1-beta.6-viewer.csv",
    "docs/benchmarks/1.5.1-beta.5-validation.csv",
    "docs/benchmarks/1.5.1-beta.4-checks.csv", "docs/benchmarks/1.5.1-beta.4-grain.csv",
    "docs/benchmarks/1.5.1-beta.4-renders.csv",
    "docs/benchmarks/1.5.0-beta.24-checks.csv", "docs/benchmarks/1.5.0-beta.24-preview.csv",
    "docs/benchmarks/1.5.0-beta.24-six-node.csv", "docs/benchmarks/1.5.0-beta.24-pan-trace.csv",
    "docs/benchmarks/1.5.0-beta.24-large.csv", "docs/benchmarks/1.5.0-beta.24-portrait-startup.csv",
    "docs/benchmarks/1.5.0-beta.24-dng-six-node.csv", "docs/benchmarks/1.5.0-beta.24-jpeg-preview.csv",
    "docs/benchmarks/1.5.0-beta.24-dng-order.csv", "docs/benchmarks/1.5.0-beta.24-portrait-repeat.csv",
    "docs/benchmarks/1.5.0-beta.23-checks.csv", "docs/benchmarks/1.5.0-beta.23-preview.csv",
    "docs/benchmarks/1.5.0-beta.23-six-node.csv", "docs/benchmarks/1.5.0-beta.23-pan-trace.csv",
    "docs/benchmarks/1.5.0-beta.23-large.csv", "docs/benchmarks/1.5.0-beta.23-portrait-startup.csv",
    "docs/benchmarks/1.5.0-beta.23-dng-six-node.csv", "docs/benchmarks/1.5.0-beta.23-jpeg-preview.csv",
    "docs/benchmarks/1.5.0-beta.23-dng-input.csv",
    "docs/benchmarks/1.5.0-beta.23-mac-revisit.csv",
    "docs/benchmarks/1.5.0-beta.23-handoff.csv", "docs/benchmarks/1.5.0-beta.23-win-first.csv",
    "docs/benchmarks/1.5.0-beta.21-checks.csv", "docs/benchmarks/1.5.0-beta.21-preview.csv",
    "docs/benchmarks/1.5.0-beta.21-six-node.csv", "docs/benchmarks/1.5.0-beta.21-pan-trace.csv",
    "docs/benchmarks/1.5.0-beta.21-large.csv", "docs/benchmarks/1.5.0-beta.21-portrait-startup.csv",
    "docs/benchmarks/1.5.0-beta.21-chart-order.csv", "docs/benchmarks/1.5.0-beta.21-film-input.csv",
    "docs/benchmarks/1.5.0-beta.20-checks.csv", "docs/benchmarks/1.5.0-beta.20-preview.csv",
    "docs/benchmarks/1.5.0-beta.20-six-node.csv", "docs/benchmarks/1.5.0-beta.20-pan-trace.csv",
    "docs/benchmarks/1.5.0-beta.20-pinned.csv", "docs/benchmarks/1.5.0-beta.20-window-read.csv",
    "docs/benchmarks/1.5.0-beta.20-switch-trace.csv", "docs/benchmarks/1.5.0-beta.20-large.csv",
    "docs/benchmarks/1.5.0-beta.20-portrait-startup.csv", "docs/benchmarks/1.5.0-beta.20-revisit.csv",
    "docs/benchmarks/1.5.0-beta.19-checks.csv", "docs/benchmarks/1.5.0-beta.19-preview.csv",
    "docs/benchmarks/1.5.0-beta.19-six-node.csv", "docs/benchmarks/1.5.0-beta.19-pan-trace.csv",
    "docs/benchmarks/1.5.0-beta.19-pinned.csv", "docs/benchmarks/1.5.0-beta.19-window-read.csv",
    "docs/benchmarks/1.5.0-beta.19-switch-trace.csv",
    "docs/benchmarks/1.5.0-beta.18-checks.csv", "docs/benchmarks/1.5.0-beta.18-preview.csv",
    "docs/benchmarks/1.5.0-beta.18-six-node.csv", "docs/benchmarks/1.5.0-beta.18-pan-trace.csv",
    "docs/benchmarks/1.5.0-beta.18-pinned.csv", "docs/benchmarks/1.5.0-beta.18-window-read.csv",
    "docs/benchmarks/1.5.0-beta.18-switch-trace.csv",
    "docs/benchmarks/1.5.0-beta.17-checks.csv", "docs/benchmarks/1.5.0-beta.17-preview.csv",
    "docs/benchmarks/1.5.0-beta.17-six-node.csv", "docs/benchmarks/1.5.0-beta.17-pan-trace.csv",
    "docs/benchmarks/1.5.0-beta.17-pinned.csv",
    "docs/benchmarks/1.5.0-beta.16-support.csv",
    "docs/benchmarks/1.5.0-beta.16-checks.csv", "docs/benchmarks/1.5.0-beta.16-preview.csv",
    "docs/benchmarks/1.5.0-beta.16-six-node.csv",
    "docs/benchmarks/1.5.0-beta.15-checks.csv", "docs/benchmarks/1.5.0-beta.15-preview.csv",
    "docs/benchmarks/1.5.0-beta.15-six-node.csv",
    "docs/benchmarks/1.5.0-beta.14-checks.csv", "docs/benchmarks/1.5.0-beta.14-preview.csv",
    "docs/benchmarks/1.5.0-beta.14-six-node.csv",
    "docs/benchmarks/1.5.0-beta.13-checks.csv", "docs/benchmarks/1.5.0-beta.13-preview.csv",
    "docs/benchmarks/1.5.0-beta.13-browse.csv", "docs/benchmarks/1.5.0-beta.13-trace.csv",
    "docs/benchmarks/1.5.0-beta.13-six-node.csv", "docs/benchmarks/1.5.0-beta.13-geometry.csv",
    "docs/benchmarks/1.5.0-beta.13-mixed.csv", "docs/benchmarks/1.5.0-beta.13-detail.csv",
    "docs/benchmarks/1.5.0-beta.12-checks.csv", "docs/benchmarks/1.5.0-beta.11-checks.csv",
    "docs/benchmarks/1.5.0-beta.12-preview.csv", "docs/benchmarks/1.5.0-beta.12-six-node.csv",
    "docs/benchmarks/1.5.0-beta.12-browse.csv", "docs/benchmarks/1.5.0-beta.12-trace.csv",
    "docs/benchmarks/1.5.0-beta.11-preview.csv", "docs/benchmarks/1.5.0-beta.11-six-node.csv",
    "docs/benchmarks/1.5.0-beta.11-browse.csv", "docs/benchmarks/1.5.0-beta.11-trace.csv",
    "docs/benchmarks/1.5.0-beta.10-preview.csv", "docs/benchmarks/1.5.0-beta.10-six-node.csv",
    "docs/benchmarks/1.5.0-beta.10-browse.csv",
    "docs/benchmarks/1.5.0-beta.9-browse.csv", "docs/benchmarks/1.5.0-beta.9-device.csv",
    "docs/benchmarks/1.5.0-beta.9-preview.csv", "docs/benchmarks/1.5.0-beta.9-six-node.csv",
    "docs/benchmarks/1.5.0-beta.8-preview.csv", "docs/benchmarks/1.5.0-beta.8-six-node.csv",
    "docs/benchmarks/1.5.0-beta.7-preview.csv", "docs/benchmarks/1.5.0-beta.7-six-node.csv",
    "docs/benchmarks/1.5.0-beta.6-preview.csv", "docs/benchmarks/1.5.0-beta.6-six-node.csv",
    "docs/benchmarks/1.5.0-beta.5-preview.csv", "docs/benchmarks/1.5.0-beta.5-six-node.csv",
    "docs/benchmarks/1.4.2-beta.1-six-node.csv",
    "docs/benchmarks/1.4.1-six-node.csv", "docs/benchmarks/1.4.1-paired.csv",
    "docs/spektrafilm-beta5-mac-handoff.md",
    "docs/spektrafilm-beta6-mac-handoff.md",
    "docs/auto-level-beta7-mac-handoff.md",
    "docs/auto-level-beta8-mac-handoff.md",
}
VENDOR_FILES = {
    "THIRD_PARTY.md", "LICENSE.LibRaw", "LICENSE.rawpy", "LICENSE.zlib",
    "LICENSE.JasPer", "LICENSE.LittleCMS", "LICENSE.libjpeg-turbo.md", "LICENSE.libjpeg-turbo-IJG",
    "LICENSE.LLVM-OpenMP", "LICENSE.ittnotify", "LICENSE.pybind11", "LICENSE.pyexiv2",
    "LICENSE.Brotli", "LICENSE.Exiv2", "LICENSE.Exiv2-XMP", "NOTICE.Exiv2",
    "lcms2/LICENSE", "lcms2/NOTICE.md", "camera_profiles/LICENSE.RAWmakase", "camera_profiles/NOTICE.md",
    "apple_raw/bridge.mm", "apple_raw/build_macos.py",
    "nikon_he/README.md", "nikon_he/bridge.cpp", "nikon_he/build_macos.py", "nikon_he/sony_arw6.patch",
    "nikon_he/LICENSE.Zig", "nikon_he/LICENSE.libcxx", "nikon_he/LICENSE.libcxxabi",
    "nikon_he/LICENSE.libunwind", "nikon_he/LICENSE.mingw-w64", "nikon_he/LICENSE.winpthreads",
}
LIBRAW_SOURCES = {
    "LibRaw-0.22.2-source.tar.gz": "95df0a1e14ada99595632ca4556082fe4653cf74ce21ebdfb2f1d8729cab323d",
    "nikon_he/LibRaw-70513b5-source.tar.gz": "26015c279de35d9bd307876ea36480e1c5efabd4fdbad9e515c643294c2096c5",
}
LITE_FILES = {
    "photo_film.dll", "libphoto_film.dylib", "SpektraFilm.metal",
    "SpektraHanatos2025Spectra.f32", "SpektraOutputGamutCompression.f32",
    "LICENSE.colour-science", "LICENSE.llvm", "LICENSE.mingw-w64",
    "SPEKTRAFILM_LICENSE.txt", "THIRD_PARTY_NOTICES.txt",
    "core-source.tar.gz", "vulkan-source.tar.gz", "build_macos.py", "build_windows.py",
    "extension.patch", "windows.patch", "photo_bridge.mm", "photo_film.def",
    "additional-stock-data.tar.gz", "pack_stock_data.py", "pack_stock_grain.py",
    "stock_grain.toml", "stock_grain_areas.json", "stock-tables.patch",
    "metal-grain.patch", "grain-layout.patch", "grain-support.patch", "viewport.patch", "grain_layout.py", "metal_pipelines.py", "metal_memory.hpp",
    "pipeline-cache.patch", "adaptive-tiles.patch",
    "stock_defaults.json", "bw-stock-model.patch", "frame-resources.patch",
    "dyeworks-eterna-print-filters.json", "NOTICE.md", "CHANGELOG.txt",
}
RETIRED_OFX_FILES = {
    "spektrafilm_ofx", "photo_ofx_host", "photo_ofx_host.exe", "spektrafilm_ofx_engine.py",
    "ofx_config.py", "ofx_node.py", "ofx_schema.py", "ofx_preset.py",
}
STOCK_NOTICES = {
    "Legal/Negs/FOTUFILM_LICENSE.txt", "Legal/Negs/SPEKTRAFILM_LICENSE.txt",
    "Legal/Negs/CHANGELOG.txt", "Legal/Dyeworks/SPEKTRAFILM_LICENSE.txt",
    "Legal/Dyeworks/CHANGELOG.txt",
}
PORTRAIT_MODELS = {
    "face_detection_yunet_2026may.onnx": "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0",
    "face_mesh.onnx": "745935d0686a5772a856382bcabfe4c591b8a38ebc459e7b5e8ae3e00ba44642",
    "selfie.onnx": "c125eedc1cddb964dc9d871e057f4bd81bc9c5410fc390e0cfffddd194a7ff35",
}
ORT_WHEELS = {
    "wheels/onnxruntime-1.24.4-cp313-cp313-win_amd64.whl":
        "3b6ba8b0181a3aa88edab00eb01424ffc06f42e71095a91186c2249415fcff93",
    "wheels/onnxruntime-1.24.4-cp313-cp313-macosx_14_0_arm64.whl":
        "e99a48078baaefa2b50fe5836c319499f71f13f76ed32d0211f39109147a49e0",
}


def verify_raw(package, wheels):
    for name in VENDOR_FILES:
        assert package.read("vendor/" + name).strip(), name
    for name, digest in LIBRAW_SOURCES.items():
        assert hashlib.sha256(package.read("vendor/" + name)).hexdigest() == digest, name
    for project, source in (("rawpy", "rawpy/_rawpy.pyx"), ("pyexiv2", "pyexiv2/lib/exiv2api.cpp")):
        for platform in ("win_amd64.whl", "arm64.whl"):
            wheel, = [w for w in wheels if w.startswith(f"wheels/{project}-") and w.endswith(platform)]
            with zipfile.ZipFile(io.BytesIO(package.read(wheel))) as binding:
                assert binding.read(source).strip(), wheel
                licenses = {PurePosixPath(p).name for p in binding.namelist()
                            if "/LICENSE" in p and binding.read(p).strip()}
                assert "LICENSE" in licenses, wheel
                if project == "rawpy":
                    assert "LICENSE.LibRaw" in licenses, wheel
                    if platform == "win_amd64.whl":
                        assert {"LICENSE.LLVM-OpenMP", "LICENSE.ittnotify"} <= licenses
                        assert {"rawpy/raw_r.dll", "rawpy/libomp.dll"} <= set(binding.namelist())


def verify_portrait(package, wheels):
    """Prevent placeholder model files and incomplete offline installations."""
    for name in ("NOTICE.md", "LICENSE.YuNet", "APACHE.txt"):
        assert package.read("vendor/portrait/" + name).strip(), name
    for name, digest in PORTRAIT_MODELS.items():
        assert hashlib.sha256(package.read("vendor/portrait/" + name)).hexdigest() == digest, name
    for name, digest in ORT_WHEELS.items():
        assert name in wheels, "Missing ONNX Runtime wheel in manifest: " + name
        data = package.read(name)
        assert hashlib.sha256(data).hexdigest() == digest, name
        with zipfile.ZipFile(io.BytesIO(data)) as runtime:
            for notice in ("LICENSE", "Privacy.md", "ThirdPartyNotices.txt"):
                assert runtime.read("onnxruntime/" + notice).strip(), name


def verify_lite(package):
    """Keep both native renderers paired with their build inputs and notices."""
    root = "vendor/spektrafilm/"
    assert "spektrafilm/NOTICE.md" in package.read("vendor/THIRD_PARTY.md").decode()
    assert "10.25039/CIE.DS.xvudnb9b" in package.read(root + "NOTICE.md").decode()
    for name in LITE_FILES:
        assert package.getinfo(root + name).file_size, "Empty Spektrafilm Lite file: " + name
        if "LICENSE" in name or "NOTICES" in name:
            assert package.read(root + name).strip(), "Empty Spektrafilm Lite notice: " + name
    for name, digest in {
        "SpektraHanatos2025Spectra.f32": "d615aaedaf269d07b14a351c0c9d54dc7c1df55e9da5f96246e4a737e0fe320f",
        "SpektraOutputGamutCompression.f32": "d633700344a0e47f6729e14d20418b7048695ea22fecc59dc30f23f66f3956f6",
    }.items():
        assert hashlib.sha256(package.read(root + name)).hexdigest() == digest, name
    # Catch a stale library on either platform before shipping Python bindings
    # that require the new API. Actual symbol lookup is tested inside Blender.
    for name in ("photo_film.dll", "libphoto_film.dylib"):
        library = package.read(root + name)
        if name.endswith(".dylib"):
            assert b"RPE_PLANAR_PRODUCTION_V1" in package.read(root + "SpektraFilm.metal")
            assert b"photo_film_last_command_ms\0" in library, "Rebuild the Metal grain library"
            assert b"photo_film_last_final_dispatches\0" in library, "Rebuild the Metal print pass"
            assert b"photo_film_last_grain_dispatches\0" in library, "Rebuild the Metal preview library"
            assert b"photo_film_last_memory_mode\0" in library, "Rebuild the Metal memory guard"
            assert b"photo_film_render_portrait\0" in library, "Rebuild the portrait memory guard"
        for symbol in ("photo_film_probe", "photo_film_render_parameters",
                       "photo_film_render_batch", "photo_film_render_preview", "photo_film_render_detail", "photo_film_batch_end"):
            assert symbol.encode() + b"\0" in library, f"{name} missing {symbol}"
    archives = {
        "core-source.tar.gz": {"LICENSE.txt", "Legal/THIRD_PARTY_NOTICES.txt",
                               "src/SpektraAppBridge.mm", "src/SpektraMetalRenderer.mm",
                               "shaders/SpektraFilm.metal", "tools/generate_profile_curves.py"},
        "vulkan-source.tar.gz": {"src/SpektraVulkanRenderer.cpp", "src/SpektraVulkanRenderer.h"},
        "additional-stock-data.tar.gz": STOCK_NOTICES,
    }
    for name, required in archives.items():
        with tarfile.open(fileobj=io.BytesIO(package.read(root + name)), mode="r:gz") as archive:
            files = {entry.name for entry in archive if entry.isfile() and entry.size}
            assert required <= files, f"Missing files in {name}: {sorted(required - files)}"
            for path in required:
                assert archive.extractfile(path).read().strip(), f"Empty {path} in {name}"
            if name == "vulkan-source.tar.gz":
                sources = {PurePosixPath(path).name for path in files if path.endswith(".comp")}
                binaries = {PurePosixPath(entry.filename).stem for entry in package.infolist()
                            if entry.filename.startswith(root + "shaders/")
                            and entry.filename.endswith(".comp.spv") and entry.file_size}
                assert sources and sources == binaries, "Vulkan shader sources and binaries must match"


def inspect_file(name, data):
    parts = PurePosixPath(name.lower()).parts
    if PurePosixPath(name).is_absolute() or ".." in parts:
        raise ValueError(f"Invalid archive path: {name}")
    if any(p == ".git" or p in RETIRED_OFX_FILES or p.endswith((".dcp", ".ofx", ".ofx.bundle")) or
           p.startswith(("vcomp", "blender_photo_editor-")) and p.endswith((".dll", ".zip"))
           for p in parts):
        raise ValueError(f"Unexpected distribution file: {name}")
    if name.endswith((".whl", ".zip")):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for entry in archive.infolist():
                if not entry.is_dir():
                    inspect_file(entry.filename, archive.read(entry))
    elif name.endswith((".tar.gz", ".tgz")):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for entry in archive:
                if entry.isfile():
                    inspect_file(entry.name, archive.extractfile(entry).read())


def build(artifact, source):
    with zipfile.ZipFile(artifact) as package:
        paths = set(package.namelist())
        manifest = tomllib.loads(package.read("blender_manifest.toml").decode())
        assert manifest["maintainer"] == "ShawnHu" and manifest["id"] == "raw_photo_editor"
        assert manifest["license"] == ["SPDX:GPL-3.0-or-later"]
        assert package.read("LICENSE.txt").splitlines() == (ROOT / "LICENSE").read_bytes().splitlines()
        wheels = {p.removeprefix("./") for p in manifest["wheels"]}
        assert len(wheels) == 6 and wheels == {p for p in paths if p.endswith(".whl")}
        verify_raw(package, wheels)
        verify_portrait(package, wheels)
        verify_lite(package)
        assert not any(name.startswith("assets/film_presets/") for name in paths), "Retired built-in presets must not ship"
        for name in paths:
            if name.endswith("/"):
                continue
            data = package.read(name)
            assert data == (ROOT / "blender_raw" / name).read_bytes(), name
            inspect_file(name, data)

    # Include new, non-ignored working files before a release commit is made.
    # Keep the existing directory allowlist so dist and local investigation
    # material cannot enter the source archive through this discovery step.
    files = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT
    ).decode().split("\0")
    selected = {p for p in files if (ROOT / p).is_file() and
                (p in ROOT_FILES or p.startswith(("blender_raw/", "tools/", "tests/", ".github/workflows/")))}
    selected.update("blender_raw/" + wheel for wheel in wheels)
    required = {"LICENSE", "tools/build_windows_rawpy.py", "tools/build_macos_metadata.py",
                "tools/convert_face_mesh.py", "tools/convert_selfie.py", "tools/build_workspace_template.py"}
    assert required <= selected, f"Missing source distribution files: {sorted(required - selected)}"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as output:
        for path in sorted(selected):
            data = (ROOT / path).read_bytes()
            inspect_file(path, data)
            output.write(ROOT / path, path)
    with zipfile.ZipFile(source) as archive, zipfile.ZipFile(artifact) as package:
        assert archive.testzip() is None
        for name in paths:
            if not name.endswith("/"):
                assert package.read(name) == archive.read("blender_raw/" + name), name
    print(f"Verified {len(paths)} installer entries and {len(selected)} source files.")
    for path in (artifact, source):
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    build(args.installer, args.source)
