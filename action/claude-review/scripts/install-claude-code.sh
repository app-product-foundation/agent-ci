#!/usr/bin/env bash
# Install Claude Code for one review lane, and hand it to claude-code-action.
#
# The `sonnet` alias resolves inside Claude Code, so only a new CLI knows the newest Sonnet. The
# version claude-code-action pins is days or weeks behind, so by default this installs the latest one
# (docs/adr/0004-latest-model-and-cli.md).
#
# CLAUDE_CODE_VERSION: latest, stable, X.Y.Z, or bundled (the version claude-code-action pins).
# Writes `executable=<path>` to GITHUB_OUTPUT. When the install fails it warns and leaves the output
# empty, and claude-code-action then installs its pinned version: a download problem does not cost
# the review, only the newest model.
set -euo pipefail

: "${CLAUDE_CODE_VERSION:?CLAUDE_CODE_VERSION is not set}"
: "${RUNNER_TEMP:?RUNNER_TEMP is not set}"
: "${GITHUB_OUTPUT:?GITHUB_OUTPUT is not set}"

if [ "$CLAUDE_CODE_VERSION" = bundled ]; then
  echo "install-claude-code: using the version claude-code-action pins"
  exit 0
fi
if ! [[ $CLAUDE_CODE_VERSION =~ ^(latest|stable|[0-9]+\.[0-9]+\.[0-9]+)$ ]]; then
  echo "::error title=Claude review::claude-code-version must be latest, stable, bundled or X.Y.Z"
  exit 1
fi

installer="$RUNNER_TEMP/agent-ci-claude-install.sh"
executable="$HOME/.local/bin/claude" # where Anthropic's installer puts it

# About three minutes at worst (3 x 20 s download, 100 s install), so that the fallback still fits in
# the 13 minutes a CodeBuild lane has.
limit=()
if command -v timeout >/dev/null; then limit=(timeout --kill-after=10 90); fi

# The installer checks the binary against the SHA-256 in the release manifest.
if curl -fsSL --retry 2 --retry-all-errors --retry-delay 3 --connect-timeout 10 --max-time 20 \
    -o "$installer" https://claude.ai/install.sh \
  && ${limit[@]+"${limit[@]}"} bash "$installer" "$CLAUDE_CODE_VERSION" \
  && version=$("$executable" --version); then
  echo "executable=$executable" >> "$GITHUB_OUTPUT"
  echo "install-claude-code: $version"
else
  echo "::warning title=Claude review::could not install Claude Code $CLAUDE_CODE_VERSION; using the version claude-code-action pins, so the review may use an older model"
fi
