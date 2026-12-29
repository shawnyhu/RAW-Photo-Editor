# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the generated Metal allocation plan without a GPU. Run with Python 3 and C++17."""
from pathlib import Path
import runpy
import subprocess
import tarfile
from tempfile import TemporaryDirectory


VENDOR = Path(__file__).resolve().parents[1] / "blender_raw/vendor/spektrafilm"


def renderer(folder):
    """Apply the same renderer hunks as build_macos.py, without generating the stock data."""
    path = folder / "SpektraMetalRenderer.mm"
    with tarfile.open(VENDOR / "core-source.tar.gz") as archive:
        path.write_bytes(archive.extractfile("src/SpektraMetalRenderer.mm").read())
    for name in ("extension.patch", "bw-stock-model.patch", "viewport.patch", "metal-grain.patch"):
        diff = (VENDOR / name).read_text().split("+++ b/src/SpektraMetalRenderer.mm\n")[1]
        hunks = diff.split("\n--- a/")[0].split("\ndiff --git")[0]
        subprocess.run(["patch", "-s", str(path)], input=hunks.rstrip("\n") + "\n", text=True, check=True)
    transform = runpy.run_path(str(VENDOR / "metal_pipelines.py"))["transform"]
    return transform(path.read_text())


def allocation_code(source):
    """Compile the actual allocation expressions, using integer handles in place of MTLBuffers."""
    def block(start, end):
        left = source.index("    id<MTLBuffer> " + start + " =")
        right = source.index("    id<MTL" + end, left)
        return source[left:right].replace("id<MTLBuffer>", "int")

    assert "if (grainControlsPath && !reuseDir)" in source
    planes = source.index("    const uint32_t grainPlanes =")
    sizes = source.index("    const NSUInteger grainLayerBytes =", planes)
    return (source[planes:source.index(";", planes) + 1] + "\n" +
            source[sizes:source.index("    const float pixelSizeUm =", sizes)] +
            block("dirLogRawBuffer", "Texture> dirTailSourceTexture") +
            block("grainLayerBufferA", "Buffer> grainSynthesisTargetHalfBuffer"))


PROBE = r"""
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <set>
#include <vector>
using NSUInteger = uint64_t;
namespace photo_film { uint64_t scratchSaved; }
struct Pool {
  std::vector<uint64_t> sizes{0};
  uint64_t bytes = 0;
  int gpuScratchBuffer(uint64_t n, const char*) {
    sizes.push_back(n);
    bytes += n;
    return int(sizes.size()) - 1;
  }
};
void check(uint32_t planes) {
  constexpr int nil = 0;
  constexpr int width = 7008, height = 4672;
  constexpr NSUInteger bufferBytes = NSUInteger(width) * height * 4 * sizeof(float);
  // Production stores just the active planes. Synthesis always uses twelve.
  const struct { bool grainSublayersEnabled; uint32_t grainProfileLayerCount; }
    kernelParams{planes != 3, planes == 12 ? 4u : 3u};
  for (int flags = 0; flags < 1024; ++flags) {
    const bool dirPath = flags & 1, directDirBaselinePath = dirPath && (flags & 2);
    const bool dirBlurPath = dirPath && (flags & 4), dirTailPath = dirBlurPath && (flags & 8);
    const bool dirTailMpsPath = dirTailPath && !(flags & 16);
    const bool grainLayerBlurPath = flags & 32, grainMicroBlurPath = flags & 64;
    const bool grainFinalBlurPath = flags & 128, grainControlsPath = flags & 256;
    const bool productionGrainPath = flags & 512, grainSynthesisPath = !productionGrainPath;
    const bool previewGrainFromDensityPath = false, floatGrainSynthesisTargetPath = grainSynthesisPath;
    uint64_t baseline = 0;
    for (bool protect : {false, true}) {
      Pool pool;
      auto impl_ = &pool;
      photo_film::scratchSaved = 0;
      // ALLOCATIONS
      assert(grainPlanes == (productionGrainPath ? planes : 12u));
      assert(grainLayerBytes == NSUInteger(width) * height * grainPlanes * sizeof(float));
      assert(dirCorrectionBufferBBytes == bufferBytes * (dirTailPath && !dirTailMpsPath ? 3 : 1));
      if (!protect) baseline = pool.bytes;
      assert(pool.bytes + photo_film::scratchSaved == baseline);
      assert((photo_film::scratchSaved > 0) == (protect && directDirBaselinePath && productionGrainPath));
      if (!productionGrainPath || !directDirBaselinePath) continue;
      auto distinct = [&](std::initializer_list<int> ids) {
        std::set<int> live;
        for (int id : ids) if (id) assert(live.insert(id).second);
      };
      assert(pool.sizes[dirCorrectionBufferB] >= (dirBlurPath ? dirCorrectionBufferBBytes : 0));
      assert(pool.sizes[dirCorrectionBufferC] >= (dirTailPath ? bufferBytes : 0));
      assert(pool.sizes[grainLayerBufferA] >= grainLayerBytes);
      assert(pool.sizes[grainLayerBufferB] >= (grainLayerBlurPath ? grainLayerBytes : 0));
      assert(grainMicroBufferA && grainDensityBufferA);
      assert(bool(grainMicroBufferB) == grainMicroBlurPath);
      assert(bool(grainDensityBufferB) == (grainFinalBlurPath || grainControlsPath));
      assert(bool(grainBaseDensityBuffer) == grainControlsPath);
      if (protect && grainControlsPath) assert(grainBaseDensityBuffer == dirDensityBufferA);
      // Storage must be distinct throughout each overlapping lifetime.
      distinct({dirLogRawBuffer, dirDensityBufferA, dirCorrectionBufferA, dirCorrectionBufferB, dirCorrectionBufferC});
      distinct({dirDensityBufferA, grainLayerBufferA});
      distinct({grainBaseDensityBuffer, grainLayerBufferA, grainLayerBufferB});
      distinct({grainBaseDensityBuffer, grainLayerBufferA, grainMicroBufferA, grainMicroBufferB});
      distinct({grainBaseDensityBuffer, grainLayerBufferA, grainMicroBufferA, grainDensityBufferA});
      distinct({grainBaseDensityBuffer, grainDensityBufferA, grainDensityBufferB});
    }
  }
}

int main() {
  for (uint32_t planes : {3u, 9u, 12u}) check(planes);
}
"""


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        probe = folder / "plan.cpp"
        probe.write_text(PROBE.replace("// ALLOCATIONS", allocation_code(renderer(folder))))
        subprocess.run(["c++", "-std=c++17", str(probe), "-o", str(folder / "plan")], check=True)
        subprocess.run([str(folder / "plan")], check=True)
    print("PASS Metal scratch sizes, lifetimes and savings for 3, 9 and 12 planes (3072 paired checks)")
