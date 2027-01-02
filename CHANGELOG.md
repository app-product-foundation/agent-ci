# Changelog

Each release says whether the review output changes. Prompt changes are behaviour changes.

## [1.4.0] - 2027-01-01

**The review output changes**: the review reports more findings at once (app-product-foundation/agent-ci#53).

- The review contract tells both lanes to report everything in one review, and to go through every new or changed
  function again before the comment is written. On the first version of one large pull request it found 66%
  of the known bugs instead of 51% (10 runs); on a second one there was no clear difference. Expect more minor,
  non-blocking findings. A review costs 5 to 10% more.
- The comment format, the verdict marker, the inputs and the check names are the same. Callers only bump the pin.

## [1.3.4] - 2026-12-24

A fix for the path lists of the shared checks (app-product-foundation/agent-ci#32), and upkeep for a public
repository (app-product-foundation/agent-ci#41). The review output does not change. There is no release 1.3.3.

- A malformed pattern in `product-paths`, `e2e-paths`, `audit-paths` or `infra-paths` now fails `Plan` with the
  pattern and the reason, and every check runs. Before, `apps/web/** # UI` matched nothing, so its check was
  skipped while CI stayed green. The same holds for quotes around a pattern, a leading `- `, a space after `!`,
  a trailing comma, an empty, `.` or `..` segment, an invisible character, and several patterns on one line
  after `**`. The README lists the rules under "Path lists".
- **Callers bump the pin.** Lists without such a pattern behave as before. If `Plan` fails after the update, move
  the comment to its own line, or correct the pattern as the message says. Only a path that really contains
  such a character, for example `docs/Issue #1.md`, worked before and must change: `docs/Issue*1.md`.
- The review lanes install GitHub CLI 2.108.0 instead of 2.102.0.
- README and SECURITY.md: do not run pull requests from forks on CodeBuild in a public repository, and set
  `allowed-author` to your own login.
- New CONTRIBUTING.md, and a weekly check for downloaded tools that are behind.

## [1.3.2] - 2026-12-24

**Security: every caller of the Claude review should move to this release**
(app-product-foundation/agent-ci#34). In earlier releases Claude could run `gh pr view`, `gh pr diff` and
`gh issue view`. Such a command runs with the job's tokens in its environment, so text in a pull request or
an Issue that misled Claude could have exposed them. No such case is known.

- Claude has Read, Grep and Glob only, inside the checkout, the rules and the prepared files: no shell, no
  web tools, no MCP servers.
- A new step writes the pull request, its diff and the Issues it closes to files before Claude runs. Issue
  comments count only from owners, members and collaborators.
- The runner needs Git 2.41 or later, which GitHub-hosted runners have. A direct caller of the composite
  action must give `base-sha` with `rules-ref: head` too.
- **Review output may change:** the prompts name these files instead of commands. The comment format, the
  verdict marker, the inputs and the check names are the same. `checks.yml` does not change; its callers
  only bump the pin.

## [1.3.1] - 2026-12-24

A fix for the shared checks (app-product-foundation/agent-ci#31). The review output does not change, and
callers only bump the pin.

- `action/setup-project` puts the directory of the real Node.js binary first on `PATH`. Before, `node` was a
  pnpm shim that needed a variable from the job: a process with its own environment, for example a test
  that runs a script with only `PATH` set, failed on CodeBuild Lambda, where the home is read-only, and
  installed a second Node.js where the home is writable.

## [1.3.0] - 2026-12-24

One shared check flow for products (app-product-foundation/agent-ci#28). The review output does not
change: the prompts, the comment format, the verdict marker, the inputs and the check names of the
review are the same as 1.2.0, and its callers only bump the pin.

- New reusable workflow `checks.yml`: format, lint, typecheck, tests and build in one job, a secret scan,
  E2E and a dependency audit. A product passes its commands and paths; see README "Shared checks".
- Path lists decide whether E2E and the audit run, and set the output `infra`. The optional `product-paths`
  does the same for `Checks` and `Build`, and sets the output `product`.
- A push skips a check that already passed on an identical Git tree, except the secret scan; `run-all: true` turns every skip
  rule off. ADR 0005 records what is trusted.
- It runs on GitHub-hosted runners or on CodeBuild Lambda, chosen as in `claude-review.yml`.
- `scripts/action-ref.sh` now keeps the refs of both reusable workflows in step.

## [1.2.0] - 2026-12-22

The reviews always use the newest Sonnet (app-product-foundation/agent-ci#25). **Review output
changes:** the model moves from Sonnet 5.5 to the newest one, Sonnet 5.6 today, and later moves on by
itself. The prompts, the comment format, the verdict marker and the check names are the same.

- `model` defaults to the alias `sonnet` instead of `claude-sonnet-5-5`.
- New input `claude-code-version`, default `latest`: each lane installs the latest Claude Code, because
  the CLI decides what `sonnet` means. If the install fails, the lane warns and uses the version
  `claude-code-action` pins.
- To keep the old behaviour, set `model: claude-sonnet-5-5` and `claude-code-version: bundled`.
- ADR 0004 records why the CLI is not pinned.

## [1.1.0] - 2026-12-21

Two actions that keep run-time secrets out of job logs (app-product-foundation/agent-ci#21). **Review
output may change:** the security lane's prompt has a new point, so it can report unmasked run-time
secrets that it did not report before. The code lane's prompt, the comment format, the verdict marker,
the inputs and the check names are the same as 1.0.4; callers of the review only bump the pin.

- New composite action `action/load-ssm-secret`: reads one SecureString from AWS SSM with the job's own
  credentials, registers the mask, then exports the value under the name the caller chose. Values with
  `%` and with several lines are exported exactly. A missing, empty or non-SecureString parameter fails
  the step, and no message includes the value.
- New composite action `action/check-secret-masking`: scans the workflows and composite actions and
  fails when a value read at run time (AWS SSM and Secrets Manager, gcloud, az, vault, op) is written to
  `$GITHUB_ENV` or `$GITHUB_OUTPUT` before it is masked. An exception needs a written reason:
  `# agent-ci: allow-unmasked-secret -- <reason>`. It is a guard against mistakes, not proof: the README
  lists what it does not see.
- `prompts/review/security.md`: new point "Unmasked run-time secrets in CI".
- README: how to adopt both actions, and their limits. ADR 0003 records why the check is our own.
- CI runs the check on this repository, and runs `load-ssm-secret` on a hosted runner against a stub
  `aws` with a fake value.

## [1.0.4] - 2026-12-01

`claude-code-action` v1.0.261 → v1.0.289 (app-product-foundation/agent-ci#14). **Review output does
not change:** the prompts and the rendered prompt snapshots are identical to 1.0.3.

- The new action starts agent mode in auto mode, where a tool call outside `--allowedTools` runs if a
  safety review passes it. The lanes now pass `--permission-mode default` (the last mode given
  wins, and ours comes after the action's), so the allowlist stays a hard limit. `Edit`, `Write`
  and `NotebookEdit` are also denied outright.
- Bun 1.3.14 → 1.4.4 in `scripts/install-tools.sh`, the version the new action pins; it passes
  `--tsconfig-override`, which older Bun rejects.
- Behaviour of the new action that callers may notice:
  - `AGENTS.md` in the checkout is restored to the base branch's version before Claude runs, so
    with `rules-ref: head` Claude reads the base `AGENTS.md`, not the pull request's.
  - For pull requests by authors without write access (Dependabot included), tool config files in
    the checkout (`.npmrc`, `bunfig.toml`, `package.json` scripts) are restored from the base branch,
    and the action logs a warning about the lanes' `gh` Bash rules.
  - Fork pull requests are skipped by the action unless `allow_fork_prs` is set. The reusable
    workflow's gate already skips them, so nothing changes there.
- Tests: `tests/test_action.py` fails if the permission mode changes or a write-tool deny is removed.

## [1.0.3] - 2026-11-26

Security hardening (app-product-foundation/agent-ci#10). **The prompt changes, so the rendered
prompt snapshots change;** the comment's content rules (heading, findings format, verdict lines and
marker) are the same as 1.0.2. Update from 1.0.2: the `.git` read deny in 1.0.2 alone does not keep
a prompt-injected pull request from getting the job's token into a review comment.

- Claude no longer posts the comment. `gh pr comment` is removed from its allowed tools, so it has
  no write tool at all; the prompt asks for the comment as Claude's final reply.
- A new step in the composite action, `scripts/post-comment.py`, posts that reply with the
  action's token. It withholds a reply that contains the job's GitHub or Claude token (also
  base64-encoded) or a credential-shaped string, posts a fixed notice without a merge verdict in its
  place, and fails the lane. This check is a second layer: other encodings (hex, split or reversed
  text) pass it, so the first layer remains that Claude cannot read the tokens.
- Claude's file tools are also denied `/proc/` (`Read(//proc/**)`), where process environments
  hold the job's tokens.
- The "Show the Claude error" step runs only when Claude itself failed, so a withheld reply is
  never printed to the log.
- Tests: `tests/test_post_comment.py`, and `tests/test_action.py` now fails if a write tool comes
  back or a deny is removed.

## [1.0.2] - 2026-11-23

Tool restriction hardened (app-product-foundation/agent-ci#7). **Review output does not change:**
the prompts and the rendered prompt snapshots are identical to 1.0.1.

- The composite action passes `--disallowedTools "Read(./.git/**)"` to Claude Code; the deny also
  applies to Grep and Glob. In agent mode `claude-code-action` writes `github_token` into the
  origin URL in `.git/config`, so a prompt-injected pull request could otherwise ask Claude to read
  that file and quote the token in its comment. A downstream caller previously passed this deny
  itself and lost it when adopting agent-ci 1.0.1.
- New test `tests/test_action.py` fails if the deny is removed or the allowed tools widen.

## [1.0.1] - 2026-11-23

Public release (app-product-foundation/agent-ci#6). **Review output does not change:**
the prompts and the rendered prompt snapshots are identical to 1.0.0.

- The repository moved to `app-product-foundation/agent-ci`. Every self-reference, including the
  reusable workflow's composite action ref, now names the new owner. Callers pinned to 1.0.0 keep
  working through GitHub's redirect, but should bump to 1.0.1.
- Removed product-, machine- and person-specific references from comments, docs and tests. The
  `agent-merge-check` regex parity test now reads the tool's path from `AGENT_MERGE_CHECK` and is
  skipped when it is unset.
- ADR 0001 now records the public repository under app-product-foundation, why public is safe, and
  the repository settings applied after publishing.

## [1.0.0] - 2026-11-22

First release, made before the repository was published (app-product-foundation/agent-ci#3, design in app-product-foundation/agent-ci#2). The public history starts at 1.0.1, so there is no 1.0.0 tag.

- Reusable workflow `.github/workflows/claude-review.yml` with the v1 inputs: `lanes`,
  `product-skill`, `product-prompt`, `rules-ref`, `merge-verdict`, `allowed-author`, `model`,
  `runner`, `codebuild-project`, `codebuild-image`, `timeout-minutes`, `comment-language`.
- Composite action `action/claude-review`: pinned gh 2.102.0 and Bun 1.3.14 installs with SHA-256
  checks and retries (x64 and arm64), the prompt renderer, `claude-code-action` v1.0.261 with
  read-only tools and `--setting-sources user`, and the Claude error printer.
- Prompts `prompts/review/{base,code,security,verdict}.md`, merged from the review workflows that
  products previously carried. The verdict rules and marker come from the one product that already
  used a merge gate.
- Review output, compared with the product copies: every lane gets the untrusted-data rule, the
  file/line/failure-scenario/fix format and a fixed comment heading; rules are read from the base
  commit by default; comments can be written in Japanese with `comment-language: ja`.
- Defaults applied for the open decisions in #2: `comment-language: en`, `rules-ref: base`, and
  product extras in `.github/claude-review.md` with `## code`, `## security` and `## scope`.
