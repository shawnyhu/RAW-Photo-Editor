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
    for name in ("extension.patch", "bw-stock-model.patch"):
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
    return (block("dirLogRawBuffer", "Texture> dirTailSourceTexture") +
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
int main() {
  constexpr int nil = 0;
  constexpr NSUInteger bufferBytes = 7008ULL * 4672 * 16, grainLayerBytes = 3 * bufferBytes;
  for (int flags = 0; flags < 1024; ++flags) {
    const bool dirPath = flags & 1, directDirBaselinePath = dirPath && (flags & 2);
    const bool dirBlurPath = dirPath && (flags & 4), dirTailPath = dirBlurPath && (flags & 8);
    const NSUInteger dirCorrectionBufferBBytes = dirTailPath && (flags & 16) ? grainLayerBytes : bufferBytes;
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
      if (!protect) baseline = pool.bytes;
      assert(pool.bytes + photo_film::scratchSaved == baseline);
      assert((photo_film::scratchSaved > 0) == (protect && directDirBaselinePath && productionGrainPath));
      if (!productionGrainPath || !directDirBaselinePath) continue;
      auto distinct = [&](std::initializer_list<int> ids) {
        std::set<int> live;
        for (int id : ids) if (id) assert(live.insert(id).second);
      };
      assert(pool.sizes[dirCorrectionBufferB] >= (dirBlurPath ? dirCorrectionBufferBBytes : 0));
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
"""


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        probe = folder / "plan.cpp"
        probe.write_text(PROBE.replace("// ALLOCATIONS", allocation_code(renderer(folder))))
        subprocess.run(["c++", "-std=c++17", str(probe), "-o", str(folder / "plan")], check=True)
        subprocess.run([str(folder / "plan")], check=True)
    print("PASS Metal scratch sizes, lifetime separation and saved bytes for 1024 paired configurations")
