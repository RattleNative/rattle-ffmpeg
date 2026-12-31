#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
root=${RATTLE_ROOT:-../rattle/rattle}
compiler=${RATTLE:-$root/build/rattle}
lib=$root/library
mkdir -p build
exec "$compiler" build --crate-name rffprobe --unproved -O3 \
    --library-crates core,os,access,global,alloc,heap,std \
    --output build/rffprobe \
    "core=$lib/core/src/lib.rt" \
    "os=$lib/os/src/lib.rt,core" \
    "access=$lib/access/src/lib.rt,core,os" \
    "global=$lib/global/src/lib.rt,core" \
    "alloc=$lib/alloc/src/lib.rt,core,global" \
    "heap=$lib/heap/src/lib.rt,core,os,access" \
    "std=$lib/std/src/lib.rt,core,os,access,global,alloc,heap" \
    rffprobe=cli/src/main.rt,core,std
