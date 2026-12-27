# SPDX-License-Identifier: GPL-3.0-or-later
"""Build only the Metal compute states needed by the current Film session."""
from pathlib import Path
import re

# Prepare the usual density, print and Production grain paths during development.
# Other effects resolve on first use, under the existing per-renderer mutex.
COMMON = """
    frameConstants filteredEnlargerResponse halationRawExposure
    dirBaseline dirBlurX dirBlurY dirRedevelop
    productionGrainLayersFromDensity grainLayerBlurX grainLayerBlurY
    grainMicroSource grainMicroBlurX grainMicroBlurY grainResolveDensity
    grainApplyControls printRawFromFilmDensity printDensityFromPrintRaw
    profilePrintScanFromDensity finalFromFilmDensity
""".split()

FACTORY = '''
  id<MTLLibrary> filmLibrary = nil;
  id<MTLComputePipelineState> buildState(NSString *name) {
    NSError *error = nil;
    id<MTLFunction> function = [filmLibrary newFunctionWithName:name];
    if (!function) throw std::runtime_error(std::string("Missing Metal kernel ") + [name UTF8String]);
    id<MTLComputePipelineState> state = [device newComputePipelineStateWithFunction:function error:&error];
    if (!state) throw std::runtime_error(error ? [[error localizedDescription] UTF8String] : "Metal pipeline creation failed");
    pipelineNames[(__bridge const void *)state] = [name UTF8String];
    return state;
  }
'''


def memory_guard(source, body):
    """Scope Metal residency limits to one synchronous render under the render mutex."""
    member = '  bool preferPrivateScratch = true;'
    timing = 'externalMetal ? std::string("off") : impl_->passTimingMode;'
    failure = 'NSError *error = [commandBuffer error];'
    split = '      [encoder endEncoding];\n      [commandBuffer commit];'
    if (source.count(member) != 1 or body.count(timing) != 1 or body.count(failure) != 4
            or body.count(split) != 1):
        raise ValueError("Unexpected Metal command submission or scratch layout")
    source = source.replace(member, member + '\n  photo_film::MemoryPolicy memoryPolicy;')
    body = body.replace(timing, '''externalMetal ? std::string("off") :
      (protect ? std::string("split") : impl_->passTimingMode);''')
    body = body.replace(failure, failure + '''
          if (error && [error.domain isEqualToString:MTLCommandBufferErrorDomain] &&
              error.code == MTLCommandBufferErrorOutOfMemory) exhausted = true;''')
    # A failed split dispatch must not leave a closed encoder bound.
    body = body.replace(split, split.replace('      [commandBuffer', '      encoder = nil;\n      [commandBuffer'))
    body = '''
    const uint64_t pixels = static_cast<uint64_t>(width) * height;
    const bool external = gExternalMetalBufferContext && gExternalMetalBufferContext->active;
    const uint64_t budget = pixels > 16000000 ? [impl_->device recommendedMaxWorkingSetSize] : 0;
    return impl_->memoryPolicy.run(pixels, budget, external, impl_->preferPrivateScratch,
      impl_->lastError, [&](bool protect, bool &exhausted) -> bool {''' + body + '''
      }, [&]() { impl_->releaseTransientResources(); });'''
    return source, body


def transform(source):
    start = source.index("      auto makePipeline = ")
    end = source.index("      const HanatosSpectraLutInfo &hanatos", start)
    names = dict(re.findall(r'(\w+Pipeline) = makePipeline\(@"(\w+)"\);', source[start:end]))
    if len(names) != 111 or source[start:end].count("= makePipeline(") != len(names):
        raise ValueError("Unexpected Metal kernel list")
    factory = FACTORY
    for member, kernel in names.items():
        factory += f'''  id<MTLComputePipelineState> get_{member}() {{
    if (!{member}) {member} = buildState(@"{kernel}");
    return {member};
  }}
'''
    warm = "".join(f"        get_{name}Pipeline();\n" for name in COMMON)
    source = source[:start] + '''      filmLibrary = library;
      try {
''' + warm + '''      } catch (const std::runtime_error &failure) {
        lastError = failure.what();
        filmLibrary = nil;
        return;
      }
''' + source[end:]
    source = source.replace("  Impl() {", factory + "  Impl() {", 1)
    start = source.index("bool MetalRenderer::isAvailable() const {")
    end = source.index("\n}", start)
    source = source[:start] + '''bool MetalRenderer::isAvailable() const {
  return impl_ && impl_->device && impl_->commandQueue && impl_->filmLibrary &&
    !impl_->hanatosSpectraData.empty() && !impl_->outputGamutCompressionData.empty();''' + source[end:]
    lock = "  std::lock_guard<std::mutex> renderLock(impl_->renderMutex);"
    start = source.index(lock, source.index("bool MetalRenderer::render(")) + len(lock)
    end = source.index("\n}\n\nbool MetalRenderer::renderMetalBuffers(", start)
    body = source[start:end]
    # Grain resolve reads exactly these RGB planes. Keep the 12-float pixel
    # stride and every shader intact, including the separate Synthesis path.
    dispatch = "dispatch3DDepth(pipeline, 12u, estimatedBytes"
    if body.count(dispatch) != 1:
        raise ValueError("Unexpected Metal grain dispatch")
    body = body.replace(dispatch, """const uint32_t planes = productionGrainPath
        ? (kernelParams.grainSublayersEnabled ? 3u * kernelParams.grainProfileLayerCount : 3u)
        : 12u;
      dispatch3DDepth(pipeline, planes, estimatedBytes""")
    if set(re.findall(r'impl_->(\w+Pipeline)\b', body)) != names.keys() - {"textureToBufferPipeline"}:
        raise ValueError("Unexpected Metal pipeline references")
    body = re.sub(r'impl_->(\w+Pipeline)\b', r'impl_->get_\1()', body)
    prefix, body = memory_guard(source[:start], body)
    return '''#include <stdexcept>
#include "metal_memory.hpp"
extern "C" int photo_film_last_memory_mode() { return photo_film::lastMemoryMode; }
''' + prefix + "\n  try {" + body + '''
  } catch (const std::runtime_error &failure) {
    impl_->lastError = failure.what();
    return false;
  }''' + source[end:]


if __name__ == "__main__":
    renderer = Path("src/SpektraMetalRenderer.mm")
    renderer.write_text(transform(renderer.read_text()))
