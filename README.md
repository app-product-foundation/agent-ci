# agent-ci

Shared CI parts for product repositories:

| Part | What it does | Use it as |
|---|---|---|
| Claude review | Reviews each pull request in two lanes, `code` and `security`. | the reusable workflow [`claude-review.yml`](.github/workflows/claude-review.yml) |
| Shared checks | Format, lint, typecheck, tests, build, secret scan, E2E and dependency audit, with path rules and without repeating what an identical tree already passed. | the reusable workflow [`checks.yml`](.github/workflows/checks.yml) |
| [`action/load-ssm-secret`](action/load-ssm-secret/action.yml) | Reads one AWS SSM SecureString, masks it, then exports it as an environment variable. | a step in a job that needs the secret |
| [`action/check-secret-masking`](action/check-secret-masking/action.yml) | Fails when a workflow or composite action writes a secret it read at run time to `$GITHUB_ENV` or `$GITHUB_OUTPUT` unmasked. | a step in a CI job |

The parts are independent. The checks are described in [Shared checks](#shared-checks) and the two secret
actions in [Run-time secrets](#run-time-secrets); **repositories that already call the Claude review have nothing
to change** to keep it working.

## Claude review

Design: [#2](https://github.com/app-product-foundation/agent-ci/issues/2). The **skeleton** of the Claude reviews lives here: gates, runner selection, tool installs, the
`claude-code-action` pin, the review contract and the merge verdict format. The **product's review
viewpoints** stay in the product: `AGENTS.md`, `.agents/skills/<product>-dev/SKILL.md`, and an
optional `.github/claude-review.md`.

Each pull request gets two review lanes, each posting exactly one comment:

| Lane | Check name | Comment heading | Focus |
|---|---|---|---|
| `code` | `<caller job> / Claude review` | `Claude review` | correctness bugs, anemic domain models, layering, DRY, Atomic Design |
| `security` | `<caller job> / Claude security review` | `Security review` | high-confidence, exploitable vulnerabilities only |

The reviews never block a merge: lanes use `continue-on-error`, and a `HOLD` verdict does not fail
them. They run only for non-draft, same-repository pull requests that `allowed-author` opened and
pushed, and only when `CLAUDE_CODE_OAUTH_TOKEN` is passed. Without the token the
`Claude review gate` job prints a notice and no lane runs.

### Adopting it

Add `.github/workflows/claude-review.yml` to the product. It owns the triggers; everything else
comes from here:

```yaml
name: Claude review
on:
  pull_request:
    branches: [dev]
    types: [opened, synchronize, ready_for_review, reopened]
    # paths: [...]            # optional, product-owned
concurrency:
  group: claude-review-${{ github.event.pull_request.number }}
  cancel-in-progress: true
permissions:
  contents: read
  pull-requests: write
  issues: read
jobs:
  claude:
    uses: app-product-foundation/agent-ci/.github/workflows/claude-review.yml@<SHA of v1.3.4> # v1.3.4
    with:
      allowed-author: <your GitHub login>   # the only author whose pull requests are reviewed
      product-skill: .agents/skills/<product>-dev/SKILL.md
      merge-verdict: false
    secrets:
      CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

Pin the full commit SHA of the release tag, with the tag as a comment, as for every other action:

```sh
gh api repos/app-product-foundation/agent-ci/commits/v1.3.4 --jq .sha
```

Then:

1. Create the token with `claude setup-token` and store it with
   `gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo <owner>/<repo>`.
   `secrets: inherit` does not cross organizations, so the caller passes the secret explicitly.
2. Let Dependabot propose release bumps (`package-ecosystem: github-actions`).
3. Update anything that names the old check: branch protection, merge-gate configuration (for
   example `.agents/agent-merge.json` `required_checks`), and review-coverage workflows. Checks are now reported as
   `claude / Claude review` and `claude / Claude security review` (`<caller job> / <lane job>`).

A product that needs its own job layout can call the composite action directly:
`uses: app-product-foundation/agent-ci/action/claude-review@<SHA> # vX.Y.Z` after `actions/checkout` with
`fetch-depth: 0` and `persist-credentials: false`. See [`action/claude-review/action.yml`](action/claude-review/action.yml).

### Inputs

| Input | Default | Purpose |
|---|---|---|
| `lanes` | `["code","security"]` | Lanes to run, as a JSON list. |
| `product-skill` | `""` | Path to `.agents/skills/<product>-dev/SKILL.md`. |
| `product-prompt` | `.github/claude-review.md` | Optional product prompt; see below. |
| `rules-ref` | `base` | Where `AGENTS.md`, the skill and `product-prompt` are read from: `base` (the PR's base commit, recommended) or `head`. |
| `merge-verdict` | `false` | Append the [merge verdict](prompts/review/verdict.md) that `agent-merge-check` reads. |
| `allowed-author` | `Kazy1014` | The only PR author and actor the reviews run for. Set your own login: for everyone else the jobs are skipped, without a message. |
| `model` | `sonnet` | Claude model. The alias follows the newest Sonnet; a full ID such as `claude-sonnet-5-6` pins one. See [Model](#model). |
| `claude-code-version` | `latest` | Claude Code version: `latest`, `stable`, `X.Y.Z`, or `bundled` (the one `claude-code-action` pins). |
| `runner` | `"ubuntu-latest"` | `runs-on` as JSON: a string or a list of labels. A bare label also works. |
| `codebuild-project` | `""` | When set, run on `codebuild-<project>-<run id>-<attempt>` with `image:<codebuild-image>` instead of `runner`. |
| `codebuild-image` | `arm-lambda-nodejs24` | CodeBuild image label. |
| `timeout-minutes` | `0` | Lane timeout; `0` means 20, or 13 with `codebuild-project` (Lambda stops a build after 15 minutes). |
| `comment-language` | `en` | `en` or `ja`. The verdict lines stay in English. |

Secret: `CLAUDE_CODE_OAUTH_TOKEN` (optional; without it the reviews skip).

The lane jobs need `contents: read`, `pull-requests: write` and `issues: read`, so the caller must
grant at least those.

#### Model

The reviews use the newest Sonnet without a release here or a bump in the product. Claude Code
resolves the `sonnet` alias, and only a recent version knows a new model, so each lane installs the
latest Claude Code. If that install fails, the lane warns and uses the version `claude-code-action`
pins, whose `sonnet` can be an older model. The log of the review step shows the model that ran.

To keep a product on one model, set both `model` (a full ID) and `claude-code-version`. Why the CLI is
not pinned: [ADR 0004](docs/adr/0004-latest-model-and-cli.md).

#### Product prompt

`.github/claude-review.md` adds product-specific viewpoints without forking the skeleton. Its
level-two sections are appended to the matching lane; anything before the first section is
ignored, and other sections produce a warning:

```markdown
## code
Extra correctness and design rules for this product.

## security
The product's own attack surface, for example "any query not scoped to the caller's tenant id is an IDOR".

## scope
Paths to review or ignore; added to every lane.
```

This repository's own [`.github/claude-review.md`](.github/claude-review.md) is an example.

#### Rules from the base commit

With `rules-ref: base`, the action adds the PR's base commit as a separate Git worktree and tells
Claude to read `AGENTS.md`, the product skill and the product prompt from there. A pull request
therefore cannot change the criteria it is reviewed against; a PR that edits `AGENTS.md` is
reviewed against the previous rules, and its edit is reviewed as code.

Claude Code also runs with `--setting-sources user`, so it does not load `CLAUDE.md` or `.claude/`
settings from the checkout either.

#### What Claude can reach

A step before Claude writes the pull request, its diff and the Issues it closes to files, with Issue
comments only from owners, members and collaborators. Claude reads those, the checkout and the rules with
Read, Grep and Glob. It has no shell, no web tools, no MCP servers and no way to write; the action checks
its final reply for secrets and posts it. The step needs Git 2.41 or later on the runner.

### How the prompt is built

[`render-prompt.py`](action/claude-review/scripts/render-prompt.py) writes the prompt in a fixed
order, with plain `{{MARKER}}` replacement and no templating engine:

1. Context: repository, PR number, base branch, head SHA, lane.
2. [`prompts/review/base.md`](prompts/review/base.md): the contract shared by every lane
   (verified findings only, untrusted data, the comment as the final reply, a comment even
   without findings).
3. [`code.md`](prompts/review/code.md) or [`security.md`](prompts/review/security.md).
4. Product rules: `AGENTS.md`, the product skill, and the product prompt's lane and `scope` sections.
5. [`verdict.md`](prompts/review/verdict.md), only with `merge-verdict: true`. Its closing marker,
   `<!-- claude-review slug=<lane> sha=<head sha> verdict=PASS|HOLD -->`, is a contract with
   `agent-merge-check`, a merge gate that parses this marker; `tests/` holds a copy of its regex.

## Shared checks

[`checks.yml`](.github/workflows/checks.yml) runs a product's checks: one flow, one runner choice and
one set of skip rules, instead of a copy in every repository. The commands, the paths and the triggers
stay in the product, and so do its deploy steps.

| When | What runs |
|---|---|
| Every pull request | `Checks` (format, lint, typecheck, tests and build in one job) and `Secret scan` (gitleaks, full history) |
| Pull request that touches the matching paths | `E2E`, `Dependency audit`. The outputs `infra` and `product` let the caller gate its own jobs, such as `pulumi preview` |
| Push | `Secret scan`, and every configured check that did not already pass on an identical Git tree |
| The cron in `e2e-schedule` | The full E2E, unless it already passed on this tree |
| The cron in `audit-schedule` | The dependency audit |
| `run-all: true`, a manual run, or any other event | Every configured check, always |

### Adopting it

Add `.github/workflows/ci.yml`:

```yaml
name: CI
on:
  pull_request:
  push:
    branches: [dev]
  schedule:
    - cron: "0 18 * * *"    # daily: full E2E
    - cron: "30 23 * * 0"   # weekly: dependency audit
  workflow_dispatch:
concurrency:
  # The event name keeps a scheduled run and a push, which share a ref, from replacing each other.
  group: ci-${{ github.event_name }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
permissions:
  contents: read
  actions: read   # finds the earlier run that passed the same tree
jobs:
  checks:
    uses: app-product-foundation/agent-ci/.github/workflows/checks.yml@<SHA of v1.3.4> # v1.3.4
    with:
      check-commands: |
        pnpm format:check
        pnpm lint
        pnpm typecheck
        pnpm test
        pnpm build
      e2e-commands: pnpm --filter web e2e
      e2e-directory: apps/web
      e2e-report-path: apps/web/playwright-report
      e2e-paths: |
        apps/web/**
        packages/**
        pnpm-lock.yaml
      e2e-schedule: "0 18 * * *"
      audit-schedule: "30 23 * * 0"
      infra-paths: |
        infra/**
        services/**
        !**/*.md
  preview:
    needs: [checks]
    if: ${{ github.event_name == 'pull_request' && needs.checks.outputs.infra == 'true' }}
    # ... the product's own `pulumi preview`
  deploy:
    needs: [checks]
    if: ${{ !cancelled() && github.event_name == 'push' && needs.checks.result == 'success' }}
    # ... the product's own deploy
```

Pin the SHA of the release tag as for the review. Then:

1. **Check the project setup.** The workflow needs pnpm 11 or later, named in `packageManager` or
   `devEngines` of `package.json`, a `pnpm-lock.yaml`, and a Node.js version in `devEngines`,
   `.node-version`, `.nvmrc` or the input `node-version`.
2. **Keep the pull request and the push in one workflow file.** A push reuses only results of the same
   file. A deploy in another file cannot profit from the checks here.
3. **Do not put `paths:` on the triggers or an `if:` on the `checks` job** when its checks are required.
   GitHub then never reports `checks / Checks`, and the pull request waits forever. Use the path inputs:
   a job that they skip still reports its check, as skipped, which counts as passed.
4. **Update the names** in branch protection and merge gates: `checks / Checks`, `checks / Secret scan`,
   `checks / E2E`, `checks / Dependency audit` (`<caller job> / <job>`), and `checks / Build` if you use it.
   Require `checks / Plan` too.
5. **Look at the first secret scan.** It covers the whole history, so it can report an old finding.
   Revoke a real secret first; then list the finding in `.gitleaksignore`.
6. **Before production, set `run-all: true`** in the release workflow:

   ```yaml
   permissions:
     contents: read
     actions: read   # needed here too, or the workflow does not start
   jobs:
     checks:
       uses: app-product-foundation/agent-ci/.github/workflows/checks.yml@<SHA of v1.3.4> # v1.3.4
       with:
         run-all: true   # no path rules, no reuse: every check, the full E2E and the audit
         # ... the same commands as in ci.yml
   ```

### Inputs of the shared checks

| Input | Default | Purpose |
|---|---|---|
| `check-commands` | required | Commands of `Checks`, one per line. See [Commands](#commands). |
| `build-commands` | `""` | Commands of a second job, `Build`. Only for a build that does not fit in `Checks`. |
| `working-directory` | `.` | Directory of `package.json` and `pnpm-lock.yaml`. Every command runs there. |
| `node-version` | `""` | Node.js version. Empty reads `devEngines`, `.node-version` or `.nvmrc` in `working-directory`. |
| `fetch-depth` | `1` | Git history for `Checks` and `Build`; `0` is all of it. |
| `product-paths` | `""` | `Checks` and `Build` run only when a changed file matches. Also sets the output `product`. |
| `check-artifact-path` | `""` | Files, from the repository root, to keep for 7 days as the artifact `check-files`. A push that reuses `Checks` has no artifact, so a deploy must build its own files. |
| `build-cache-path` | `""` | Build tool cache to keep between hosted runs, such as `.turbo/cache`. |
| `secret-scan` | `true` | Turn it off only in a second call in the same workflow. |
| `e2e-commands` | `""` | E2E commands for pull requests and pushes. Empty: none there. |
| `e2e-full-commands` | `""` | E2E commands for `e2e-schedule` and `run-all`. Empty: `e2e-commands`. |
| `e2e-paths` | `""` | `E2E` runs only when a changed file matches. |
| `e2e-schedule` | `""` | Cron of the caller that runs the full E2E. |
| `e2e-directory` | `.` | Directory of the package that depends on Playwright, from the repository root. |
| `e2e-browsers` | `chromium` | Playwright browsers, separated by spaces. Empty installs none, for E2E without Playwright. |
| `e2e-report-path` | `""` | Files, from the repository root, to keep for 7 days as the artifact `e2e-report`. |
| `audit-commands` | `pnpm audit --audit-level high` | Audit commands; all of them run, also after a failure. Empty: no audit. |
| `audit-paths` | `pnpm-lock.yaml`, `pnpm-workspace.yaml`, `package-lock.json` in any directory | `Dependency audit` runs only when a changed file matches. |
| `audit-schedule` | `""` | Cron of the caller that runs the audit. |
| `infra-paths` | `""` | Sets the output `infra`. |
| `run-all` | `false` | Run every configured check: no path rules and no reuse. |
| `runner` | `"ubuntu-latest"` | `runs-on` as JSON: a string or a list of labels. A bare label also works. |
| `codebuild-project` | `""` | When set, run on `codebuild-<project>-<run id>-<attempt>` instead of `runner`. |
| `codebuild-image` | `arm-lambda-nodejs24` | CodeBuild image label. |
| `check-instance-size` | `8GB` | CodeBuild size of `Checks` and `Build`. The CPU of Lambda grows with its memory. |
| `e2e-instance-size` | `4GB` | CodeBuild size of `E2E`. The other jobs use `1GB`. |
| `timeout-minutes` | `0` | Timeout of `Checks`, `Build` and `E2E`; `0` means 30, or 13 on CodeBuild. |

Outputs: `product` and `infra`, each `false` only when the change is known and no file matches the list,
otherwise `true`. There are no secrets: the jobs run the pull request's code with a read-only token.

#### Commands

Each line is one command. It runs in its own `bash -euo pipefail`, so `VAR=x pnpm build` works, and an
`export` does not reach the next line. A line cannot continue on the next; put longer scripts in the
repository. `Checks` stops at the first failure. The job summary lists how long each command took.

#### Path lists

One pattern per line, from the repository root. `*` matches within a directory, `**` across directories,
`!` excludes, and the last matching pattern decides, as in `on.<event>.paths`. **`[...]` is literal**, for
paths such as `app/[id]/**`: write `**/*.jsx` and `**/*.tsx`, not `**/*.[jt]sx`.

**A comment needs its own line**, starting with `#`:

```yaml
e2e-paths: |
  # UI
  apps/web/**
```

A malformed pattern would match nothing and silently skip a check, so `Plan` fails, names the pattern and
the reason, and every check runs. It rejects:

- a comment after a pattern (a space, then `#`). `#` elsewhere in a path is fine: `src/C#/**`;
- `?`, `{}`, `\`, a second `!`, and a space after `!`;
- a quote at the start or the end, a `- ` at the start, a comma at the end, and an invisible character;
- `/` or `./` at the start, `/` at the end, and any empty, `.` or `..` segment;
- `**` followed by a space, a comma or `#`, as when YAML's `>` joins the lines of a list into one.

If a real path contains one of these, write `*` in its place: `docs/Issue*1.md` for `docs/Issue #1.md`.
Spaces around a pattern and Windows line endings do not matter. A well-formed pattern that matches no file,
such as a misspelled directory, is not reported.

- An empty list means always.
- A change to the calling workflow file matches every list.
- If the changed files cannot be found out, everything runs.
- On a push, the lists apply only when a pull request already passed the same tree, and the previous commit
  of the branch passed this workflow. Otherwise they are ignored, so neither an untested tree nor an earlier
  failure can reach a deploy behind an unrelated change.

#### Reusing the result of an identical tree

A merge commit usually has the same Git tree as the pull request's last run, because GitHub tests the
merge result. On a push, a check is skipped only when all of this is true:

- a run of the **same workflow file** in the **same repository** succeeded as a whole, not from a fork;
- it ran for the pushed commit, or for a head that the pushed merge commit merges, and no pull request run
  of this workflow for that head failed, was cancelled or is still running;
- it tested the **same tree**, and the same check, with the same commands, versions, runner and release of this
  workflow, succeeded there (a skipped job does not count).

If anything is missing or a lookup fails, the check runs. The secret scan always runs, because it covers the
history and not only the tree. A squash or rebase merge has no link to the
tested head, so its checks always run. The scheduled E2E follows the same rule, so it runs only when the
branch changed; the scheduled audit always runs, because advisories appear without a commit.
A person with write access who edits the workflow on another branch could still forge a result; where that
is not acceptable, set `run-all: ${{ github.event_name == 'push' }}`. Why it works this way, and that risk:
[ADR 0005](docs/adr/0005-identical-tree-reuse.md).

#### On CodeBuild Lambda

Set `codebuild-project` (for example `${{ vars.CI_RUNNER == 'codebuild' && '<project>' || '' }}`). The
workflow then keeps every timeout below Lambda's 15 minutes, moves `HOME` to a writable directory, and
uses no pnpm or browser cache.

- If `Checks` does not finish in 13 minutes, move the build to `build-commands`, or raise
  `check-instance-size`.
- `E2E` gets a Chromium built for Amazon Linux, on Arm images only. It exports `CHROMIUM_EXECUTABLE_PATH`
  and `CHROMIUM_LIBRARY_PATH`, and `playwright.config` must use them:

  ```ts
  const executablePath = process.env.CHROMIUM_EXECUTABLE_PATH;
  // in `use`:
  launchOptions: executablePath
    ? {
        executablePath,
        args: ["--no-zygote"],   // Lambda forbids the namespaces of Chromium's sandbox
        env: { ...process.env, LD_LIBRARY_PATH: process.env.CHROMIUM_LIBRARY_PATH ?? "" },
      }
    : {},
  ```

**In a public repository, do not run pull requests from forks on CodeBuild.** The checks run the pull
request's own code: its scripts, its tests and its dependencies. On a GitHub-hosted runner that is a
throwaway machine without secrets. On CodeBuild it is a machine in your AWS account, with the project's
service role and network. Use hosted runners for forks:

```yaml
codebuild-project: ${{ (github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository) && '<project>' || '' }}
```

The author of a fork can edit this line in their pull request, so also require approval for workflow runs
of all external contributors (Settings, Actions), read changes to `.github/` before you approve, and give
the service role only what the build needs.

#### More than one package

A repository with several lockfiles calls the workflow once per package, in jobs with different names,
with its own `working-directory` and paths. Set `secret-scan: false` in all but one, and
`check-artifact-path` and `e2e-report-path` in one only, because artifact names are fixed.

## Run-time secrets

GitHub masks the secrets stored in GitHub. It does not mask a value that a step reads from AWS SSM,
Secrets Manager or another store while the job runs. Once such a value is in `$GITHUB_ENV`, the runner
prints it in the header of every later step, and anyone who can read the log can read the secret.

### Loading a secret from SSM

Before:

```yaml
- run: |
    TOKEN=$(aws ssm get-parameter --name /example/app/token --with-decryption \
      --query Parameter.Value --output text)
    echo "APP_TOKEN=$TOKEN" >> "$GITHUB_ENV"   # every later step prints it
```

After, as a complete workflow:

```yaml
name: Deploy
on:
  push:
    branches: [main]
permissions:
  contents: read
  id-token: write   # lets configure-aws-credentials get an OIDC token
jobs:
  deploy:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: aws-actions/configure-aws-credentials@789683517d297d8e6dae7a179e3ab5483a61a739 # v6.3.3
        with:
          role-to-assume: arn:aws:iam::<account-id>:role/<role>
          aws-region: us-east-1
      - uses: app-product-foundation/agent-ci/action/load-ssm-secret@<SHA of v1.3.4> # v1.3.4
        with:
          parameter-name: /example/app/token
          env-name: APP_TOKEN
      - run: ./deploy.sh   # reads $APP_TOKEN; the log shows ***
```

Pin the SHA of the release tag as for the review (`gh api` command above).

| Input | Required | Purpose |
|---|---|---|
| `parameter-name` | yes | Name or ARN of the parameter. It must be a `SecureString`. |
| `env-name` | yes | Variable to export. Names that change how the runner or later steps work are rejected: `PATH`, `HOME`, `NODE_OPTIONS`, and anything that starts with `GITHUB_`, `RUNNER_`, `ACTIONS_`, `INPUT_`, `LD_` and similar. |
| `aws-region` | no | Region of the parameter. Defaults to the job's AWS configuration. |

The action uses the credentials the job already has. They need only:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:us-east-1:<account-id>:parameter/example/app/token"
    },
    {
      "Effect": "Allow",
      "Action": "kms:Decrypt",
      "Resource": "arn:aws:kms:us-east-1:<account-id>:key/<id of the key that encrypts the parameter>"
    }
  ]
}
```

The step fails, without exporting anything, when the parameter is missing, empty or not a
`SecureString`. Errors name the parameter and the AWS error code, never the value or what `aws`
printed. Values with `%` and with several lines are exported exactly.

Limits:

- **Every later step in the job sees the variable**, third-party actions included. Load the secret as
  late as possible, in a job that does little else.
- **Derived values are not masked.** The mask covers the whole value and each of its lines, not a JSON
  field or a substring that a later step takes out. Mask such a value yourself before using it.
- **Short lines hide too much.** Each line of a multi-line value becomes a mask, so a line that holds
  only `{` turns every `{` in the later log into `***`. Store JSON on one line.
- It needs `python3` and the `aws` CLI on the runner and installs neither. Windows runners are rejected.

### Checking for unmasked secrets

Add `.github/workflows/secret-masking.yml`:

```yaml
name: Secret masking
on:
  pull_request:
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: app-product-foundation/agent-ci/action/check-secret-masking@<SHA of v1.3.4> # v1.3.4
```

It scans the workflows and composite actions under `.github/`, and annotates the file and line of each
unmasked write. It runs nothing from the checkout and needs `python3`, but no credentials.

| Script exit code | Meaning | Step |
|---|---|---|
| 0 | Nothing found, or only warnings. | passes |
| 1 | At least one unmasked write, or a block that the check cannot follow. | fails |
| 2 | The scan could not be done, for example an unreadable file or an internal error. | fails |

| Input | Default | Purpose |
|---|---|---|
| `extra-paths` | `""` | More files or directories to scan, one per line, relative to the workspace: for example `action.yml`, or a directory with composite actions. |

It knows the reads of the `aws` (SSM and Secrets Manager), `gcloud`, `az`, `vault` and `op` CLIs; the
exact list is at the top of
[`check-secret-masking.py`](action/check-secret-masking/scripts/check-secret-masking.py). To fix a
finding, load the value with `load-ssm-secret`, or print its mask before the write:

```yaml
- run: |
    TOKEN=$(aws secretsmanager get-secret-value --secret-id example/app/token \
      --query SecretString --output text)
    echo "::add-mask::$TOKEN"
    echo "APP_TOKEN=$TOKEN" >> "$GITHUB_ENV"
```

That mask is for a value with one line. With several lines it masks the first and prints the rest, so
mask those line by line. The runner also decodes `%25`, `%0A` and `%0D` in the command, so a value that
can hold one of them needs its `%` written as `%25` in the mask. `load-ssm-secret` does both.

A value derived from a secret, such as a field that `jq` takes out, needs its own mask. When a secret
goes through a command that the check does not know (`url=$(./deploy "$TOKEN")`) and the result is
written, the result may or may not hold the secret: this **fails** if `$TOKEN` is not masked, and is
only a **warning** if it is. Read those warnings, because a mask on `$TOKEN` does not cover a changed copy.

When the value is not a secret, say so on the line of the write or directly above it. The reason is
required and is listed in the log; an exception that matches no write gives a warning:

```yaml
- run: |
    HOST=$(aws ssm get-parameter --name /example/app/host --with-decryption \
      --query Parameter.Value --output text)
    # agent-ci: allow-unmasked-secret -- a public host name, stored next to the secrets
    echo "APP_HOST=$HOST" >> "$GITHUB_ENV"
```

The check is a guard against mistakes, not proof that no secret leaks. It does not see:

- scripts that a workflow calls (`run: ./load.sh`), and JavaScript in `actions/github-script`;
- values passed from one step or job to another;
- a secret printed straight to the log, also by `set -x` before the read;
- reads from stores that are not in its list, for example `sops` or `doppler`, and temporary credentials
  from `aws sts`;
- masks that do not work because of `::stop-commands::`, or because they cover a whole `KEY=value` line
  and not the value alone.

It does not follow PowerShell and other shells: a block with both a known read and `GITHUB_ENV` or
`GITHUB_OUTPUT` is reported there even if it masks the value.

Why it is a separate check and not an existing linter:
[ADR 0003](docs/adr/0003-run-time-secret-actions.md).

## Versioning

Releases are SemVer tags `vX.Y.Z`; there is no moving `v1` tag. One version covers the
review, the shared checks and both secret actions. A breaking change to the inputs of any of them, the
verdict marker or check names is a major release. A change that makes `check-secret-masking` report more can fail a
caller's CI, so it is listed in [`CHANGELOG.md`](CHANGELOG.md), as is a prompt change, which changes
review output. Both can come in a minor release.

The reusable workflows use the composite actions by commit SHA. A commit cannot contain its own
SHA, so the refs point at the latest earlier commit that changed `action/` or `prompts/`, and CI
checks that those trees are identical. This covers all of `action/`, so a change to a secret action
needs the new pin too. To change an action or the prompts:

1. Commit the change to `action/` or `prompts/` (and `tests/`).
2. Run `scripts/action-ref.sh pin vX.Y.Z` with the next release and commit the result.

To release, after the PR is merged into `main` with a merge commit:

```sh
git tag -a vX.Y.Z -m vX.Y.Z <merge commit> && git push origin vX.Y.Z
gh release create vX.Y.Z --repo app-product-foundation/agent-ci --verify-tag --notes-file <notes>
```

CI on the tag runs `scripts/action-ref.sh check vX.Y.Z`, which also requires the comment of
the action refs and `CHANGELOG.md` to name the tag.

## Development

```sh
python3 -m unittest discover -s tests          # all tests, with a stubbed aws
UPDATE_SNAPSHOTS=1 python3 -m unittest discover -s tests   # after an intended prompt change
scripts/action-ref.sh check
actionlint && shellcheck action/*/scripts/*.sh scripts/*.sh && zizmor .
python3 -I action/check-secret-masking/scripts/check-secret-masking.py --extra-paths action
```

[`ci.yml`](.github/workflows/ci.yml) runs the same checks on GitHub-hosted runners. It also runs
`load-ssm-secret` there against a stub `aws` with a fake value, and a later step checks that the
exported variable is exact.
[`dogfood-review.yml`](.github/workflows/dogfood-review.yml) reviews this repository's own pull
requests with the reusable workflow from the PR, with `merge-verdict: true`.
[`tool-versions.yml`](.github/workflows/tool-versions.yml) fails once a week when a tool that a script
downloads is behind, because Dependabot does not see those versions.
[`dogfood-checks.yml`](.github/workflows/dogfood-checks.yml) runs the shared checks on the small product in
`tests/fixtures/checks-product`.

[`evals/review/`](evals/review/README.md) measures the Claude review on example pull requests. It runs on demand
and uses your own Claude login.

How to propose a change and take in updates: [CONTRIBUTING.md](CONTRIBUTING.md). Decisions are recorded in
[`docs/adr/`](docs/adr/).

## Security and licence

Report vulnerabilities as [SECURITY.md](SECURITY.md) describes. The code is under the
[MIT License](LICENSE).
