#!/usr/bin/env bash
# Runs in GitHub Actions, in a job of its own, on files that an earlier job built.
set -euo pipefail

npm pack --ignore-scripts
