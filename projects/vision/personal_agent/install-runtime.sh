#!/bin/bash
# Run as vision on the Ubuntu amd64 host. Pinned official uv and NousResearch sources.
set -euo pipefail
umask 077
test "$(id -un)" = vision
test "$(uname -m)" = x86_64
mkdir -p "$HOME/pa"
cd "$HOME/pa"
test ! -e hermes || { echo 'Runtime directory already exists. Verify the installed version before updating.' >&2; exit 1; }
curl -fsSL --retry 2 https://files.pythonhosted.org/packages/9a/fd/82561751105ed232f1781747bc336b20e8d57ee07b4d2ed3fa6cf2718d71/uv-0.9.28-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl -o uv.whl
echo '7b8460a2b624d8ab27cb293a2c9f2393f9efc4e36e0fb886a6c2360e23fb48be  uv.whl' | sha256sum -c
python3 -c 'import zipfile;z=zipfile.ZipFile("uv.whl");open("uv","wb").write(z.read(next(i for i in z.namelist() if i.endswith("/uv"))))'
chmod 700 uv
curl -fsSL --retry 2 https://codeload.github.com/NousResearch/hermes-agent/tar.gz/refs/tags/v2026.7.20 -o src.tgz
echo '285f3fc134ff466a90065e1517801a68993733b807158ee8f32aa01613786990  src.tgz' | sha256sum -c
mkdir -p hermes
tar -xzf src.tgz --strip-components=1 -C hermes
cd hermes
export UV_CONCURRENT_DOWNLOADS=3 UV_CONCURRENT_BUILDS=1 UV_CONCURRENT_INSTALLS=1 UV_NO_PROGRESS=1
../uv sync --frozen --no-dev --extra mcp --python /usr/bin/python3 > ../install.log 2>&1 || { tail -14 ../install.log; exit 1; }
tail -4 ../install.log
