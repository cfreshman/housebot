#!/usr/bin/env bash
# Exact official native local component build on the existing Box Ubuntu WSL, no room data accessed.
set -euo pipefail
STAGE="/mnt/d/dev/housebot/research/khronos-native-provider"
PUBLIC="/mnt/d/dev/housebot/research/standard-scene-graph-stage/change-aware-public-stage"
ROOT="$HOME/housebot-khronos-native-provider"
mkdir -p "$ROOT/tools" "$ROOT/core-env"
cd "$ROOT"
cp "$STAGE/room_change.cpp" "$STAGE/CMakeLists.txt" .
cp "$PUBLIC/public-change-pixi.toml" core-env/pixi.toml
cp "$PUBLIC/public-native-pixi.lock" core-env/pixi.lock
printf '%s  %s\n' e27fd46d87f7f90d044965c455713d863ea2829de4dea61799f2baa25bc36bfb core-env/pixi.lock | sha256sum -c -
if [ ! -x tools/pixi ]; then curl -fLsS https://github.com/prefix-dev/pixi/releases/download/v0.87.0/pixi-x86_64-unknown-linux-musl.tar.gz | tar xz -C tools; fi
printf '%s  %s\n' 51d801ebdaec6e04d8f3c50bc1d011b3781124314d9847ad46ce84034d9f4723 tools/pixi | sha256sum -c -
PIXI_CACHE_DIR="$ROOT/cache" tools/pixi install --manifest-path core-env/pixi.toml --locked
checkout(){ local d="$1" repo="$2" commit="$3"; if [ ! -d "$d/.git" ]; then mkdir -p "$d"; git -C "$d" init -q; git -C "$d" remote add origin "https://github.com/$repo.git"; git -C "$d" fetch --depth 1 origin "$commit"; git -C "$d" checkout --detach "$commit"; fi; test "$(git -C "$d" rev-parse HEAD)" = "$commit"; }
checkout config_utilities MIT-SPARK/config_utilities f64d6de8ed72c8045afcc942dda570e53b3b3863
checkout hydra MIT-SPARK/Hydra 2e58a35baea629eee8838409771876acff015daf
checkout khronos MIT-SPARK/Khronos 63faadde6ed92220e78fb2f6ca86dcc54bb5cf9e
checkout kimera_pgmo MIT-SPARK/Kimera-PGMO 382b1f3530f4df69347309687d6887ed2905446c
checkout spark_dsg MIT-SPARK/Spark-DSG 3c40997e4ae739c56ed3cdd6ef5e882d403d8b64
checkout spatial_hash MIT-SPARK/Spatial-Hash 8045892f34978d78870d806a50f8e5aefdbe52fc
p="$ROOT/core-env/.pixi/envs/default"; mkdir -p native-pkgconfig-compat
cat > native-pkgconfig-compat/libglog.pc <<EOF
prefix=$p
libdir=\${prefix}/lib
includedir=\${prefix}/include
Name: libglog
Description: Installed upstream glog metadata for pkg-config-only consumers
Version: 0.7.1
Requires: gflags
Libs: -L\${libdir} -lglog
Cflags: -I\${includedir} -DGLOG_USE_GLOG_EXPORT -DGLOG_USE_GFLAGS
EOF
export PATH="$p/bin:$PATH" CMAKE_PREFIX_PATH="$p" PKG_CONFIG_PATH="$ROOT/native-pkgconfig-compat:$p/lib/pkgconfig:$p/share/pkgconfig" LIBRARY_PATH="$p/lib" LD_LIBRARY_PATH="$p/lib"
"$p/bin/cmake" -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=/usr/bin/g++ -DCMAKE_EXE_LINKER_FLAGS="-L$p/lib" -DCMAKE_SHARED_LINKER_FLAGS="-L$p/lib"
"$p/bin/cmake" --build build --target room_change -j1
file build/room_change
sha256sum build/room_change
# Actual provider is registered only after native generated fixture and actual invocation pass.
