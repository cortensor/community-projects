#!/usr/bin/env bash
# Fetch an Ollama library model with curl (the box's DNS proxy breaks `ollama pull` redirects).
set -euo pipefail
name=$1 tag=$2
root=${OLLAMA_MODELS:?}
mkdir -p "$root/blobs" "$root/manifests/registry.ollama.ai/library/$name"
man=$(curl -fsSL -H 'Accept: application/vnd.docker.distribution.manifest.v2+json' "https://registry.ollama.ai/v2/library/$name/manifests/$tag")
for d in $(echo "$man" | python3 -c 'import json,sys;m=json.load(sys.stdin);print(m["config"]["digest"]);[print(l["digest"]) for l in m["layers"]]'); do
  f="$root/blobs/${d/:/-}"
  [ -s "$f" ] || curl -fsSL -o "$f" "https://registry.ollama.ai/v2/library/$name/blobs/$d"
  echo "$d $(sha256sum "$f" | cut -c1-64 | sed 's/^/sha256:/' | grep -q "$d" && echo ok || echo BAD)"
done
echo "$man" > "$root/manifests/registry.ollama.ai/library/$name/$tag"
