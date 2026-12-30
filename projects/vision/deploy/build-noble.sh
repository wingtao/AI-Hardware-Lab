#!/usr/bin/env bash
# Local build for an Ubuntu 24.04 amd64 host without Docker Hub access.
# Run under the dedicated rootless user in a staging directory with gateway/ and deploy/.
set -euo pipefail
umask 022
[[ $(id -u) != 0 && $(uname -m) == x86_64 ]]
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]]
docker info --format '{{json .SecurityOptions}}' | grep -q '"name=rootless"'
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
mkdir -p "$stage/debs/partial" "$stage/root/usr/lib" "$stage/root/usr/lib64" "$stage/root/usr/bin"
# Use Ubuntu's signed package indices, without installing into the host.
apt-get -o Dir::State::status=/dev/null -o Dir::Cache::archives="$stage/debs" \
    -o Debug::NoLocking=1 -o APT::Get::AllowUnauthenticated=false \
    --download-only -y -qq --no-install-recommends install \
    python3.12 python3-pip-whl libstdc++6 libgcc-s1 ca-certificates dash coreutils
for package in "$stage"/debs/*.deb; do
    dpkg-deb -x "$package" "$stage/root"
done
root=$stage/root
for dir in lib lib64 bin sbin; do
    if [[ ! -e $root/$dir ]]; then ln -s usr/$dir "$root/$dir"; fi
done
mkdir -p "$root"/{srv,dev,tmp,proc,sys,run,etc/ssl/certs}
chmod 1777 "$root/tmp"
ln -sf dash "$root/usr/bin/sh"
ln -sf python3.12 "$root/usr/bin/python"
ln -sf python3.12 "$root/usr/bin/python3"
cat "$root"/usr/share/ca-certificates/mozilla/*.crt > "$root/etc/ssl/certs/ca-certificates.crt"
printf 'root:x:0:0:root:/root:/bin/sh\nvision:x:65532:65532:vision:/nonexistent:/usr/sbin/nologin\n' > "$root/etc/passwd"
printf 'root:x:0:\nvision:x:65532:\n' > "$root/etc/group"
# Use the host Python for wheel extraction, never run maintainer scripts.
pipwheel=$(echo "$root"/usr/share/python-wheels/pip-*.whl)
PYTHONPATH="$pipwheel" python3.12 -m pip install --disable-pip-version-check \
    --no-cache-dir --target "$root/srv" --only-binary=:all: --require-hashes \
    --no-compile --index-url "${VISION_PYPI_INDEX:-https://pypi.org/simple}" --timeout 45 -q -r deploy/python312-linux-amd64.lock
install -m644 gateway/app.py gateway/providers.py "$root/srv/"
tar --owner=0 --group=0 -C "$root" -cf - . | docker import \
    -c 'WORKDIR /srv' -c 'USER 65532:65532' -c 'ENV OPENBLAS_NUM_THREADS=1 SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt' \
    -c 'CMD ["/usr/bin/python3.12","-B","-m","uvicorn","app:app","--host","0.0.0.0","--port","8766","--ws-max-size","524297","--no-access-log"]' \
    - vision-gateway:noble
docker run --rm --network none --read-only --cap-drop ALL vision-gateway:noble \
    /usr/bin/python3.12 -B -c 'import app, ssl; assert ssl.create_default_context().get_ca_certs(); print("Runtime OK")'
docker image inspect --format '{{.Id}}' vision-gateway:noble > deploy/image.id
(cd gateway && sha256sum Dockerfile requirements.txt) > deploy/runtime.sha256
