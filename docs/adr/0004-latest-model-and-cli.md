# ADR 0004: The newest Sonnet, through an unpinned Claude Code

- Status: accepted (2026-12-22)
- Issue: https://github.com/app-product-foundation/agent-ci/issues/25

## Context

The owner wants every review to use the newest Sonnet automatically. A fixed model ID needs a release
here and a merged bump in every product for each new model.

Claude Code's `sonnet` alias follows the newest Sonnet, but the CLI version decides what it means:
Sonnet 5.6 needs Claude Code 2.1.354 or later
([model configuration](https://code.claude.com/docs/en/model-config)). `claude-code-action` pins a CLI
version in each release: v1.0.289, used here, installs 2.1.331, and v1.0.298, its newest release on
2026-12-22, installs 2.1.345. With the pinned CLI, `sonnet` still means Sonnet 5.5.

## Decision

- `model` defaults to `sonnet`.
- Each lane installs the latest Claude Code with Anthropic's installer, before `claude-code-action`,
  and passes it as `path_to_claude_code_executable`.
- When the install fails, the lane warns and `claude-code-action` installs the version it pins.
- `claude-code-version` and `model` let a product pin both.

## Alternatives

- **The alias with the pinned CLI.** A new model arrives only after a `claude-code-action` release, a
  release here and a bump in every product.
- **Pin the CLI version here.** The same delay, one step shorter.

## Consequences

- Reviews can change without a change here or in the product: a new model, or a new CLI. This is an
  exception to ADR 0001, where only a merged bump changes a review.
- Unpinned code from Anthropic runs with the job's tokens. `claude-code-action` already runs the
  unpinned installer script from the same host, and the installer checks the binary against the
  release manifest, so the trusted party is the same; what is lost is the fixed version.
- A CLI release that breaks the review, or does not work with the older Agent SDK in the pinned
  `claude-code-action`, reaches every product at once. The reviews do not fail a pull request, and
  `claude-code-version: bundled` is the way back.
- The tool restrictions are flags of the CLI (`--tools`, `--disallowedTools`, `--strict-mcp-config`,
  `--permission-mode`), so a CLI release that changes what they mean applies without a review here.
