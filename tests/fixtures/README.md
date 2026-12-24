# Auto Level legacy fixture

`auto_level_beta7.blend` was generated with the published beta.7 installed extension (commit `89d5c7f`) in Blender 5.3.0. It contains a packed, synthetic float EXR ramp with endpoints −0.055117 and 0.95018, one automatic card and one disabled manual card with an animated black point. It contains no user photograph. The synthetic pixel data are dedicated to the public domain (CC0-1.0).

The unmodified beta.7 graph maps an input of zero to 0.054826587. `tests/auto_level_black_floor.py` opens this file with the current extension, without rebuilding its graph or reapplying a recipe, and checks the first render, retained manual values/animation and idempotent migration.

# Retouch portrait fixture

`astronaut.png` is NASA’s public-domain portrait of astronaut Eileen Collins, copied unchanged from [scikit-image 0.24.0](https://github.com/scikit-image/scikit-image/blob/v0.24.0/skimage/data/astronaut.png). [scikit-image’s documentation](https://scikit-image.org/docs/0.24.x/api/skimage.data.html#skimage.data.astronaut) credits NASA and describes the image’s public-domain status. The Retouch tests use the original 512 × 512 pixels and a pair of reduced copies generated in memory.
