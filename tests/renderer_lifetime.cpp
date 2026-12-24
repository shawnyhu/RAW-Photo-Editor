// SPDX-License-Identifier: GPL-3.0-or-later
// Compare the shipped one-shot bridge with a retained renderer. Link against
// the shipped native library and the matching header from core-source.tar.gz.
#include "SpektraAppBridge.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <memory>
#include <string>
#include <stdexcept>
#include <vector>

extern "C" int photo_film_render(float *, float *, int, int, int, int, float, float,
                                 int, int, double, char *, size_t);

using Clock = std::chrono::steady_clock;

static double elapsed(Clock::time_point start) {
  return std::chrono::duration<double>(Clock::now() - start).count();
}

static void compare(SpektraRendererRef handle, int width, int height, float gain, float exposure, int film = -1) {
  std::vector<float> chart(4 * width * height, 1.0f);
  for (int i = 0; i < width * height; ++i) {
    chart[4*i] = .01f + .9f * (i % width) / width;
    chart[4*i+1] = .01f + .9f * (i / width) / height;
    chart[4*i+2] = .2f;
    for (int c = 0; c < 3; ++c) chart[4*i+c] *= gain;
  }
  std::vector<float> base(chart.size()), repeat(chart.size());
  char error[2048] = {};
  auto start = Clock::now();
  if (!photo_film_render(chart.data(), base.data(), width, height, film, -1,
                         exposure, 0, 0, 0, 1, error, sizeof(error))) {
    throw std::runtime_error(error);
  }
  std::printf("BRIDGE %d %d gain %.2f film %d EV %.2f single_s %.6f\n",
              width, height, gain, film, exposure, elapsed(start));
  auto params = SpektraAppMakeDefaultRenderParams();
  if (film >= 0) params.film = film;
  params.filmExposureEv = exposure;
  params.printExposureEv = 0;
  params.grainEnabled = params.halationEnabled = params.autoExposure = 0;
  params.inputColorSpace = params.outputColorSpace = SpektraAppLinearRec709ColorSpace();
  SpektraImageBuffer in{chart.data(), width, height, width * 16, 4, 4};
  SpektraImageBuffer out{repeat.data(), width, height, width * 16, 4, 4};
  for (int n = 0; n < 3; ++n) {
    std::fill(repeat.begin(), repeat.end(), NAN);
    start = Clock::now();
    if (!SpektraRendererRender(handle, &in, &out, &params, 1)) {
      throw std::runtime_error(SpektraRendererLastError(handle));
    }
    double seconds = elapsed(start);
    float diff = 0;
    for (size_t i = 0; i < base.size(); ++i) {
      if (!std::isfinite(base[i]) || !std::isfinite(repeat[i])) {
        throw std::runtime_error("Non-finite pixel");
      }
      diff = std::max(diff, std::abs(base[i] - repeat[i]));
    }
    std::printf("REUSE %d %d %d seconds %.6f max_diff %.9g\n", width, height, n, seconds, diff);
    std::fflush(stdout);
    if (diff > 1e-5f) throw std::runtime_error("Pixel mismatch");
  }
}

int main(int argc, char **argv) {
  try {
    auto start = Clock::now();
    std::unique_ptr<SpektraRendererHandle, decltype(&SpektraRendererDestroy)> handle(
        SpektraRendererCreate(), SpektraRendererDestroy);
    if (!handle || !SpektraRendererIsAvailable(handle.get())) throw std::runtime_error("No renderer");
    std::printf("CREATE seconds %.6f\n", elapsed(start));
    // The extension bakes Developer exposure into RGB and sends neutral film EV.
    compare(handle.get(), 128, 96, 1, 0);
    compare(handle.get(), 960, 640, 1, 0);
    compare(handle.get(), 128, 96, 1.5f, 0);
    bool switched = false;
    for (uint32_t i = 0; i < SpektraAppFilmCount(); ++i) {
      if (std::string(SpektraAppFilmName(i)) == "kodak_portra_800") {
        compare(handle.get(), 128, 96, 1, 0, i);
        switched = true;
        break;
      }
    }
    if (!switched) throw std::runtime_error("Missing film stock");
    compare(handle.get(), 128, 96, 1, 0);
    // Separate diagnostic for the scalar compatibility API. This exposure
    // control is never set by the current Blender node.
    if (argc > 1 && std::string(argv[1]) == "--legacy-ev")
      compare(handle.get(), 128, 96, 1, .5f);
    std::puts("PASS native renderer lifetime experiment");
  } catch (const std::exception &error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
  }
}
