#!/usr/bin/env bash
# The CI job of a pull request: ci/pull-request.sh <base> <head>
set -euo pipefail

pnpm lint
pnpm test
pnpm test:browser
