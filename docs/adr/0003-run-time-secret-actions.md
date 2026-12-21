# ADR 0003: Composite actions for run-time secrets, and our own masking check

- Status: accepted (2026-12-21)
- Issue: https://github.com/app-product-foundation/agent-ci/issues/21
  (parent: https://github.com/app-product-foundation/agent-ci/issues/20)

## Context

GitHub masks the secrets it stores. A value that a step reads from AWS SSM, Secrets Manager or another
store is not masked until the step prints `::add-mask::` for it. Written to `$GITHUB_ENV` without that,
it appears in the header of every later step. The code that does this correctly is short but easy to
get wrong: the mask must come before the write, must escape `%`, and must cover every line of the value.

Products need one correct way to load such a secret, and a check that finds the places that do it
themselves and get it wrong.

## Decision

### Two composite actions

- `action/load-ssm-secret` reads, masks and exports one SecureString.
- `action/check-secret-masking` scans the caller's workflows and composite actions.

They are composite actions and not reusable workflows:

- A masked environment variable exists only in the job that made it. A reusable workflow is a job of
  its own, so it could hand the value over only as an output, which is what we want to avoid.
- The caller's job already has the checkout, the AWS credentials and the runner. The actions use them
  and ask for no permission of their own.
- `github.action_path` gives an action its scripts at the pinned version (ADR 0002).

The logic is Python with the standard library only, run with `python3 -I`, so it needs no build, no
`node_modules` and no pip packages, also on minimal Linux arm64 runners. In `load-ssm-secret` the value
stays in the Python process: it reaches no shell variable, which `set -x` would print, and no command line.

### Our own check, because no linter covers this

Checked on 2026-12-21. "Run" means that the tool was run on a fixture with two unmasked writes (SSM to
`GITHUB_ENV`, Secrets Manager to `GITHUB_OUTPUT`).

| Tool | Closest rule | What it covers | How checked | Source |
|---|---|---|---|---|
| zizmor 1.33.1 | `unredacted-secrets`, `github-env` | Fields taken from `fromJSON(secrets.X)`; attacker-controlled writes to `GITHUB_ENV`. Not values that a CLI reads. | Run; audit list read | [audits](https://docs.zizmor.sh/audits/) |
| actionlint 1.7.12 | none | No masking check. | Run; check list read | [checks](https://github.com/rhysd/actionlint/blob/main/docs/checks.md) |
| sisakulint 0.4.5 | `secret-in-log`, `unmasked-secret-exposure` | The closest. It follows shell values to the log, `GITHUB_ENV` and outputs, and understands `add-mask`, but starts only from the `secrets` context and the job token. | Source read, not run | [rules](https://github.com/sisaku-security/sisakulint/tree/v0.4.5/actions/rules) |
| CodeQL | `actions/unmasked-secret-exposure` | The expression `fromJson(secrets.X).y`. | Query read | [query help](https://codeql.github.com/codeql-query-help/actions/actions-unmasked-secret-exposure/) |
| poutine 1.1.7 | none | No masking rule. | Rule file names read | [rules](https://github.com/boostsecurityio/poutine/tree/main/opa/rego/rules) |
| octoscan 0.1.7 | none found | Its README does not mention masking. | README searched | [repository](https://github.com/synacktiv/octoscan) |
| ghalint 1.6.0 | none | `job_secrets` and `workflow_secrets` are about `env:`. | Policy list read | [policies](https://github.com/suzuki-shunsuke/ghalint#policies) |
| Semgrep registry | `unsafe-add-mask-workflow-command` | The opposite: it flags the use of `::add-mask::`. | Rule read | [rules](https://github.com/semgrep/semgrep-rules/tree/develop/yaml/github-actions/security) |
| Checkov | none found | No file mentions `add-mask`. | File names and a code search | [checks](https://github.com/bridgecrewio/checkov/tree/main/checkov/github_actions/checks/job) |

### A parser, not regexes

A regex can see that a block has a read, a mask and a write. It cannot see that the mask names another
variable, comes after the write, is in only one branch, is captured or redirected and so never reaches
the log, or covers a value from which the written one was derived. Those are the mistakes people make,
and a check that passes them gives false confidence.

So the script parses each `run:` block as shell and follows the values from the read to the write,
without running anything. When it cannot follow a block that has both a read and a write, it reports the
block and does not pass it.

It is a guard against mistakes, not proof. Where it cannot know whether a value still holds the secret,
because an unknown command handled it, it fails if the secret was not masked, and only warns if it was:
failing there would also stop ordinary steps that pass a masked token to a deploy script and keep the
URL it prints.

## Consequences

- **Maintenance cost.** The check is about 2,300 lines in one file, most of them a small shell parser and
  evaluator, and only someone who understands the evaluator can change it safely. One review pass before
  the first release found about ten ordinary forms that it missed; they are fixed, but expect more. For a
  new miss, add a row to the test tables first, and prefer a "may be" finding to more shell semantics.
- **The simpler exit.** If the upkeep costs too much, replace the check with a rule that every such read
  must go through `load-ssm-secret`. That needs only a search for the reads, not a shell evaluator. The
  price is that correct hand-written masks fail too, and that reads from stores other than SSM need an
  exception or an action of their own.
- **When to retire it.** Drop it when a maintained linter treats store reads (`aws ssm get-parameter`,
  `aws secretsmanager get-secret-value` and similar) as a source of secrets and finds the writes in
  `tests/fixtures/secret-masking`. sisakulint is the likeliest, as it already follows shell values to the
  same places; proposing those sources there is the way to get rid of this script. Look again when the
  parser needs a large change.
- **Limits.** Scripts that a workflow calls, JavaScript, and values passed between steps or jobs are not
  followed. Secrets printed to the log (`set -x` included), `::stop-commands::`, stores that are not in the
  list and temporary credentials from `aws sts` are not detected (README.md, "Checking for unmasked
  secrets"). The security review lane is told to look for the
  same mistake, and it reads the diff without these limits, but it gives no guarantee either.
- **False positives.** A public value kept next to secrets is reported. The exception comment needs a
  written reason, so each one can be reviewed.
- Both actions are under `action/`, so changing one also needs a new pin of the review action's ref
  (ADR 0002), although the review does not use them.
- Products adopt each action on their own; the Claude review does not depend on them.
