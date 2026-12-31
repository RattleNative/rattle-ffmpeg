#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
root=${RATTLE_ROOT:-../rattle/rattle}
compiler=${RATTLE:-$root/build/rattle}
lib=$root/library
mkdir -p build
build_tool() {
    "$compiler" build --crate-name "$1" --unproved -O3 \
        --library-crates core,os,access,global,alloc,heap,std \
        --output "build/$1" \
        "core=$lib/core/src/lib.rt" \
        "os=$lib/os/src/lib.rt,core" \
        "access=$lib/access/src/lib.rt,core,os" \
        "global=$lib/global/src/lib.rt,core" \
        "alloc=$lib/alloc/src/lib.rt,core,global" \
        "heap=$lib/heap/src/lib.rt,core,os,access" \
        "std=$lib/std/src/lib.rt,core,os,access,global,alloc,heap" \
        "$1=cli/src/$2.rt,core,std"
}
build_tool rffprobe main
build_tool rffmpeg ffmpeg
