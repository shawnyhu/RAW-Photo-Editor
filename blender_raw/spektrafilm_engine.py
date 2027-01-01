# SPDX-License-Identifier: GPL-3.0-or-later
"""Straight linear Rec.709 float RGB interface to the native film renderer."""
import ctypes as ct
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import json
from math import isfinite
from numbers import Integral, Real
from pathlib import Path
import platform
import sys
from threading import Thread
import tomllib
from typing import NamedTuple

import numpy as np

if __package__:
    from .film_effects import BY_KEY
else:
    from film_effects import BY_KEY


class _Descriptor(ct.Structure):
    _fields_ = [(name, ct.c_char_p) for name in ("name", "label", "group", "option_set")] + [
        ("kind", ct.c_int32), ("visibility", ct.c_int32), ("default_int", ct.c_int32),
        ("defaults", ct.c_double * 3), ("minimum", ct.c_double), ("maximum", ct.c_double)]


class _Parameter(ct.Structure):
    _fields_ = [("name", ct.c_char_p), ("kind", ct.c_int32), ("values", ct.c_double * 3)]


class _StockCalibration(ct.Structure):
    _fields_ = [("dirGammaSameLayerRgb", ct.c_float * 3), ("dirGammaRToGb", ct.c_float * 2),
                ("dirGammaGToRb", ct.c_float * 2), ("dirGammaBToRg", ct.c_float * 2),
                ("halationStrength", ct.c_float * 3)]


class FilmCalibration(NamedTuple):
    reversal: bool
    parameters: dict


# SpektraAppParamKind from the pinned native app bridge.
_SECTIONS = ("ints", "bools", "doubles", "vectors", "vectors", "ints", "ints", "ints")
HOST_PARAMETERS = frozenset(("autoExposure", "autoExposureMethod", "rawWhiteBalanceMode",
                             "rawTemperature", "rawTint", "rawLensCorrection",
                             "inputColorSpace", "outputRole", "outputColorSpace"))

# Stock calibration from the pinned source's tools/generate_profile_curves.py,
# _dir_coupler_defaults(). The app bridge otherwise keeps its negative-film
# defaults when a slide stock is selected, which folds the DIR exposure curve.
# Keep explicit preset matrices intact, including individual channel groups.
_SLIDE_DIR_DEFAULTS = {
    "kodak_ektachrome_100": ((0.12, 0.08, 0.06), (0.12, 0.06), (0.08, 0.06), (0.06, 0.06)),
    "kodak_kodachrome_64": ((0.12, 0.08, 0.06), (0.12, 0.06), (0.08, 0.06), (0.06, 0.06)),
    "fujifilm_velvia_100": ((0.108, 0.072, 0.054), (0.108, 0.054), (0.072, 0.054), (0.054, 0.054)),
    "fujifilm_provia_100f": ((0.156, 0.104, 0.078), (0.156, 0.078), (0.104, 0.078), (0.078, 0.078)),
}
_DIR_MATRIX_PARAMETERS = ("dirGammaSameLayerRgb", "dirGammaRToGb", "dirGammaGToRb", "dirGammaBToRg")


@lru_cache(maxsize=1)
def _library():
    if sys.platform == "win32" and platform.machine().lower() in {"amd64", "x86_64"}:
        filename = "photo_film.dll"
    elif sys.platform == "darwin" and platform.machine() == "arm64":
        filename = "libphoto_film.dylib"
    else:
        raise RuntimeError("Spektrafilm requires Windows x64 with Vulkan or an Apple Silicon Mac")
    path = Path(__file__).resolve().parent / "vendor" / "spektrafilm" / filename
    if not path.is_file():
        raise RuntimeError(f"Missing Spektrafilm library {filename}. Reinstall the extension.")
    try:
        lib = ct.CDLL(str(path))
        render_params = lib.photo_film_render_parameters
        lib.photo_film_probe.argtypes = [ct.c_char_p, ct.c_size_t]
        lib.photo_film_probe.restype = ct.c_int
        render_batch = lib.photo_film_render_batch
        render_preview = lib.photo_film_render_preview
        end_batch = lib.photo_film_batch_end
    except OSError as error:
        raise RuntimeError(f"Cannot load Spektrafilm: {error}") from error
    except AttributeError as error:
        raise RuntimeError("Restart Blender to load the updated Spektrafilm engine") from error
    for name in ("Film", "Paper"):
        count = getattr(lib, f"SpektraApp{name}Count")
        count.argtypes, count.restype = [], ct.c_uint32
        label = getattr(lib, f"SpektraApp{name}Name")
        label.argtypes, label.restype = [ct.c_uint32], ct.c_char_p
    lib.SpektraAppParamCount.argtypes, lib.SpektraAppParamCount.restype = [], ct.c_uint32
    lib.SpektraAppParamAt.argtypes = [ct.c_uint32]
    lib.SpektraAppParamAt.restype = ct.POINTER(_Descriptor)
    render_params.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_int, ct.c_int,
                              ct.POINTER(_Parameter), ct.c_size_t, ct.c_double, ct.c_char_p, ct.c_size_t]
    render_params.restype = ct.c_int
    for fn in (render_batch, render_preview):
        fn.argtypes = [ct.POINTER(ct.c_void_p), *render_params.argtypes]
        fn.restype = ct.c_int
    if portrait := getattr(lib, "photo_film_render_portrait", None):
        portrait.argtypes, portrait.restype = render_batch.argtypes, ct.c_int
    if detail := getattr(lib, "photo_film_render_detail", None):
        detail.argtypes = [*render_preview.argtypes, ct.POINTER(ct.c_int32)]
        detail.restype = ct.c_int
    end_batch.argtypes, end_batch.restype = [ct.c_void_p], None
    if prepare := getattr(lib, "photo_film_batch_prepare", None):
        prepare.argtypes, prepare.restype = [ct.c_int], ct.c_void_p
    return lib


def record_metal_timings(timings):
    """Read the completed call's thread-local counters without issuing GPU work."""
    if sys.platform != "darwin":
        return
    try:
        lib = _library()
    except (AttributeError, OSError, RuntimeError):
        return
    for name, kind in (("command_ms", ct.c_double), ("gpu_ms", ct.c_double), ("setup_ms", ct.c_double),
                       ("scratch_allocated_bytes", ct.c_uint64), ("scratch_saved_bytes", ct.c_uint64),
                       ("memory_mode", ct.c_int), ("grain_dispatches", ct.c_int), ("final_dispatches", ct.c_int),
                       ("max_command_ms", ct.c_double), ("max_gpu_ms", ct.c_double),
                       ("max_grain_command_ms", ct.c_double), ("max_grain_gpu_ms", ct.c_double),
                       ("slowest_pass", ct.c_char_p)):
        try:
            getter = getattr(lib, "photo_film_last_" + name)
            getter.argtypes, getter.restype = [], kind
            value = getter()
        except (AttributeError, OSError, RuntimeError, TypeError, ct.ArgumentError):
            continue  # Older libraries can lack individual diagnostic symbols.
        if name == "slowest_pass" and isinstance(value, bytes) and value:
            timings["metal_slowest_pass"] = value.decode('ascii', errors='replace')
        # A zero GPU duration means the device supplied no timestamps.
        if isinstance(value, (float, int)) and isfinite(value) and value >= 0:
            timings["metal_mode" if name == "memory_mode" else "metal_" + name] = value


def _metal_resource_error(folder):
    # Check the pinned renderer's expected byte counts without reading the
    # tables or compiling shaders while Blender draws the node menu.
    for name, expected in (("SpektraFilm.metal", None),
                           ("SpektraHanatos2025Spectra.f32", 11_943_936),
                           ("SpektraOutputGamutCompression.f32", 1_872)):
        path = folder / name
        size = path.stat().st_size if path.is_file() else 0
        if not size or (expected is not None and size != expected):
            return f"Missing or invalid {name}. Reinstall the extension."
    return ""


class BackendInfo(NamedTuple):
    error: str = ""
    vulkan_device: str = ""


@lru_cache(maxsize=1)
def backend_info():
    """Cache the existing native availability check, including its Vulkan selection."""
    try:
        lib = _library()
        if sys.platform == "darwin":
            error = _metal_resource_error(Path(lib._name).parent)
            if error:
                return BackendInfo(error)
        message = ct.create_string_buffer(2048)
        if not lib.photo_film_probe(message, len(message)):
            return BackendInfo(message.value.decode(errors="replace") or "No compatible film renderer")
        # The Windows probe uses the renderer's own device selector and returns
        # VkPhysicalDeviceProperties.deviceName on success. Metal returns no name.
        if sys.platform == "win32":
            return BackendInfo(vulkan_device=message.value.decode(errors="replace").strip())
    except (AttributeError, OSError, RuntimeError) as error:
        return BackendInfo(str(error) or "No compatible film renderer")
    return BackendInfo()


def backend_error():
    """A missing GPU must leave ordinary RAW editing available."""
    return backend_info().error


# Preserve the cache reset hook used by the device startup benchmark.
backend_error.cache_clear = backend_info.cache_clear


_batch = ContextVar("film_render_batch", default=None)


class _Batch:
    """One serial worker owns one renderer. Export has stricter reuse rules."""
    def __init__(self):
        self.handle = ct.c_void_p()
        self.created = self.reused = self.scan_hits = 0
        self.scans = ()
        self.preview = False
        self._preparing = None

    def prepare(self, *, preview=False):
        """Isolated serial workers only. Overlap native startup with input capture."""
        if self._preparing is not None or self.handle.value:
            return
        prepare = getattr(_library(), "photo_film_batch_prepare", None)
        if prepare is None:
            return

        def initialize():
            # No bpy or image access. A null handle falls back to normal setup.
            self.handle.value = prepare(preview)

        thread = Thread(target=initialize, name="Film device setup")
        try:
            thread.start()
        except RuntimeError:
            return  # No thread available. Render synchronously as usual.
        self._preparing = thread

    def finish_prepare(self):
        if self._preparing is not None:
            self._preparing.join()
            self._preparing = None

    def reset(self):
        self.finish_prepare()
        if self.handle.value:
            _library().photo_film_batch_end(self.handle)
            self.handle.value = None


@contextmanager
def export_session():
    """Keep ordinary RAW exports independent of the availability of Lite."""
    batch = _Batch()
    token = _batch.set(batch)
    try:
        yield batch
    finally:
        _batch.reset(token)
        batch.reset()


@contextmanager
def preview_session():
    """Reuse pipelines across Fit, detail, drafts and the settled preview."""
    with export_session() as batch:
        batch.preview = True
        yield batch


@lru_cache(maxsize=1)
def stocks():
    """Identifiers follow the bundled native profile tables, in engine order."""
    lib = _library()
    return (tuple(lib.SpektraAppFilmName(i).decode() for i in range(lib.SpektraAppFilmCount())),
            tuple(lib.SpektraAppPaperName(i).decode() for i in range(lib.SpektraAppPaperCount())))


def default_film():
    return stocks()[0][_descriptors()["film"].default_int]


@lru_cache(maxsize=1)
def _stock_catalog():
    path = Path(__file__).resolve().parent / "vendor" / "spektrafilm" / "stock_defaults.json"
    catalog = json.loads(path.read_bytes())
    if catalog.get("version") != 1:
        raise ValueError("Unsupported bundled stock defaults")
    return catalog


def stock_defaults(film):
    """Source-backed settings for an explicit stock choice, never a file-load migration."""
    stock = film or default_film()
    try:
        return _stock_catalog()["films"][stock]
    except KeyError as error:
        raise ValueError(f"Unknown film stock {stock!r}") from error


def compatible_papers(film):
    """Keep native ordering while excluding uncalibrated mixed color/silver paths."""
    stock = film or default_film()
    stock_defaults(stock)
    papers = _stock_catalog()["papers"]
    return tuple(paper for paper in stocks()[1] if stock in papers[paper]["compatible_films"])


def validate_stock_pair(film, paper, process=0):
    if process != 0:
        return
    stock = film or default_film()
    material = paper or stocks()[1][_descriptors()["paper"].default_int]
    if material not in compatible_papers(stock):
        raise ValueError(f"{stock} and {material} are not a calibrated Film/Print pair; "
                         "choose a compatible print material or scan the film directly")


@lru_cache(maxsize=1)
def _stock_grain_table():
    folder = Path(__file__).resolve().parent / "vendor" / "spektrafilm"
    with (folder / "stock_grain.toml").open("rb") as file:
        presets = tomllib.load(file)
    areas = json.loads((folder / "stock_grain_areas.json").read_bytes())
    return presets, areas


@lru_cache(maxsize=256)
def added_stock_calibration(film):
    """Read the new stock's polarity and defaults from its compiled spectral record.

    The first twenty entries retain the historical RNA defaults used by saved
    nodes and legacy presets. New film IDs are appended after them on both GPUs.
    """
    if not film:
        return None
    try:
        index = stocks()[0].index(film)
    except (ValueError, OSError, RuntimeError):
        return None
    if index < 20:
        return None
    if index >= 56:
        record = stock_defaults(film)
        return FilmCalibration(record["type"] == "positive", dict(record["parameters"]))
    read = _library().photo_film_stock_calibration
    read.argtypes = [ct.c_int32, ct.POINTER(_StockCalibration)]
    read.restype = ct.c_char_p
    result = _StockCalibration()
    polarity = read(index, ct.byref(result))
    if polarity not in (b"negative", b"positive"):
        raise ValueError(f"Invalid calibration for film stock {film!r}")
    parameters = {name: tuple(getattr(result, name)) for name, _kind in _StockCalibration._fields_}
    table, areas = _stock_grain_table()
    grain = table["defaults"]["color"][polarity.decode()] | table.get(film, {})
    # Lite multiplies the single editable area by separate RGB factors.
    # Their product equals the area derived from the stock RMS and curves.
    area = sum(areas[film]) / 3
    parameters["grainParticleAreaUm2"] = area
    parameters["grainParticleScale"] = tuple(channel / area for channel in areas[film])
    for key, source in (("grainUniformity", "uniformity"), ("grainDensityMin", "density_min"),
                        ("grainParticleScaleLayers", "particle_scale_sublayers")):
        parameters[key] = tuple(grain[source])
    return FilmCalibration(polarity == b"positive", parameters)


def is_slide(film):
    calibration = added_stock_calibration(film)
    return calibration.reversal if calibration else film in _SLIDE_DIR_DEFAULTS


def dir_defaults(film):
    calibration = added_stock_calibration(film)
    if calibration:
        return {key: calibration.parameters[key] for key in _DIR_MATRIX_PARAMETERS}
    values = _SLIDE_DIR_DEFAULTS.get(film, tuple(BY_KEY[key].default for key in _DIR_MATRIX_PARAMETERS))
    return dict(zip(_DIR_MATRIX_PARAMETERS, values))


def known_dir_calibration(values):
    """Identify a complete stock-default matrix without guessing a preset's name."""
    for stock in ("", *_SLIDE_DIR_DEFAULTS):
        defaults = dir_defaults(stock)
        if all(key in values and len(values[key]) == len(expected)
               and all(abs(a - b) <= 1e-6 for a, b in zip(values[key], expected))
               for key, expected in defaults.items()):
            return defaults
    return None


@lru_cache(maxsize=1)
def _descriptors():
    lib = _library()
    entries = (lib.SpektraAppParamAt(i).contents for i in range(lib.SpektraAppParamCount()))
    return {entry.name.decode(): entry for entry in entries}


def validate_parameter(name, value, section=None):
    """Check the preset type and native range before forwarding it to the renderer."""
    param = _descriptors().get(name)
    if param is None:
        raise ValueError(f"Unknown Spektrafilm parameter {name!r}")
    kind = param.kind
    expected = _SECTIONS[kind]
    if section is not None and section != expected:
        raise ValueError(f"{name} belongs in {expected}")
    if expected == "bools":
        valid = isinstance(value, bool)
    elif expected == "ints":
        valid = isinstance(value, Integral) and not isinstance(value, bool)
    elif expected == "doubles":
        valid = isinstance(value, Real) and not isinstance(value, bool)
    else:
        valid = (isinstance(value, (list, tuple)) and len(value) == kind - 1
                 and all(isinstance(v, Real) and not isinstance(v, bool) for v in value))
    if not valid:
        raise ValueError(f"Invalid {expected} value for {name}")
    minimum, maximum = param.minimum, param.maximum
    if kind in (6, 7):
        maximum = len(stocks()[kind - 6]) - 1
    values = value if expected == "vectors" else (value,)
    # RNA rounds float properties to single precision on assignment.
    for number in values:
        if not (minimum - max(1, abs(minimum)) * 1e-7 <= number <= maximum + max(1, abs(maximum)) * 1e-7
                and isfinite(number)):
            raise ValueError(f"{name} must be between {minimum:g} and {maximum:g}")
    return kind


def validate_dimensions(width, height):
    """Check the native RGBA row stride and buffer size before allocating pixels."""
    if min(height, width) <= 0 or width * 16 >= 2**31 or width * height > (2**32 - 1) // 16:
        raise ValueError("Image dimensions exceed the film renderer's supported buffer range")


def _frame_size(pixels, channels):
    if pixels.ndim != 3 or pixels.shape[2] != channels:
        raise ValueError(f"Spektrafilm expects an H × W × {channels} image")
    height, width = pixels.shape[:2]
    validate_dimensions(width, height)
    return height, width


def render(rgb, **recipe):
    """Render a full RGB frame, preserving the film scan in linear Rec.709 encoding."""
    height, width = _frame_size(rgb, 3)
    rgba = np.empty((height, width, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    rgba[..., 3] = 1
    return render_rgba(rgba, **recipe)[..., :3]


def render_rgba(rgba, *, film="", paper="", exposure=0.0, print_exposure=0.0,
                grain=False, grain_model=None, halation=False, frame=0.0, effects=None, parameters=None,
                _draft=False, _tile=None, _portrait=False):
    """Native buffers contain contiguous float32, straight RGB and an opaque fourth channel."""
    height, width = _frame_size(rgba, 4)
    if rgba.dtype != np.float32 or not rgba.flags.c_contiguous:
        raise ValueError("Expected a contiguous float32 RGBA buffer")
    batch = _batch.get()
    if _tile is not None:
        supported = grain_model == 1 if grain else sys.platform == 'darwin'
        if not (_draft and batch and batch.preview and supported):
            raise ValueError("Unsupported local Film preview or session")
        if len(_tile) != 4 or not all(type(n) is int for n in _tile):
            raise ValueError("Expected full frame dimensions and a top-left crop origin")
        full_width, full_height, left, top = _tile
        validate_dimensions(full_width, full_height)
        if not (0 <= left <= full_width - width and 0 <= top <= full_height - height):
            raise ValueError("Film preview crop is outside the full image")
    settings = dict(parameters or {})
    if HOST_PARAMETERS.intersection(settings):
        raise ValueError("The compositor and Raw Developer own color encoding, RAW decode and metering")
    for name, value in (effects or {}).items():
        if name not in BY_KEY:
            raise ValueError(f"Unknown Spektrafilm effect parameter {name!r}")
        settings[name] = value
    # Accept legacy recipes but always send neutral film and print EV.
    settings.update(filmExposureEv=0.0, printExposureEv=0.0,
                    grainEnabled=grain, halationEnabled=halation)
    if grain_model is not None:
        settings["grainModel"] = grain_model
    for key, identifier, choices in zip(("film", "paper"), (film, paper), stocks()):
        if identifier:
            if identifier not in choices:
                raise ValueError(f"Unknown {key} stock {identifier!r}; choose a stock from the list")
            settings[key] = choices.index(identifier)
    for key in ("film", "paper"):
        if key in settings:
            validate_parameter(key, settings[key])
    validate_stock_pair(stocks()[0][settings.get("film", _descriptors()["film"].default_int)],
                        stocks()[1][settings.get("paper", _descriptors()["paper"].default_int)],
                        settings.get("process", 0))
    if "film" in settings and settings.get("process", 0) != 2:
        validate_parameter("film", settings["film"])
        stock = stocks()[0][settings["film"]]
        if calibration := added_stock_calibration(stock):
            for name, value in calibration.parameters.items():
                settings.setdefault(name, value)
        else:
            for name, value in zip(_DIR_MATRIX_PARAMETERS, _SLIDE_DIR_DEFAULTS.get(stock, ())):
                settings.setdefault(name, value)
    values = []
    for name, value in settings.items():
        kind = validate_parameter(name, value)
        components = value if kind in (3, 4) else (value,)
        values.append(_Parameter(name.encode("ascii"), kind, (ct.c_double * 3)(*components)))
    params = (_Parameter * len(values))(*values)
    out = np.empty_like(rgba)
    error = ct.create_string_buffer(2048)
    args = (rgba.ctypes.data, out.ctypes.data, width, height, params, len(params), frame, error, len(error))
    if batch is None:
        status = _library().photo_film_render_parameters(*args)
    else:
        if batch.preview:
            fn = _library().photo_film_render_preview
            if _tile is not None:
                fn = getattr(_library(), "photo_film_render_detail", None)
                if fn is None:
                    raise RuntimeError("Restart Blender to enable local Film previews")
                args = (*args, (ct.c_int32 * 4)(*_tile))
        else:
            fn = _library().photo_film_render_batch
            if _portrait and grain and grain_model == 1 and not _draft and width * height >= 8_000_000:
                fn = getattr(_library(), 'photo_film_render_portrait', fn)
        batch.finish_prepare()
        status = fn(ct.byref(batch.handle), *args)
        batch.created += status == 1
        batch.reused += status == 2
    if not status:
        raise RuntimeError(error.value.decode(errors="replace") or "Spektrafilm rendering failed")
    return out
