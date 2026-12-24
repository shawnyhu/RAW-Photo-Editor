# LibRaw camera calibration, Nikon HE and Sony ARW6

RAW Photo Editor uses this Windows x64 DLL or Apple Silicon dylib to read camera matrices without unpacking sensor pixels. The standard rawpy decoder runs first for development. On unsupported files the bridge checks LibRaw's decoder name before processing. `br_he_read` accepts only Nikon HE and HE★. `br_arw6_read` accepts only Sony ARW6 Compressed and Compressed (HQ). Both return demosaiced linear 16-bit camera RGB, a camera matrix and the recorded white balance. Sony also returns the sensor geometry recorded before half-size processing and rotation. Python applies the same crop, white balance and camera profile pipeline used for other ARWs. Both paths release the frame with `br_he_free`.

The [LibRaw November 2026 snapshot](https://www.libraw.org/node/2882) introduced Nikon HE and HE★ decoding. The unmodified upstream source archive is included as `LibRaw-70513b5-source.tar.gz` (SHA-256 `26015c279de35d9bd307876ea36480e1c5efabd4fdbad9e515c643294c2096c5`). The bridge is distributed under LGPL-2.1-or-later. The linked library is distributed under the upstream LGPL-2.1 license, which is included in the source archive. [Pinned upstream source](https://github.com/LibRaw/LibRaw/tree/70513b5fd839614626f665265487e6856bed3c92)

The build applies [sony_arw6.patch](sony_arw6.patch) with Git. This 2026-12-24 backport adds upstream checks for [invalid row counts](https://github.com/LibRaw/LibRaw/commit/0bdd3ede2a2e6efa1b9da1a5a62264bdee94565b) and [incomplete color planes](https://github.com/LibRaw/LibRaw/commit/a5c2bae82ccf6471191b8954b1eae98011638282). The source archive stays unchanged.

Both distributed libraries were cross-compiled with [Zig 0.14.1](https://ziglang.org/download/0.14.1/), Python 3.12 and Git. Run from this directory to rebuild them. The Zig builds include LLVM C++ runtime code. See `LICENSE.libcxx`, `LICENSE.libcxxabi`, `LICENSE.libunwind`, `LICENSE.Zig`, `LICENSE.mingw-w64` and `LICENSE.winpthreads` in this directory.

```sh
python3 build_macos.py --zig /path/to/zig
python3 build_macos.py --windows --zig /path/to/zig
```

## Rebuild or replace the macOS dylib

On a Mac with the Apple Command Line Tools installed, run the following command from this directory using Blender 5.3's bundled Python.

```sh
/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 build_macos.py
otool -L libblenderraw_nikon_he.dylib
codesign --verify libblenderraw_nikon_he.dylib
```

The script verifies the source archive and builds an arm64 dylib for macOS 13 or later. The native Apple compiler build uses the system C++ runtime. Replacing the dylib with an ABI-compatible build also replaces its LibRaw decoder.

## Rebuild or replace the DLL

For a native build, use the Windows x64 build of [w64devkit 2.11.0](https://github.com/skeeto/w64devkit/releases/tag/v2.11.0). Start its shell in this directory. Extract and compile in a temporary directory of your choice. The following commands use paths relative to the extracted source tree:

```sh
bridge_dir=$(pwd)
build_dir=$(mktemp -d)
tar -xzf LibRaw-70513b5-source.tar.gz -C "$build_dir"
cd "$build_dir"/LibRaw-70513b5fd839614626f665265487e6856bed3c92
git apply "$bridge_dir/sony_arw6.patch"
# Correct an upstream filename typo in the make prerequisite.
sed -i 's/sony_arw6c\.cpp/sony_arw6.cpp/g' Makefile.mingw
make -j8 -f Makefile.mingw 'CFLAGS=-O2 -I. -w -DLIBRAW_NODLL' library
g++ -O2 -shared -static -s -DLIBRAW_NODLL -DLIBRAW_NOTHREADS -I. \
    "$bridge_dir/bridge.cpp" lib/libraw.a -lws2_32 -o "$bridge_dir/blenderraw_nikon_he.dll"
```

The built DLL imports Windows system libraries only. Replace it alongside `bridge.cpp` to use a compatible modified build.
