#!/usr/bin/env bash
# Install a pinned gitleaks, checked by SHA-256, and scan the full history of the current repository.
set -euo pipefail

VERSION=8.30.1
SHA256_X64=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
SHA256_ARM64=e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080

: "${RUNNER_TEMP:?RUNNER_TEMP is not set}"

if [ "$(git rev-parse --is-shallow-repository)" != false ]; then
  echo "::error title=Secret scan::The history is not complete; check out with fetch-depth 0."
  exit 1
fi

case "$(uname -m)" in
  x86_64) arch=x64 sha256=$SHA256_X64 ;;
  aarch64) arch=arm64 sha256=$SHA256_ARM64 ;;
  *) echo "::error title=Secret scan::Unsupported architecture $(uname -m)."; exit 1 ;;
esac

dir="$RUNNER_TEMP/gitleaks"
mkdir -p "$dir"
curl -fsSL --retry 5 --retry-all-errors --retry-delay 10 --connect-timeout 20 --max-time 120 \
  -o "$dir/gitleaks.tar.gz" \
  "https://github.com/gitleaks/gitleaks/releases/download/v$VERSION/gitleaks_${VERSION}_linux_$arch.tar.gz"
echo "$sha256  $dir/gitleaks.tar.gz" | sha256sum --check --strict
tar -xzf "$dir/gitleaks.tar.gz" -C "$dir" gitleaks
"$dir/gitleaks" git --redact --verbose --no-banner --exit-code 1 .
