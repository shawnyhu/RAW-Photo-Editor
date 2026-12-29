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


def reuse_dir_scratch(body):
    """Overlay consecutive FP32 passes only when each command completes synchronously."""
    # A new kernel or changed ordering needs a fresh buffer lifetime audit.
    sequence = (
        'dispatch2D(impl_->dirBaselinePipeline);',
        'dispatch2D(impl_->dirRedevelopPipeline);',
        'encodeProductionGrainLayersFromDensity(dirDensityBufferA);',
        'encodeSaveGrainBaseDensity(dirDensityBufferA);',
        'encodeGrainLayerBlur();', 'encodeGrainMicrostructure();',
        'dispatch2D(impl_->grainResolveDensityPipeline);',
        'encodeFinalFilmDensityOrPrintDiffusion(encodeBlurGrainDensity(grainDensityBufferA));',
    )
    end = 0
    for step in sequence:
        end = body.index(step, end) + len(step)

    def change(before, after):
        nonlocal body
        if body.count(before) != 1:
            raise ValueError(f"Unexpected Metal scratch code: {before}")
        body = body.replace(before, after)

    # DIR B/C die after redevelop. Allocate them large enough for the subsequent
    # Production layer planes. No change to per-pixel stride or active channels.
    anchor = '    id<MTLBuffer> dirCorrectionBufferB ='
    change(anchor, '''    const bool reuseDir = protect && directDirBaselinePath && productionGrainPath;
    const bool shareLayerA = reuseDir && dirBlurPath;
    const bool shareLayerB = reuseDir && dirTailPath && grainLayerBlurPath;
    const NSUInteger dirBSize = shareLayerA ? std::max(dirCorrectionBufferBBytes, grainLayerBytes) : dirCorrectionBufferBBytes;
    const NSUInteger dirCSize = shareLayerB ? std::max(bufferBytes, grainLayerBytes) : bufferBytes;
''' + anchor)
    change('dirCorrectionBufferBBytes, "DIR correction B"', 'dirBSize, "DIR correction B"')
    change('bufferBytes, "DIR correction C"', 'dirCSize, "DIR correction C"')

    # Micro blur Y consumes micro B before resolve writes density A. Resolve
    # consumes micro A before controls or density blur write density B.
    # The original DIR density stays untouched until the controls read it.
    for label, size, condition, prior, saved in (
        ('layer A', 'grainLayerBytes', 'shareLayerA', 'dirCorrectionBufferB', 'dirCorrectionBufferBBytes'),
        ('layer B', 'grainLayerBytes', 'shareLayerB', 'dirCorrectionBufferC', 'bufferBytes'),
        ('micro A', 'bufferBytes', 'reuseDir', 'dirCorrectionBufferA', 'bufferBytes'),
        ('micro B', 'bufferBytes', 'reuseDir', 'dirLogRawBuffer', 'bufferBytes'),
        ('density A', 'bufferBytes', 'reuseDir', 'dirLogRawBuffer', 'bufferBytes'),
        ('density B', 'bufferBytes', 'reuseDir', 'dirCorrectionBufferA', 'bufferBytes'),
        ('base density', 'bufferBytes', 'reuseDir', 'dirDensityBufferA', 'bufferBytes'),
    ):
        alloc = f'impl_->gpuScratchBuffer({size}, "grain {label}")'
        change(alloc, f'({condition} ? (photo_film::scratchSaved += {saved}, {prior}) : {alloc})')
    change('if (grainControlsPath) {\n        encodeCopyBuffer(baseDensityBuffer, grainBaseDensityBuffer);',
           'if (grainControlsPath && !reuseDir) {\n        encodeCopyBuffer(baseDensityBuffer, grainBaseDensityBuffer);')
    # Only the protected synchronous path has completed the previous GPU
    # command at these boundaries. These objects were made by gpuScratch*
    # and are discarded by releaseTransientResources at the end of the call.
    # Never discard source, destination, borrowed textures or base density
    # still needed by grain amount/saturation controls.
    produce = sequence[2] + '\n        ' + sequence[3]
    change(produce, '''if (portrait && reuseDir && useSplitPassTiming && !encodeFailed && dirTailMpsPath) {
          [dirTailSourceTexture setPurgeableState:MTLPurgeableStateEmpty];
          [dirTailBlurTexture setPurgeableState:MTLPurgeableStateEmpty];
        }
        ''' + produce + '''
        if (portrait && reuseDir && useSplitPassTiming && !encodeFailed && !grainControlsPath)
          [dirDensityBufferA setPurgeableState:MTLPurgeableStateEmpty];''')
    change('dispatch3D(impl_->grainLayerBlurYPipeline);', '''dispatch3D(impl_->grainLayerBlurYPipeline);
        if (portrait && reuseDir && useSplitPassTiming && !encodeFailed)
          [grainLayerBufferB setPurgeableState:MTLPurgeableStateEmpty];''')
    change(sequence[6], sequence[6] + '''
      if (portrait && reuseDir && useSplitPassTiming && !encodeFailed)
        [grainLayerBufferA setPurgeableState:MTLPurgeableStateEmpty];''')
    return body


def group_portrait_passes(body):
    """Submit adjacent Metal kernels together up to a resource lifetime boundary."""
    def change(before, after):
        nonlocal body
        if body.count(before) != 1:
            raise ValueError("Unexpected Metal synchronization point: " + before)
        body = body.replace(before, after)

    # Only defer dispatches that are strictly interior to a stage. All
    # operations that can end a render or retire scratch still commit and
    # synchronously finish. Unknown kernels keep the per-pass barrier.
    change('double splitCommandMs = 0.0;', '''double splitCommandMs = 0.0;
    const bool groupPortrait = portrait && reuseDir && pixels <= 16000000 &&
      useSplitPassTiming && impl_->passTimingMode == "off" && directFinalEncodePath &&
      !printDiffusionPath && (!dirTailPath || dirTailMpsPath);
    bool pendingPortrait = false;''')
    change('if (!useSplitPassTiming || encodeFailed) {', '''if (groupPortrait && !encodeFailed && passIndex < impl_->diagnostics.passes.size()) {
        const auto &name = impl_->diagnostics.passes[passIndex].name;
        // End at DIR blur Y, DIR redevelopment, Production layers, layer
        // blur Y, grain resolve, density blur Y and the final color pass.
        pendingPortrait = name == "spektrafilm_frame_constants" ||
          name == "spektrafilm_filtered_enlarger_response" ||
          name == "spektrafilm_dir_baseline" || name == "spektrafilm_dir_blur_x" ||
          name == "spektrafilm_buffer_to_texture" || name == "spektrafilm_dir_tail_mps_accumulate" ||
          name == "spektrafilm_grain_layer_blur_x" || name == "spektrafilm_grain_microstructure_source" ||
          name == "spektrafilm_grain_micro_blur_x" || name == "spektrafilm_grain_micro_blur_y" ||
          name == "spektrafilm_grain_density_blur_x" || name == "spektrafilm_grain_apply_controls";
        if (pendingPortrait) return;
      }
      if (!useSplitPassTiming || encodeFailed) {''')
    # MPS uses its own encoder. Continue encoding it in order, on the
    # same command buffer, exactly as on the ordinary non-split path.
    change('if (useSplitPassTiming) {\n              [commandBuffer commit];',
           'if (useSplitPassTiming && !groupPortrait) {\n              [commandBuffer commit];')
    # Guard the final boundary even if a future render path ends earlier.
    end = '    if (useSplitPassTiming) {\n      if (encoder) {'
    change(end, '''    if (pendingPortrait) {
      finishSplitTimedPass(impl_->diagnostics.passes.size(), PerfClock::now());
      if (encodeFailed) return false;
    }
''' + end)
    return body.replace('[commandBuffer commit];', '++photo_film::submits; [commandBuffer commit];')


def memory_guard(source, body):
    """Scope Metal residency limits to one synchronous render under the render mutex."""
    member = '  bool preferPrivateScratch = true;'
    timing = 'externalMetal ? std::string("off") : impl_->passTimingMode;'
    failure = 'NSError *error = [commandBuffer error];'
    split = '      [encoder endEncoding];\n      [commandBuffer commit];'
    if (source.count(member) != 1 or body.count(timing) != 1 or body.count(failure) != 4
            or body.count(split) != 1):
        raise ValueError("Unexpected Metal command submission or scratch layout")
    source = source.replace(member, member + '''
  photo_film::MemoryPolicy memoryPolicy;
  int blurWidth = 0, blurHeight = 0;''')
    body = body.replace(timing, '''externalMetal ? std::string("off") :
      (protect ? std::string("split") : impl_->passTimingMode);''')
    body = body.replace(failure, failure + '''
          if (error && [error.domain isEqualToString:MTLCommandBufferErrorDomain] &&
              error.code == MTLCommandBufferErrorOutOfMemory) exhausted = true;''')
    # A failed split dispatch must not leave a closed encoder bound.
    body = body.replace(split, split.replace('      [commandBuffer', '      encoder = nil;\n      [commandBuffer'))
    body = group_portrait_passes(reuse_dir_scratch(body))
    body = '''
    // The MPS cache indexes rounded sigma but constructs a blur from its
    // exact value. Never inherit a different frame size's approximation.
    if (impl_->blurWidth != width || impl_->blurHeight != height) {
      impl_->mpsGaussianBlurCache.clear();
      impl_->blurWidth = width;
      impl_->blurHeight = height;
    }
    const uint64_t pixels = static_cast<uint64_t>(width) * height;
    const bool external = gExternalMetalBufferContext && gExternalMetalBufferContext->active;
    const bool portrait = photo_film::portrait && !external && pixels >= 8000000;
    const uint64_t budget = (pixels > 16000000 || portrait) ? [impl_->device recommendedMaxWorkingSetSize] : 0;
    const uint64_t footprint = portrait && budget ? photo_film::processFootprint() : 0;
    return impl_->memoryPolicy.run(pixels, budget, external, impl_->preferPrivateScratch,
      impl_->lastError, [&](bool protect, bool &exhausted) -> bool {
      photo_film::submits = 0;
      photo_film::scratchSaved = 0;
      photo_film::scratchAllocated = 0;''' + body + '''
      }, [&]() { impl_->releaseTransientResources(); }, footprint);'''
    success = '  return true;\n      },'
    if body.count(success) != 1:
        raise ValueError("Unexpected Metal render return")
    body = body.replace(success, '''  photo_film::scratchAllocated = impl_->diagnostics.scratchAllocationBytes;
  photo_film::commandMs = impl_->diagnostics.commandBufferMs;
  photo_film::gpuMs = impl_->diagnostics.gpuCommandBufferMs;
  photo_film::setupMs = impl_->diagnostics.cpuSetupMs;
''' + success)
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
    if body.count("dispatch3DDepth(pipeline, grainPlanes, estimatedBytes") != 1:
        raise ValueError("Missing planar Metal grain patch")
    if set(re.findall(r'impl_->(\w+Pipeline)\b', body)) != names.keys() - {"textureToBufferPipeline"}:
        raise ValueError("Unexpected Metal pipeline references")
    prefix, body = memory_guard(source[:start], body)
    body = re.sub(r'impl_->(\w+Pipeline)\b', r'impl_->get_\1()', body)
    return '''#include <stdexcept>
#include "metal_memory.hpp"
namespace photo_film {
  static thread_local uint64_t scratchSaved = 0, scratchAllocated = 0, submits = 0;
  static thread_local double commandMs = 0, gpuMs = 0, setupMs = 0;
}
extern "C" uint64_t photo_film_last_submits() { return photo_film::submits; }
extern "C" double photo_film_last_command_ms() { return photo_film::commandMs; }
extern "C" double photo_film_last_gpu_ms() { return photo_film::gpuMs; }
extern "C" double photo_film_last_setup_ms() { return photo_film::setupMs; }
extern "C" uint64_t photo_film_last_scratch_saved_bytes() { return photo_film::scratchSaved; }
extern "C" uint64_t photo_film_last_scratch_allocated_bytes() { return photo_film::scratchAllocated; }
extern "C" int photo_film_last_memory_mode() { return photo_film::lastMemoryMode; }
''' + prefix + "\n  try {" + body + '''
  } catch (const std::runtime_error &failure) {
    impl_->lastError = failure.what();
    return false;
  }''' + source[end:]


if __name__ == "__main__":
    renderer = Path("src/SpektraMetalRenderer.mm")
    renderer.write_text(transform(renderer.read_text()))
