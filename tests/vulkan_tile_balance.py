# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the shipped Vulkan tile planner without a GPU. Requires Python 3, git and g++."""
import os
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory


VENDOR = Path(__file__).resolve().parents[1] / "blender_raw/vendor/spektrafilm"


def renderer(folder):
    """Apply the Windows build's renderer hunks to the distributed source."""
    path = folder / "src/SpektraVulkanRenderer.cpp"
    path.parent.mkdir()
    with tarfile.open(VENDOR / "vulkan-source.tar.gz") as archive:
        path.write_bytes(archive.extractfile("src/SpektraVulkanRenderer.cpp").read())
    for patch in ("bw-stock-model", "windows", "viewport", "grain-support", "pipeline-cache", "adaptive-tiles"):
        subprocess.run(["git", "apply", "--no-index", "--include=src/SpektraVulkanRenderer.cpp",
                        VENDOR / (patch + ".patch")], cwd=folder, check=True)
    return path.read_text()


def probe(source):
    def block(start, stop):
        left = source.index(start)
        return source[left:source.index(stop, left)]

    # Use the CPU Vulkan branch with simulated Windows memory counters.
    # No Vulkan SDK, physical device or real image allocations are needed.
    helpers = (block("std::string envString(", "\n}") + "\n}\n" +
               block("uint32_t envTileDimension(", "  // Without live VRAM").replace("#if defined(_WIN32)", "#if 1") +
               "  return false;\n}\n" + block("uint32_t balancedTileCenter(", "float filmFormatLongEdgeMm("))
    source = source[source.index("bool VulkanRenderer::Impl::renderTiledBootstrap("):]
    plan = (block("  uint32_t centerTileWidth =", "  const float pitch =") +
            block("  auto growTileForOverlap =", "  const bool halationBoostMilestoneEnabled ="))
    loop = block("  uint32_t tileIndex = 0u;", "      if (workingWidth <= 0")
    return PROBE.replace("// HELPERS", helpers).replace("// PLAN", plan).replace("// LOOP", loop)


PROBE = r"""
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <string>

constexpr uint64_t MiB = 1ull << 20;
using VkPhysicalDevice = int;
constexpr int VK_PHYSICAL_DEVICE_TYPE_CPU = 4;
struct VkPhysicalDeviceProperties {
  struct { uint32_t maxStorageBufferRange = 128u << 20; } limits;
  int deviceType = VK_PHYSICAL_DEVICE_TYPE_CPU;
} physicalDeviceProperties;
struct MEMORYSTATUSEX {
  uint32_t dwLength;
  uint64_t ullAvailPhys, ullAvailPageFile;
};
uint64_t available = 8192 * MiB;
bool GlobalMemoryStatusEx(MEMORYSTATUSEX *info) {
  info->ullAvailPhys = info->ullAvailPageFile = available;
  return true;
}
// HELPERS

enum class GrainModel { Production };
struct {
  bool grainEnabled = true, cameraDiffusionEnabled = false, printDiffusionEnabled = false;
  bool halationEnabled = false, scannerEnabled = false;
  float dirCouplersAmount = 1.f;
  GrainModel grainModel = GrainModel::Production;
} params;
struct Backend { uint64_t transientBudgetBytes = 8192 * MiB; } device;

bool check(int32_t fullWidth, int32_t fullHeight, unsigned cols = 0, unsigned rows = 0,
           uint32_t overlap = 320) {
  const int32_t x = 37, y = -51;  // Include a non-zero crop origin.
  const struct { int32_t x1, y1, x2, y2; } window{x, y, x + fullWidth, y + fullHeight};
  const int physicalDevice = 0;
  const uint32_t diffusionGroupSize = 3;
  auto backend = &device;
  std::string lastError;
  // PLAN
  if (cols) assert(tileColumns == cols && tileRows == rows);
  uint32_t visited = 0;
  int32_t nextX = x, nextY = y, rowStart = y;
  uint64_t area = 0;
  // LOOP
      // Every row covers exactly the output rectangle, left to right.
      if (tileX == 0) {
        assert(centerY0 == nextY);
        rowStart = nextY;
        nextY = centerY1;
      }
      assert(centerY0 == rowStart && centerY1 == nextY && centerX0 == nextX);
      nextX = centerX1;
      if (tileX + 1 == tileColumns) {
        assert(nextX == window.x2);
        nextX = window.x1;
      }
      assert(centerWidth > 0 && centerHeight > 0);
      area += uint64_t(centerWidth) * centerHeight;
      ++visited;

      // Only the image boundary can shorten a filter's support.
      assert(workingX0 == std::max(x, centerX0 - int(overlap)));
      assert(workingY0 == std::max(y, centerY0 - int(overlap)));
      assert(workingX1 == std::min(window.x2, centerX1 + int(overlap)));
      assert(workingY1 == std::min(window.y2, centerY1 + int(overlap)));
      assert(uint64_t(workingWidth) * workingHeight <= pixelsPerBuffer);
      if (borderX || borderY) {
        assert((centerX0 - x) % 16 == 0 && (centerY0 - y) % 16 == 0);
        assert(workingWidth <= int(workingWidthLimit) && workingHeight <= int(workingHeightLimit));
      }
    }
  }
  assert(nextY == window.y2 && area == uint64_t(fullWidth) * fullHeight);
  assert(visited == plannedTileCount && visited == tileIndex);
  return true;
}

int main(int argc, char **argv) {
  if (argc == 3) {
    assert(check(3600, 2400, std::atoi(argv[1]), std::atoi(argv[2])));
    return 0;
  }
  assert(check(3600, 2400, 3, 2) && check(2400, 3600, 2, 3));
  assert(check(3583, 2227, 3, 2) && check(2227, 3583, 2, 3));
  assert(check(6048, 4032, 6, 4));
  for (int n = 1; n <= 65536; ++n) {
    assert(check(n, 2400) && check(3600, n));
  }

  // The intermediate limits admit the previous adaptive grid only.
  device.transientBudgetBytes = 1100 * MiB;
  assert(check(3600, 2400, 4, 3));
  device.transientBudgetBytes = 512 * MiB;
  assert(check(3600, 2400, 8, 4));
  device.transientBudgetBytes = 8192 * MiB;
  available = 1536 * MiB;
  assert(check(3600, 2400, 8, 4));
  available = 8192 * MiB;
  auto &limit = physicalDeviceProperties.limits.maxStorageBufferRange;
  limit = 110 * MiB;
  assert(check(3600, 2400, 4, 3));
  limit = 64 * MiB;
  assert(check(3600, 2400));
  limit = 16 * MiB;
  assert(!check(3600, 2400));
  limit = 128 * MiB;
  for (bool *flag : {&params.scannerEnabled, &params.halationEnabled,
                     &params.cameraDiffusionEnabled, &params.printDiffusionEnabled}) {
    *flag = true;
    assert(check(3600, 2400, 8, 4));
    *flag = false;
  }
  assert(check(3600, 2400, 4, 3, 384));
}
"""


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        cpp = folder / "plan.cpp"
        cpp.write_text(probe(renderer(folder)))
        exe = folder / ("plan.exe" if os.name == "nt" else "plan")
        subprocess.run(["g++", "-std=c++17", "-O2", str(cpp), "-o", str(exe)], check=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("SPEKTRAFILM_VULKAN_TILE_")}
        subprocess.run([exe], env=env, check=True)
        for width, height, cols, rows in ((700, 0, 6, 4), (0, 451, 8, 6), (700, 451, 6, 6)):
            overrides = {"SPEKTRAFILM_VULKAN_TILE_" + name: str(value)
                         for name, value in (("WIDTH", width), ("HEIGHT", height)) if value}
            subprocess.run([exe, str(cols), str(rows)], env={**env, **overrides}, check=True)
    print("PASS Vulkan tile coverage, edge support, alignment, storage, memory and manual dimensions")
