// SPDX-License-Identifier: GPL-3.0-or-later
// c++ -std=c++17 tests/metal_memory.cpp -o /tmp/metal-policy && /tmp/metal-policy
#include "../blender_raw/vendor/spektrafilm/metal_memory.hpp"
#include <cassert>
#include <cstdio>
#include <stdexcept>

int main() {
  using namespace photo_film;
  constexpr uint64_t hosted = 5010800640ULL;
  static_assert(sizeof(float) == 4);
  assert(!needsSharedScratch(12000000, hosted));
  assert(!needsSharedScratch(16000000, hosted));
  assert(needsSharedScratch(24000000, hosted));
  assert(needsSharedScratch(7008 * 4672, hosted));
  assert(!needsSharedScratch(24000000, 12ULL << 30));
  assert(!needsSharedScratch(20000000, 0));
  assert(needsSharedScratch(24000000, 0));
  MemoryPolicy policy;
  std::string error;
  bool preferPrivate = true;
  int count = 0, released = 0;
  auto release = [&]() { ++released; };
  auto check = [&](bool expected, uint64_t pixels, bool external = false) {
    int attempts = 0;
    auto render = [&](bool split, bool &) {
      ++attempts;
      assert(split == expected && preferPrivate != split);
      return true;
    };
    assert(policy.run(pixels, hosted, external, preferPrivate, error, render, release));
    assert(attempts == 1 && preferPrivate && lastMemoryMode == int(expected));
  };
  check(false, 12000000);
  check(true, 24000000);
  check(false, 12000000);
  check(false, 24000000, true);
  constexpr uint64_t footprint = 3400ULL << 20;
  assert(!portraitPressure(12000000, hosted, footprint));
  {
    PortraitScope scope;
    assert(!portraitPressure(12000000, 0, footprint));
    assert(!portraitPressure(12000000, hosted, 0));
    assert(!portraitPressure(12000000, hosted, 940ULL << 20));
    assert(!portraitPressure(12000000, 12ULL << 30, footprint));
    assert(!portraitPressure(7999999, hosted, hosted));
    assert(portraitPressure(12000000, hosted, footprint));
    assert(portraitPressure(12000000, hosted, hosted + 1));
    for (bool external : {false, true}) {
      assert(policy.run(12000000, hosted, external, preferPrivate, error,
                        [&](bool split, bool &) { return split == !external && preferPrivate == external; },
                        release, footprint));
      assert(preferPrivate && !policy.learned && lastMemoryMode == int(!external));
    }
  }
  assert(!portraitPressure(12000000, hosted, footprint));
  check(false, 12000000);
  auto recover = [&](bool split, bool &oom) {
    ++count;
    if (!split) {
      error = "localized Metal failure";
      oom = true;
      return false;
    }
    assert(!preferPrivate && released == 1 && error.empty());
    return true;
  };
  assert(policy.run(12000000, hosted, false, preferPrivate, error, recover, release));
  assert(count == 2 && released == 1 && lastMemoryMode == 2 && preferPrivate);
  check(true, 12000000);
  check(false, 6000000);
  for (std::string message : {"Unable to allocate DIR coupler Metal buffers.",
                              "kIOGPUCommandBufferCallbackErrorOutOfMemory",
                              "Invalid parameters"}) {
    count = released = 0;
    auto fail = [&](bool, bool &) { ++count; error = message; return false; };
    assert(!policy.run(5000000, hosted, false, preferPrivate, error, fail, release));
    assert(count == (message == "Invalid parameters" ? 1 : 2));
    assert(released == count - 1 && preferPrivate && error == message);
    count = released = 0;
    assert(!policy.run(24000000, hosted, false, preferPrivate, error, fail, release));
    assert(count == 1 && released == 0 && preferPrivate);
  }
  try {
    policy.run(24000000, hosted, false, preferPrivate, error,
               [](bool, bool &) -> bool { throw std::runtime_error("interrupted"); }, release);
    assert(false);
  } catch (const std::runtime_error &) {
    assert(preferPrivate);
  }
  std::puts("PASS Metal budget selection, single retry, error propagation and restoration");
}
