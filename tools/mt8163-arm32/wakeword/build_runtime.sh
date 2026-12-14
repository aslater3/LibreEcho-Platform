#!/usr/bin/env bash
# Build the small ARM32 openWakeWord runtime from pinned source identities.
#
# libreecho-waked runs openWakeWord on ExecuTorch with the XNNPACK delegate
# (LibreEcho-UI src/adapter/wake_engine_executorch.cpp).  The two feature
# programs (melspectrogram.pte, embedding.pte) are exported deterministically
# by LibreEcho tools/wakeword/export_executorch.py, pinned here by SHA-256, and
# linked into the daemon.  Both are lowered whole to XNNPACK, so the runtime is
# built without portable operator kernels and needs no torch at build time.
set -euo pipefail

USAGE="usage: build_runtime.sh <ui-source> <executorch-source> <executorch-build> <speex-archive> <speex-prefix> <output>"
UI_SOURCE="${1:?$USAGE}"
ET_SOURCE="${2:?$USAGE}"
ET_BUILD="${3:?$USAGE}"
SPEEX_ARCHIVE="${4:?$USAGE}"
SPEEX_PREFIX="${5:?$USAGE}"
OUTPUT="${6:?$USAGE}"
PTE_DIR="${LIBREECHO_WAKE_PTE_DIR:?ERROR: set LIBREECHO_WAKE_PTE_DIR to the pinned ExecuTorch feature programs}"
RELINK_OUTPUT="${LIBREECHO_WAKE_RELINK_OUTPUT:?ERROR: set LIBREECHO_WAKE_RELINK_OUTPUT to an immutable run-local directory}"
CROSS="${LIBREECHO_WAKE_CROSS:-/usr/bin/arm-linux-gnueabihf-}"
JOBS="${JOBS:-$(nproc)}"
# Optional additive runtime, built separately through the #341/#401 interface.
# No prefix retains the existing ExecuTorch-only build contract.
MWW_PREFIX="${LIBREECHO_WAKE_MWW_PREFIX:-}"
if [[ -n "$MWW_PREFIX" ]]; then
  for input in include/microwakeword/operators.h lib/libtflm-micro.a \
      lib/libmicrowakeword-frontend.a; do
    [[ -f "$MWW_PREFIX/$input" && ! -L "$MWW_PREFIX/$input" ]] || {
      echo "ERROR: incomplete microWakeWord runtime prefix: $input" >&2
      exit 1
    }
  done
fi
ET_VERSION=1.6.0
SPEEX_SHA=d17ca363654556a4ff1d02cc13d9eb1fc5a8642c90b40bd54ce266c3807b91a7
MEL_PTE_SHA=d47b861b8a03638d4db91c36b8eeb8108a8eb1c3678f13dd75bd518d3f97d8e0
EMBEDDING_PTE_SHA=1cac3347c9a88e9f5720a97a97a3808a6d8bde1da9bc1b2ff28b6999645725b2

for tool in cmake make python3 autoconf automake libtoolize flock; do
  command -v "$tool" >/dev/null || {
    echo "ERROR: required build tool is missing: $tool" >&2
    exit 1
  }
done
for compiler in gcc g++ ar ranlib strip; do
  [[ -x "${CROSS}${compiler}" ]] || {
    echo "ERROR: ARMHF toolchain member is missing: ${CROSS}${compiler}" >&2
    exit 1
  }
done
[[ -d "$UI_SOURCE" && -d "$ET_SOURCE" && ! -L "$ET_SOURCE" ]] || {
  echo "ERROR: reviewed UI and ExecuTorch source trees are required" >&2
  exit 1
}
# The ExecuTorch tree is staged from digest-verified archives (the commit and
# every linked submodule are pinned in the product's public inputs), so it has
# no .git.  Check the release and that each linked submodule was staged.
[[ "$(cat "$ET_SOURCE/version.txt" 2>/dev/null)" == "$ET_VERSION" ]] || {
  echo "ERROR: ExecuTorch source is not the pinned v$ET_VERSION" >&2
  exit 1
}
for submodule in \
    backends/xnnpack/third-party/XNNPACK backends/xnnpack/third-party/FP16 \
    backends/xnnpack/third-party/FXdiv backends/xnnpack/third-party/cpuinfo \
    backends/xnnpack/third-party/pthreadpool third-party/flatbuffers \
    third-party/flatcc third-party/json third-party/gflags; do
  [[ -f "$ET_SOURCE/$submodule/CMakeLists.txt" ]] || {
    echo "ERROR: ExecuTorch submodule is not staged: $submodule" >&2
    exit 1
  }
done
[[ -f "$SPEEX_ARCHIVE" && ! -L "$SPEEX_ARCHIVE" &&
   "$(sha256sum "$SPEEX_ARCHIVE" | awk '{print $1}')" == "$SPEEX_SHA" ]] || {
  echo "ERROR: SpeexDSP source identity changed" >&2
  exit 1
}
for program in "melspectrogram.pte:$MEL_PTE_SHA" "embedding.pte:$EMBEDDING_PTE_SHA"; do
  path="$PTE_DIR/${program%%:*}"
  [[ -f "$path" && ! -L "$path" &&
     "$(sha256sum "$path" | awk '{print $1}')" == "${program#*:}" ]] || {
    echo "ERROR: ExecuTorch feature program identity changed: $path" >&2
    exit 1
  }
done
[[ ! -e "$OUTPUT" ]] || {
  echo "ERROR: refusing to overwrite wakeword runtime: $OUTPUT" >&2
  exit 1
}
[[ ! -e "$RELINK_OUTPUT" && ! -L "$RELINK_OUTPUT" ]] || {
  echo "ERROR: refusing to overwrite wakeword relink snapshot: $RELINK_OUTPUT" >&2
  exit 1
}

if [[ ! -f "$SPEEX_PREFIX/lib/libspeexdsp.a" ]]; then
  speex_work="$(mktemp -d "${TMPDIR:-/tmp}/libreecho-speex-arm32.XXXXXX")"
  cleanup_speex_work() {
    if [[ -n "${speex_work:-}" && -d "$speex_work" &&
          "$speex_work" == "${TMPDIR:-/tmp}"/libreecho-speex-arm32.* ]]; then
      rm -rf -- "$speex_work"
    fi
  }
  trap cleanup_speex_work EXIT
  tar -xf "$SPEEX_ARCHIVE" -C "$speex_work"
  speex_source="$(find "$speex_work" -mindepth 1 -maxdepth 1 -type d | head -1)"
  (
    cd "$speex_source"
    ./autogen.sh
    CFLAGS="-Os -march=armv7-a -mfpu=neon-vfpv4 -mfloat-abi=hard" \
      ./configure --host=arm-linux-gnueabihf --prefix="$SPEEX_PREFIX" \
        --disable-shared --enable-static --enable-fixed-point \
        --disable-examples
    make -j"$JOBS"
    make install
  )
  # The install prefix is a per-run path, but the cached wake-runtime payload
  # must stay byte-identical for identical inputs.  Only the static archive,
  # headers, and docs are consumed downstream; rewrite the libtool/pkg-config
  # metadata to a canonical prefix so it cannot leak the run path.
  sed -i \
    -e "s|^prefix=.*|prefix=/opt/libreecho/speexdsp|" \
    "$SPEEX_PREFIX/lib/pkgconfig/speexdsp.pc"
  sed -i \
    -e "s|^libdir=.*|libdir='/opt/libreecho/speexdsp/lib'|" \
    "$SPEEX_PREFIX/lib/libspeexdsp.la"
fi

# The static ExecuTorch install the UI Makefile links (WAKE_ET_PREFIX).
required_et_archives=(
  libxnnpack_backend.a libextension_module_static.a
  libextension_data_loader.a libextension_flat_tensor.a
  libextension_named_data_map.a libextension_tensor.a libexecutorch.a
  libexecutorch_core.a libextension_threadpool.a libXNNPACK.a
  libxnnpack-microkernels-prod.a libpthreadpool.a libcpuinfo.a libflatccrt.a
)
ET_PREFIX="$ET_BUILD/install"
mkdir -p "$(dirname -- "$ET_BUILD")"
et_lock_path="${ET_BUILD}.lock"
exec {et_lock_fd}>"$et_lock_path"
flock -x "$et_lock_fd"
et_ready=1
for archive in "${required_et_archives[@]}"; do
  [[ -f "$ET_PREFIX/lib/$archive" ]] || et_ready=0
done
[[ -f "$ET_PREFIX/include/executorch/extension/module/module.h" ]] || et_ready=0
if [[ "$et_ready" != 1 ]]; then
  [[ "$ET_BUILD" == */executorch-wake ]] || {
    echo "ERROR: refusing to clean an unexpected ExecuTorch build directory" >&2
    exit 1
  }
  rm -rf -- "$ET_BUILD"
  mkdir -p "$ET_BUILD/src"
  # ExecuTorch includes its own headers as <executorch/...> from the parent of
  # its source directory, so the tree must be named exactly "executorch".  The
  # staged tree is named for its input record, and CMake resolves symlinks, so
  # copy it under that name (this also keeps the reviewed tree read-only).
  et_source_for_cmake="$ET_BUILD/src/executorch"
  cp -a -- "$ET_SOURCE" "$et_source_for_cmake"
  if [[ -x /usr/bin/python3 ]]; then
    et_python=/usr/bin/python3
  else
    et_python="$(command -v python3)"
  fi
  [[ -n "$et_python" && -x "$et_python" ]] || {
    echo "ERROR: no usable host python3 interpreter" >&2
    exit 1
  }
  # Logging macros expand __FILE__ into compiled objects; map the per-run
  # source and build paths to canonical prefixes so identical inputs give
  # identical archives and the wake-et component cache can store them.
  et_flags="-march=armv7-a -mfpu=neon-vfpv4 -mfloat-abi=hard -ffunction-sections -fdata-sections -ffile-prefix-map=$et_source_for_cmake=executorch -ffile-prefix-map=$ET_SOURCE=executorch -ffile-prefix-map=$ET_BUILD=et-build"
  cat > "$ET_BUILD/armhf.cmake" <<EOF
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR armv7l)
set(CMAKE_C_COMPILER "${CROSS}gcc")
set(CMAKE_CXX_COMPILER "${CROSS}g++")
set(CMAKE_AR "${CROSS}ar" CACHE FILEPATH "")
set(CMAKE_RANLIB "${CROSS}ranlib" CACHE FILEPATH "")
set(CMAKE_STRIP "${CROSS}strip" CACHE FILEPATH "")
set(CMAKE_C_FLAGS_INIT "$et_flags")
set(CMAKE_CXX_FLAGS_INIT "$et_flags")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
EOF
  # KleidiAI is an AArch64 kernel library XNNPACK would download at configure
  # time; it is off so the build uses only pinned, staged source.
  cmake -S "$et_source_for_cmake" -B "$ET_BUILD/build" \
    -DCMAKE_TOOLCHAIN_FILE="$ET_BUILD/armhf.cmake" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$ET_PREFIX" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DPYTHON_EXECUTABLE="$et_python" \
    -DEXECUTORCH_BUILD_XNNPACK=ON \
    -DEXECUTORCH_XNNPACK_ENABLE_KLEIDI=OFF \
    -DEXECUTORCH_BUILD_PORTABLE_OPS=OFF \
    -DEXECUTORCH_BUILD_EXECUTOR_RUNNER=OFF \
    -DEXECUTORCH_BUILD_EXTENSION_MODULE=ON \
    -DEXECUTORCH_BUILD_EXTENSION_DATA_LOADER=ON \
    -DEXECUTORCH_BUILD_EXTENSION_TENSOR=ON \
    -DEXECUTORCH_BUILD_EXTENSION_FLAT_TENSOR=ON \
    -DEXECUTORCH_BUILD_EXTENSION_NAMED_DATA_MAP=ON \
    -DEXECUTORCH_ENABLE_LOGGING=ON
  cmake --build "$ET_BUILD/build" --parallel "$JOBS"
  cmake --install "$ET_BUILD/build"
  for archive in "${required_et_archives[@]}"; do
    [[ -f "$ET_PREFIX/lib/$archive" ]] || {
      echo "ERROR: ExecuTorch build did not produce $archive" >&2
      exit 1
    }
  done
fi

mkdir -p "$(dirname -- "$OUTPUT")"
wake_target=build/libreecho-waked-executorch-arm32
wake_make_args=(
  CROSS_COMPILE="$CROSS" CC=gcc
  ARM_SPEEX_PREFIX="$SPEEX_PREFIX"
  WAKE_ET_PREFIX="$ET_PREFIX" WAKE_PTE_DIR="$PTE_DIR"
)
if [[ -n "$MWW_PREFIX" ]]; then
  wake_target=build/libreecho-waked-dual-arm32
  wake_make_args+=(
    WAKE_TFLM_INCLUDE="$MWW_PREFIX/include"
    WAKE_TFLM_LIB="$MWW_PREFIX/lib/libtflm-micro.a"
    WAKE_TFLM_FRONTEND_LIB="$MWW_PREFIX/lib/libmicrowakeword-frontend.a"
  )
fi
make -C "$UI_SOURCE" "${wake_make_args[@]}" "$wake_target"
relink_objects=(
  waked.wake.arm.o voice_aec.wake.arm.o voice_reference.wake.arm.o
  voice_dsp.wake.arm.o voice_stream.wake.arm.o wake_worker.wake.arm.o
  wake_led.wake.arm.o adapter_client.wake.arm.o adapter_server.wake.arm.o
  log.wake.arm.o wake_engine_executorch.arm.o wake_classifier.arm.o
  wake_features.arm.o
)
if [[ -n "$MWW_PREFIX" ]]; then
  # Ask the UI Makefile for the exact linked objects; never sweep stale .o
  # files out of a reused build directory into the corresponding-source offer.
  relink_list="$(make -s --no-print-directory -C "$UI_SOURCE" \
    "${wake_make_args[@]}" \
    --eval='libreecho-platform-relink:;@printf "%s\n" $(WAKE_DUAL_ARM_OBJECTS)' \
    libreecho-platform-relink)"
  [[ -n "$relink_list" ]] || {
    echo "ERROR: UI Makefile does not export WAKE_DUAL_ARM_OBJECTS" >&2
    exit 1
  }
  mapfile -t relink_objects <<< "$relink_list"
fi
mkdir -p "$RELINK_OUTPUT"
for object_name in "${relink_objects[@]}"; do
  if [[ -n "$MWW_PREFIX" ]]; then
    [[ "$object_name" == build/*.o && "$object_name" != *..* ]] || {
      echo "ERROR: unsafe dual wakeword relink object: $object_name" >&2
      exit 1
    }
    object="$UI_SOURCE/$object_name"
    object_name="$(basename -- "$object_name")"
  else
    object="$UI_SOURCE/build/$object_name"
  fi
  [[ -f "$object" && ! -L "$object" ]] || {
    echo "ERROR: wakeword relink object is missing or unsafe: $object" >&2
    exit 1
  }
  install -m 0644 "$object" "$RELINK_OUTPUT/$object_name"
done
printf 'wakeword_relink_object_count=%s\n' "${#relink_objects[@]}"
install -m 0755 "$UI_SOURCE/$wake_target" "$OUTPUT"
file -b "$OUTPUT" | grep -Eq 'ELF 32-bit.*ARM.*statically linked' || {
  echo "ERROR: wakeword runtime output is not static ARM32" >&2
  exit 1
}
echo "wakeword_runtime=$OUTPUT"
sha256sum "$OUTPUT"
