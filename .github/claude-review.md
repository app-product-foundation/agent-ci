# Claude review extras for agent-ci

## code

This repository holds the shared CI parts that other repositories pin: the Claude review, the shared checks and two
secret actions. Check that:

- The marker line in `prompts/review/verdict.md` still matches the `MARKER` regex in
  `tests/test_render_prompt.py`, and both stay equal to the one in `agent-merge-check`.
- Inputs, check names (`Claude review`, `Claude security review`, and the job names in `checks.yml`) and
  the marker are not changed without a major version bump in `CHANGELOG.md`.
- The skip rules of `action/plan-checks` fail safe: when something is missing, wrong or cannot be read,
  the check runs. An input that changes what a job checks is in `SETTINGS`.
- A prompt change updates `tests/snapshots/` and has a `CHANGELOG.md` entry that says the review
  output changes.

## security

Callers pass `CLAUDE_CODE_OAUTH_TOKEN` and grant `pull-requests: write`. Treat any change that lets
pull request content reach a shell, gives Claude any tool besides Read, Grep and Glob or a
directory outside the checkout, the rules and the prepared pull request, or loosens the author, draft or same-repository gate as a vulnerability.

## scope

`tests/fixtures/` and `tests/snapshots/` are test data; review them only for consistency with the
prompts.

`evals/review/cases/` holds small examples with **planted bugs**. Do not report the bugs in them. Report a case whose
`case.json` does not describe its change, that gives its bug away to the reviewer, or that contains anything from a
private product.
