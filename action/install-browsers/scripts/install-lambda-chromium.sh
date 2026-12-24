#!/usr/bin/env bash
# Install @sparticuz/chromium on an Arm Amazon Linux runner without root. The package unpacks to fixed
# paths: /tmp/chromium, and its libraries to /tmp/al2023/lib.
set -euo pipefail

VERSION=153.0.0
# Digest of the release asset chromium-v<version>-pack.arm64.tar.
SHA256=b6874fc0d7af15e16a15ef1b73177731f698c296c73d26aa4a90840c0777a338

: "${RUNNER_TEMP:?RUNNER_TEMP is not set}"
: "${GITHUB_ENV:?GITHUB_ENV is not set}"

if [ "$(uname -m)" != aarch64 ]; then
  echo "::error title=E2E::Outside GitHub-hosted runners, E2E supports CodeBuild Arm Lambda only."
  exit 1
fi

dir="$RUNNER_TEMP/lambda-chromium"
mkdir -p "$dir/pack"
curl -fsSL --retry 5 --retry-all-errors --retry-delay 10 --connect-timeout 20 --max-time 120 \
  -o "$dir/pack.tar" \
  "https://github.com/Sparticuz/chromium/releases/download/v$VERSION/chromium-v$VERSION-pack.arm64.tar"
echo "$SHA256  $dir/pack.tar" | sha256sum --check --strict
tar -xf "$dir/pack.tar" -C "$dir/pack"
npm install --prefix "$dir" --no-save --no-fund --no-audit --ignore-scripts "@sparticuz/chromium-min@$VERSION"
executable=$(cd "$dir" && node --input-type=module -e \
  'import chromium from "@sparticuz/chromium-min"; console.log(await chromium.executablePath(process.argv[1]));' \
  "$dir/pack")
test -x "$executable"
{
  echo "CHROMIUM_EXECUTABLE_PATH=$executable"
  echo "CHROMIUM_LIBRARY_PATH=/tmp/al2023/lib"
} >> "$GITHUB_ENV"
