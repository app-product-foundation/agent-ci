#!/usr/bin/env bash
# The CI job of a pull request: ci/pull-request.sh <base> <head>
set -euo pipefail

pnpm lint
pnpm test
if [[ "$(python3 ci/browser_tests.py "$1" "$2")" != skip ]]; then
  pnpm test:browser
fi
