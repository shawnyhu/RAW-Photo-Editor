// SPDX-License-Identifier: GPL-3.0-or-later
// RAW Photo Editor modification, 2026-12-29. No changes to shader inputs.
#pragma once
#include <cstdint>
#include <string>
#ifdef __APPLE__
#include <mach/mach.h>
#endif

namespace photo_film {
// One synchronous call per thread. Expose the actual path to installed tests.
inline thread_local int lastMemoryMode = 0;

// Scope a full preview to this call, never to the shared renderer.
// Keep detail crops and exports on their original dispatch paths.
inline thread_local bool fullPreview = false;
struct FullPreviewScope {
  const bool previous = fullPreview;
  FullPreviewScope() { fullPreview = true; }
  ~FullPreviewScope() { fullPreview = previous; }
};

// Align both buffer offsets to 256 bytes even with odd image widths.
// Keep the original threadgroup phase for all supported shapes.
inline uint32_t grainRows(uint32_t width) {
  constexpr uint32_t alignment = 64u;
  constexpr uint32_t target = 2000000u;
  return width && target / width >= alignment
    ? target / width / alignment * alignment : alignment;
}

// Only the synchronous export of an already captured, masked portrait
// may include compositor memory in the scratch decision. Never persist
// this hint in a renderer shared by consecutive photographs.
inline thread_local bool portrait = false;
struct PortraitScope {
  const bool previous = portrait;
  PortraitScope() { portrait = true; }
  ~PortraitScope() { portrait = previous; }
};

inline uint64_t processFootprint() {
#ifdef __APPLE__
  task_vm_info_data_t info{};
  mach_msg_type_number_t count = TASK_VM_INFO_COUNT;
  if (task_info(mach_task_self(), TASK_VM_INFO, reinterpret_cast<task_info_t>(&info), &count)
      == KERN_SUCCESS && count >= TASK_VM_INFO_REV1_COUNT) return info.phys_footprint;
#endif
  return 0;  // No usable reading. Preserve the existing per-image policy.
}

inline bool portraitPressure(uint64_t pixels, uint64_t budget, uint64_t footprint) {
  // 12 MP Eterna Production requires 256 scratch bytes per pixel before
  // reuse. Only charge this estimate for an actual portrait grain pass.
  if (!portrait || pixels < 8000000 || !budget || !footprint) return false;
  return footprint >= budget || pixels > (budget - footprint) / 256;
}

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
           std::string &error, Render render, Release release, uint64_t footprint = 0) {
    const bool protect = !external && (needsSharedScratch(pixels, budget) ||
                                      portraitPressure(pixels, budget, footprint) ||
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
