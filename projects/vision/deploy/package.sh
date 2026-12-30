#!/usr/bin/env bash
# Create an offline amd64 bundle outside the repository.
set -euo pipefail
cd "$(dirname "$0")"
out=${1:?Pass an absolute output path for the tar.gz}
[[ $out == /* && ! -e $out ]] || exit 2
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
shift
docker build "$@" -t vision-gateway:offline ../gateway
image=$(docker image inspect --format '{{.Id}}' vision-gateway:offline)
[[ $(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image") == linux/amd64 ]]
printf '%s\n' "$image" > "$stage/image.id"
docker save "$image" -o "$stage/image.tar"
(cd ../gateway && sha256sum Dockerfile requirements.txt) > "$stage/runtime.sha256"
cp deploy.sh smoke.py vision-sync.{service,timer} "$stage/"
tar -C "$stage" -czf "$out" .
sha256sum "$out"
