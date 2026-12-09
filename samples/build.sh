#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/bin"
cc -O0 -g -o "$ROOT/bin/sample_alpha" "$ROOT/src/sample_alpha.c"
cc -O0 -g -o "$ROOT/bin/sample_beta" "$ROOT/src/sample_beta.c"
cc -O0 -g -o "$ROOT/bin/sample_ckbad" "$ROOT/src/sample_ckbad.c"
echo "built alpha beta ckbad"
