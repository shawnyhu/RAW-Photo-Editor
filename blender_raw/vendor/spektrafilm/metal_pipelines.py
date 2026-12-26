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
    return "#include <stdexcept>\n" + source[:start] + "\n  try {" + body + '''
  } catch (const std::runtime_error &failure) {
    impl_->lastError = failure.what();
    return false;
  }''' + source[end:]


if __name__ == "__main__":
    renderer = Path("src/SpektraMetalRenderer.mm")
    renderer.write_text(transform(renderer.read_text()))
