#!/usr/bin/env bash
# Runs in GitHub Actions, in a job of its own, on files that an earlier job built, after load-signing-key.sh.
set -euo pipefail

npm pack --ignore-scripts
openssl dgst -sha256 -sign <(printf '%s\n' "$SIGNING_KEY") -out app.sig app-*.tgz
