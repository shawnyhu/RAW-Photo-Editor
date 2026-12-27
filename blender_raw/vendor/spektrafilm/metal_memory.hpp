// SPDX-License-Identifier: GPL-3.0-or-later
// RAW Photo Editor modification, 2026-12-27. No changes to shader inputs.
#pragma once
#include <cstdint>
#include <string>

namespace photo_film {
// One synchronous call per thread. Expose the actual path to installed tests.
inline thread_local int lastMemoryMode = 0;

inline bool needsSharedScratch(uint64_t pixels, uint64_t budget) {
  // Approximate a full Production render: two 12-float grain planes plus
  // twelve RGBA float surfaces for I/O, DIR, blur and grain resolution.
  // The device's recommendation is guidance. Actual usage varies by recipe.
  constexpr uint64_t bytesPerPixel = (2 * 12 + 12 * 4) * sizeof(float);
  return pixels > 16000000 && (budget ? pixels > budget / bytesPerPixel : pixels >= 24000000);
}

struct MemoryPolicy {
  bool learned = false;
  // The export bridge replaces the renderer when dimensions or recipe change.
  // Never carry an allocation failure into a smaller frame.
  uint64_t learnedPixels = 0;

  template<class Render, class Release>
  bool run(uint64_t pixels, uint64_t budget, bool external, bool &preferPrivate,
           std::string &error, Render render, Release release) {
    const bool protect = !external && (needsSharedScratch(pixels, budget) ||
                                      (learned && pixels >= learnedPixels));
    const bool original = preferPrivate;
    struct Restore {
      bool &target;
      bool value;
      ~Restore() { target = value; }
    } restore{preferPrivate, original};

    bool exhausted = false;
    lastMemoryMode = protect ? 1 : 0;
    if (protect) preferPrivate = false;
    if (render(protect, exhausted)) return true;
    if (protect || external) return false;
    // Only native allocation failures and command-buffer OOMs are retryable.
    if (!exhausted && error.find("kIOGPUCommandBufferCallbackErrorOutOfMemory") == std::string::npos &&
        error.compare(0, 19, "Unable to allocate ") != 0) return false;

    // The first command buffer has completed and its autorelease pool drained.
    // Preserve the immutable source, frame and recipe. Never retry a retry.
    release();
    error.clear();
    lastMemoryMode = 2;
    preferPrivate = false;
    if (!render(true, exhausted)) return false;
    learned = true;
    learnedPixels = pixels;
    return true;
  }
};
} // namespace photo_film
