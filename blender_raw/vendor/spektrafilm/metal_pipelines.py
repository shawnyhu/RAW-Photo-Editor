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

    # DIR and grain share max(original, layer) bytes, saving the smaller
    # allocation. A three-plane grain layer is smaller than one RGBA plane.
    # Micro blur Y consumes micro B before resolve writes density A. Resolve
    # consumes micro A before controls or density blur write density B.
    # The original DIR density stays untouched until the controls read it.
    for label, size, condition, prior, saved in (
        ('layer A', 'grainLayerBytes', 'shareLayerA', 'dirCorrectionBufferB',
         'std::min(dirCorrectionBufferBBytes, grainLayerBytes)'),
        ('layer B', 'grainLayerBytes', 'shareLayerB', 'dirCorrectionBufferC',
         'std::min(bufferBytes, grainLayerBytes)'),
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
    # Protected previews can retire the same buffers as protected portraits.
    # Never discard source, destination, borrowed textures or base density
    # still needed by grain amount/saturation controls.
    produce = sequence[2] + '\n        ' + sequence[3]
    change(produce, '''if ((portrait || photo_film::fullPreview) && reuseDir && useSplitPassTiming && !encodeFailed && dirTailMpsPath) {
          [dirTailSourceTexture setPurgeableState:MTLPurgeableStateEmpty];
          [dirTailBlurTexture setPurgeableState:MTLPurgeableStateEmpty];
        }
        ''' + produce + '''
        if ((portrait || photo_film::fullPreview) && reuseDir && useSplitPassTiming && !encodeFailed && !grainControlsPath)
          [dirDensityBufferA setPurgeableState:MTLPurgeableStateEmpty];''')
    change('dispatch3D(impl_->grainLayerBlurYPipeline);', '''dispatch3D(impl_->grainLayerBlurYPipeline);
        if ((portrait || photo_film::fullPreview) && reuseDir && useSplitPassTiming && !encodeFailed)
          [grainLayerBufferB setPurgeableState:MTLPurgeableStateEmpty];''')
    change(sequence[6], sequence[6] + '''
      if ((portrait || photo_film::fullPreview) && reuseDir && useSplitPassTiming && !encodeFailed)
        [grainLayerBufferA setPurgeableState:MTLPurgeableStateEmpty];''')
    return body


def preview_grain_rows(body):
    """Split the pointwise Production layer kernel, never the full-frame filters."""
    start = body.index('    auto dispatch3DDepth =')
    end = body.index('    auto dispatch3D =', start)
    dispatch = body[start:end]
    signature = 'uint64_t estimatedBytes = 0u) {'
    if dispatch.count(signature) != 1 or dispatch.count('(height)') != 3:
        raise ValueError('Unexpected Metal 3D dispatch layout')
    dispatch = dispatch.replace('(height)', '(rows)').replace(signature, '''uint64_t estimatedBytes = 0u,
                               uint32_t rowCount = 0u) {
      const uint32_t rows = rowCount ? rowCount : static_cast<uint32_t>(height);''')
    body = body[:start] + dispatch + body[end:]

    kernel = '    auto encodeProductionGrainLayersFromDensity = [&](id<MTLBuffer> densityBuffer) {'
    submit = 'splitCommandMs += passMs;'
    if body.count(kernel) != 1 or body.count(submit) != 3:
        raise ValueError('Unexpected Production grain or split command layout')
    body = body.replace(kernel, kernel + '''
      // This dispatch reads only its own density and writes the same pixel
      // in each full-frame plane. Keep dims (the plane stride), lens pitch
      // and original constants. Only the grid, buffer bases and absolute
      // seed origin change. All spatial filters still run on the full image.
      if (photo_film::fullPreview && reuseDir && useSplitPassTiming &&
          pixels > 16000000u && !source.frameWidth && !source.frameHeight) {
        static_assert(sizeof(KernelParams) <= 4096, "Metal inline constant limit");
        const uint32_t step = photo_film::grainRows(dims[0]);
        auto pipeline = impl_->productionGrainLayersFromDensityPipeline;
        for (uint32_t top = 0; top < dims[1] && !encodeFailed; top += step) {
          const uint32_t rows = std::min(step, dims[1] - top);
          const NSUInteger offset = static_cast<NSUInteger>(top) * dims[0] * sizeof(float);
          KernelParams chunk = kernelParams;
          chunk.frameY += top;
          [encoder setComputePipelineState:pipeline];
          [encoder setBuffer:densityBuffer offset:(4u * offset) atIndex:0];
          [encoder setBuffer:grainLayerBufferA offset:offset atIndex:1];
          [encoder setBytes:&chunk length:sizeof(chunk) atIndex:2];
          [encoder setBytes:dims length:sizeof(dims) atIndex:3];
          [encoder setBuffer:curveInfoBuffer offset:0 atIndex:4];
          [encoder setBuffer:densityCurvesBuffer offset:0 atIndex:5];
          [encoder setBuffer:spectralInfoBuffer offset:0 atIndex:6];
          [encoder setBuffer:paperScanDensityDataBuffer offset:0 atIndex:7];
          dispatch3DDepth(pipeline, grainPlanes, 0u, rows);
        }
        return;
      }''')
    # The split submit sites cover both compute and MPS. Report GPU time
    # separately, as a zero timestamp is not the same as the CPU wait.
    return re.sub(r'^( +)splitCommandMs \+= passMs;', r'''\g<0>
\1photo_film::dispatchStats.add(impl_->diagnostics.passes[passIndex].name, passMs, passGpuMs);''',
                  body, flags=re.MULTILINE)


def preview_final_rows(body):
    """Submit the pointwise final print or scan pass in complete rows."""
    kernel = '    auto encodeFinalFromFilmDensity ='
    first = '      [encoder setComputePipelineState:impl_->finalFromFilmDensityPipeline];'
    submit = '      dispatch2D(impl_->finalFromFilmDensityPipeline);'
    if any(body.count(k) != 1 for k in (kernel, first, submit)):
        raise ValueError('Unexpected Metal final density kernel')
    start = body.index(first, body.index(kernel))
    stop = body.index(submit, start)
    bindings = body[start:stop]
    # Only the two float4 image buffers are per-pixel. Keep all 29
    # remaining bindings, including the original full-frame dimensions.
    if (bindings.count('atIndex:') != 31 or 'filmDensityBuffer offset:0 atIndex:0];' not in bindings
            or 'dstBuffer : scannerRgbBufferA) offset:0 atIndex:1];' not in bindings):
        raise ValueError('Unexpected Metal final density bindings')
    bindings = bindings.replace('offset:0 atIndex:0]', 'offset:offset atIndex:0]').replace(
        'offset:0 atIndex:1]', 'offset:offset atIndex:1]')
    bind = ''.join('  ' + line for line in bindings.splitlines(keepends=True))
    # The original scanner post-process must see all finished rows exactly once.
    return body[:start] + '''      auto bindFinalDensity = [&](NSUInteger offset) {
''' + bind + '''      };
      if (photo_film::fullPreview && protect && useSplitPassTiming &&
          pixels > 16000000u && !source.frameWidth && !source.frameHeight) {
        const uint32_t step = photo_film::grainRows(dims[0]);
        for (uint32_t top = 0; top < dims[1] && !encodeFailed; top += step) {
          // The kernel uses gid only for the local flat index. Both
          // image bases advance identically, without resampling or halos.
          bindFinalDensity(static_cast<NSUInteger>(top) * dims[0] * 4u * sizeof(float));
          dispatch2DSize(impl_->finalFromFilmDensityPipeline, dims[0], std::min(step, dims[1] - top));
        }
        if (encodeFailed) return;
      } else {
        bindFinalDensity(0);
        dispatch2D(impl_->finalFromFilmDensityPipeline);
      }''' + body[stop + len(submit):]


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
    body = preview_grain_rows(reuse_dir_scratch(body))
    body = preview_final_rows(body)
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
      photo_film::dispatchStats = {};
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
    return '''#include <cstdio>
#include <stdexcept>
#include "metal_memory.hpp"
namespace photo_film {
  struct DispatchStats {
    double maxCommand = 0, maxGpu = 0, maxGrainCommand = 0, maxGrainGpu = 0;
    int grainDispatches = 0, finalDispatches = 0;
    char slowest[128] = {};
    void add(const std::string &name, double ms, double gpu) {
      if (ms > maxCommand) {
        maxCommand = ms;
        std::snprintf(slowest, sizeof(slowest), "%s", name.c_str());
      }
      if (gpu > maxGpu) maxGpu = gpu;
      if (name == "spektrafilm_final_from_film_density") ++finalDispatches;
      if (name == "spektrafilm_production_grain_layers_from_density") {
        ++grainDispatches;
        if (ms > maxGrainCommand) maxGrainCommand = ms;
        if (gpu > maxGrainGpu) maxGrainGpu = gpu;
      }
    }
  };
  static thread_local DispatchStats dispatchStats;
  static thread_local uint64_t scratchSaved = 0, scratchAllocated = 0;
  static thread_local double commandMs = 0, gpuMs = 0, setupMs = 0;
}
extern "C" int photo_film_last_final_dispatches() { return photo_film::dispatchStats.finalDispatches; }
extern "C" int photo_film_last_grain_dispatches() { return photo_film::dispatchStats.grainDispatches; }
extern "C" const char *photo_film_last_slowest_pass() { return photo_film::dispatchStats.slowest; }
extern "C" double photo_film_last_max_command_ms() { return photo_film::dispatchStats.maxCommand; }
extern "C" double photo_film_last_max_gpu_ms() { return photo_film::dispatchStats.maxGpu; }
extern "C" double photo_film_last_max_grain_command_ms() { return photo_film::dispatchStats.maxGrainCommand; }
extern "C" double photo_film_last_max_grain_gpu_ms() { return photo_film::dispatchStats.maxGrainGpu; }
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
