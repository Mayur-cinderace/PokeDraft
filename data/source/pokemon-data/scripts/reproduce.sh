#!/bin/sh
# Usage (from repository root): sh scripts/reproduce.sh <workdir>   Clones pinned upstreams, rebuilds into a copy, diffs.
set -e
W=$(mkdir -p "$1" && cd "$1" && pwd); R=$(pwd)
pin(){ [ -d "$W/$1" ] || git clone -q --filter=blob:none --no-checkout "$2" "$W/$1"; git -C "$W/$1" checkout -q "$3" 2>/dev/null || { [ "$1" = sprites ] && git -C "$W/$1" update-ref --no-deref HEAD "$3"; }; }
pin pokeapi https://github.com/PokeAPI/pokeapi acf7a9d3a061c6865648e8dc6ce970ae664962fc
[ -d "$W/sprites" ] || git clone -q --filter=blob:none --no-checkout https://github.com/PokeAPI/sprites "$W/sprites"
git -C "$W/sprites" update-ref --no-deref HEAD d7b009d97244ac1454f6ef44ed808ad5b9f8edab
pin ps https://github.com/smogon/pokemon-showdown 2aa3be359b73407a577d37f152e954ff502d53d6
rm -rf "$W/out" "$W/tool"; mkdir -p "$W/tool"; cp -r "$R" "$W/out"; cp scripts/package.json "$W/tool/"
(cd "$W/tool" && npm install --silent)
NODE_PATH="$W/tool/node_modules" node scripts/load_showdown.js "$W/ps" "$W/sd.json"
python3 -B scripts/build.py "$W/pokeapi" "$W/sprites" "$W/ps" "$W/sd.json" "$W/out" >/dev/null
diff -r -x __pycache__ -x .git "$R" "$W/out" && echo REPRODUCED
