// SPDX-License-Identifier: GPL-3.0-or-later
// Keep the upstream, revision-specific render parameter layout inside C++.
#include "SpektraAppBridge.h"
#include "SpektraProfileCurves.h"
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <exception>
#include <memory>
#include <new>
#ifdef __APPLE__
#include "metal_memory.hpp"
#endif
#ifdef _WIN32
#include <string>
namespace spektrafilm {
bool probeVulkanRenderer(std::string &message);
}

extern "C" int photo_film_probe(char *message, size_t size) {
  try {
    std::string status;
    bool available = spektrafilm::probeVulkanRenderer(status);
    std::snprintf(message, size, "%s", status.c_str());
    return available;
  } catch (const std::exception &failure) {
    std::snprintf(message, size, "%s", failure.what());
  } catch (...) {
    std::snprintf(message, size, "Unexpected error initializing the Vulkan renderer");
  }
  return 0;
}
#elif defined(__APPLE__)
#import <Metal/Metal.h>

// Node menus poll on Blender's main thread. Compile the full shader library
// only when a worker actually renders, preserving compile errors there.
extern "C" int photo_film_probe(char *message, size_t size) {
  @autoreleasepool {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (!device) {
      std::snprintf(message, size, "Metal is not available on this system.");
      return 0;
    }
    if (![device newCommandQueue]) {
      std::snprintf(message, size, "Unable to create Metal command queue.");
      return 0;
    }
    return 1;
  }
}
#endif

struct PhotoFilmEffect {
  const char *name;
  float value;
};

struct PhotoFilmParameter {
  const char *name;
  int32_t kind;
  double value[3];
};

struct PhotoFilmStockCalibration {
  float dirSameLayer[3];
  float dirRed[2];
  float dirGreen[2];
  float dirBlue[2];
  float halationStrength[3];
};

// Return exactly the stock data compiled into this renderer. Keep the C++
// ProfileCurveSet layout private so it can change independently of Blender.
extern "C" const char *photo_film_stock_calibration(int32_t index, PhotoFilmStockCalibration *out) {
  const auto *film = spektrafilm::filmProfileCurves(index);
  if (!film || !out) return nullptr;
  std::copy_n(film->dirGammaSameLayerRgb, 3, out->dirSameLayer);
  std::copy_n(film->dirGammaRToGb, 2, out->dirRed);
  std::copy_n(film->dirGammaGToRb, 2, out->dirGreen);
  std::copy_n(film->dirGammaBToRg, 2, out->dirBlue);
  std::copy_n(film->halationStrength, 3, out->halationStrength);
  return film->type;
}

// One session per isolated serial worker. No pixel pointers survive a call.
// frame-resources.patch releases scratch after every successful synchronous
// readback. Failed sessions are destroyed. Only interactive previews may
// keep the device and pipelines across sizes or changes to the recipe.
struct PhotoFilmSession {
  bool preview = false;
  std::unique_ptr<SpektraRendererHandle, decltype(&SpektraRendererDestroy)> renderer{
      nullptr, SpektraRendererDestroy};
  int width = 0, height = 0;
  double frame = 0;
  SpektraAppRenderParams recipe{};
};

extern "C" void photo_film_batch_end(PhotoFilmSession *session) {
  delete session;
}

// A serial worker can overlap device and pipeline setup with RAW development.
// No frame, pixels or recipe are supplied until the first real render.
extern "C" PhotoFilmSession *photo_film_batch_prepare(int preview) {
#ifdef __APPLE__
  @autoreleasepool
#endif
  {
    try {
      auto state = std::make_unique<PhotoFilmSession>();
      state->preview = preview != 0;
      state->renderer.reset(SpektraRendererCreate());
      if (SpektraRendererIsAvailable(state->renderer.get())) return state.release();
    } catch (...) {
      // Preparation is optional. The normal render reports any persistent error.
    }
    return nullptr;
  }
}

static int render_frame(float *source, float *result, int width, int height,
                        SpektraAppRenderParams &recipe, double frame, char *error, size_t error_size,
                        PhotoFilmSession *session = nullptr, const int32_t *region = nullptr) {
  // Full film simulation requires calibrated, matching material families.
  // Direct scans and Print Only do not use a film/print pairing.
  if (recipe.process == 0) {
    const auto *film = spektrafilm::filmProfileCurves(recipe.film);
    const auto *paper = spektrafilm::paperProfileCurves(recipe.paper);
    if (film && paper && film->monochrome != paper->monochrome) {
      std::snprintf(error, error_size,
                    "Film and print material must both be color or both be black and white");
      return 0;
    }
  }
  if (!source || !result || width <= 0 || height <= 0 || width > INT32_MAX / 16 ||
      uint64_t(width) * height > UINT32_MAX / 16) {
    std::snprintf(error, error_size, "Invalid film buffers or image dimensions exceed the native buffer range");
    return 0;
  }
#ifdef __APPLE__
  @autoreleasepool
#endif
  {
    try {
      // The compositor supplies linear pixels. The upstream Developer owns metering.
      recipe.inputColorSpace = SpektraAppLinearRec709ColorSpace();
      recipe.outputColorSpace = SpektraAppLinearRec709ColorSpace();
      recipe.autoExposure = 0;
      PhotoFilmSession local;
      auto &state = session ? *session : local;
      auto &renderer = state.renderer;
      const bool reuse = renderer && state.width != 0 && state.frame == frame &&
                         (state.preview || (state.width == width && state.height == height &&
                          std::memcmp(&state.recipe, &recipe, sizeof(recipe)) == 0));
      if (!reuse) {
        if (!renderer || state.width != 0) {
          renderer.reset();
          renderer.reset(SpektraRendererCreate());
        }
        state.frame = frame;
        state.recipe = recipe;
      }
      state.width = width;
      state.height = height;
      if (SpektraRendererIsAvailable(renderer.get())) {
        SpektraImageBuffer in{source, width, height, width * 16, 4, 4};
        SpektraImageBuffer out{result, width, height, width * 16, 4, 4};
        if (SpektraRendererRenderRegion(renderer.get(), &in, &out, &recipe, frame, region)) {
          return reuse ? 2 : 1;
        }
      }
      std::snprintf(error, error_size, "%s", SpektraRendererLastError(renderer.get()));
    } catch (const std::exception &failure) {
      std::snprintf(error, error_size, "%s", failure.what());
    } catch (...) {
#ifdef _WIN32
      std::snprintf(error, error_size, "Unexpected error in the Vulkan film renderer");
#else
      std::snprintf(error, error_size, "Unexpected error in the Metal film renderer");
#endif
    }
  }
  return 0;
}

static int render_parameters(PhotoFilmSession *session, float *source, float *result, int width, int height,
                             const PhotoFilmParameter *parameters, size_t count,
                             double frame, char *error, size_t error_size, const int32_t *region = nullptr) {
  auto recipe = SpektraAppMakeDefaultRenderParams();
  for (size_t i = 0; i < count; ++i) {
    const auto &p = parameters[i];
    const auto *v = p.value;
    int applied = 0;
    switch (p.kind) {
      case SpektraAppParamKindInt:
      case SpektraAppParamKindChoice:
      case SpektraAppParamKindFilmStock:
      case SpektraAppParamKindPrintPaper:
        applied = SpektraAppSetIntParam(&recipe, p.name, static_cast<int32_t>(v[0]));
        break;
      case SpektraAppParamKindBool:
        applied = SpektraAppSetBoolParam(&recipe, p.name, v[0] != 0.0);
        break;
      case SpektraAppParamKindDouble:
        applied = SpektraAppSetDoubleParam(&recipe, p.name, v[0]);
        break;
      case SpektraAppParamKindDouble2:
      case SpektraAppParamKindDouble3:
        applied = SpektraAppSetDouble3Param(&recipe, p.name, v[0], v[1], v[2]);
        break;
    }
    if (!applied) {
      std::snprintf(error, error_size, "Unsupported native film parameter: %s", p.name);
      return 0;
    }
  }
  return render_frame(source, result, width, height, recipe, frame, error, error_size, session, region);
}

extern "C" int photo_film_render_parameters(float *source, float *result, int width, int height,
                                            const PhotoFilmParameter *parameters, size_t count,
                                            double frame, char *error, size_t error_size) {
  return render_parameters(nullptr, source, result, width, height, parameters, count, frame, error, error_size);
}

// Status 1 creates a renderer, 2 reuses it. An error always invalidates the session.
static int render_session(bool preview, PhotoFilmSession **slot, float *source, float *result,
                          int width, int height, const PhotoFilmParameter *parameters,
                          size_t count, double frame, char *error, size_t error_size,
                          const int32_t *region = nullptr) {
  if (!slot) return 0;
  std::unique_ptr<PhotoFilmSession> state(*slot ? *slot : new (std::nothrow) PhotoFilmSession);
  *slot = nullptr;
  if (!state) {
    std::snprintf(error, error_size, "Cannot allocate film session");
    return 0;
  }
  if (state->preview != preview) state->renderer.reset();
  state->preview = preview;
  int status = render_parameters(state.get(), source, result, width, height, parameters, count, frame,
                                 error, error_size, region);
  if (status) *slot = state.release();
  return status;
}

extern "C" int photo_film_render_batch(PhotoFilmSession **slot, float *source, float *result,
                                      int width, int height, const PhotoFilmParameter *parameters,
                                      size_t count, double frame, char *error, size_t error_size) {
  return render_session(false, slot, source, result, width, height, parameters, count, frame, error, error_size);
}

#ifdef __APPLE__
// Same session and input layout as a normal export, with a scoped hint
// about live memory from the upstream portrait compositor.
extern "C" int photo_film_render_portrait(PhotoFilmSession **slot, float *source, float *result,
                                         int width, int height, const PhotoFilmParameter *parameters,
                                         size_t count, double frame, char *error, size_t error_size) {
  photo_film::PortraitScope scope;
  return photo_film_render_batch(slot, source, result, width, height, parameters, count, frame, error, error_size);
}
#endif

// Preview workers rebuild the complete parameter block on every edit. The
// shared bridge clears all per-frame scratch before returning from a render.
extern "C" int photo_film_render_preview(PhotoFilmSession **slot, float *source, float *result,
                                        int width, int height, const PhotoFilmParameter *parameters,
                                        size_t count, double frame, char *error, size_t error_size) {
#ifdef __APPLE__
  photo_film::FullPreviewScope scope;
#endif
  return render_session(true, slot, source, result, width, height, parameters, count, frame, error, error_size);
}

// One synchronous preview crop. The origin is relative to the top-left
// pixel of the source EXR. No crop state is retained in a session.
extern "C" int photo_film_render_detail(PhotoFilmSession **slot, float *source, float *result,
                                       int width, int height, const PhotoFilmParameter *parameters,
                                       size_t count, double frame, char *error, size_t error_size,
                                       const int32_t *region) {
  if (!region) return 0;
  return render_session(true, slot, source, result, width, height, parameters, count, frame,
                        error, error_size, region);
}

// Preserve the scalar C entry points used by earlier versions of the node.
extern "C" int photo_film_render_effects(float *source, float *result, int width, int height,
                                         int film, int paper, float exposure, float print_exposure,
                                         int grain, int halation, double frame, const PhotoFilmEffect *effects,
                                         size_t effect_count, char *error, size_t error_size) {
  auto recipe = SpektraAppMakeDefaultRenderParams();
  if (film >= 0) recipe.film = film;
  if (paper >= 0) recipe.paper = paper;
  recipe.filmExposureEv = exposure;
  recipe.printExposureEv = print_exposure;
  recipe.grainEnabled = grain;
  recipe.halationEnabled = halation;
  for (size_t i = 0; i < effect_count; ++i) {
    const auto &effect = effects[i];
    if (!SpektraAppSetDoubleParam(&recipe, effect.name, effect.value) &&
        !SpektraAppSetIntParam(&recipe, effect.name, static_cast<int32_t>(effect.value))) {
      std::snprintf(error, error_size, "Unknown native effect parameter: %s", effect.name);
      return 0;
    }
  }
  return render_frame(source, result, width, height, recipe, frame, error, error_size);
}

extern "C" int photo_film_render(float *source, float *result, int width, int height,
                                 int film, int paper, float exposure, float print_exposure,
                                 int grain, int halation, double frame, char *error, size_t error_size) {
  return photo_film_render_effects(source, result, width, height, film, paper, exposure, print_exposure,
                                   grain, halation, frame, nullptr, 0, error, error_size);
}
