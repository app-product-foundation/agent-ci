# Evaluation set of the Claude review

Small synthetic pull requests with the findings that a good review reports. Use them to see whether a change to
`prompts/review/` makes the review better, worse or only longer.

```sh
scripts/eval-review.py                                     # the working tree, 3 runs of each case
scripts/eval-review.py --ref origin/main --ref worktree    # before and after a change
scripts/eval-review.py --history --ref origin/main --ref worktree --runs 10  # the same on real pull requests
scripts/eval-review.py --case upload-schema --runs 1 --output /tmp/result.json
```

It runs on demand only, never in CI. It calls Claude with your own login: one version with 3 runs of every case
takes about 2 minutes and 4.40 USD at list prices with Sonnet, including the judge. A review of a history case costs
about 0.50 USD.

**The script runs Python code from each ref.** Read `action/claude-review/` of somebody else's branch before you
measure it.

## How it works

For each ref, the script takes the prompts, `prepare-pull-request.py`, `render-prompt.py` and the `claude_args` of
`action.yml` from that ref. So a run has the prompts, the default model, the tools and the limits of the real lane. Two
things differ for the small cases: the rules are read from the head (`rules-ref: head`), and there is no product skill
or product prompt. The history cases read the rules from the base, as the lane does. Claude runs in safe
mode, without your own instructions, plugins and hooks. A second Claude call compares the comment with the expected
findings; it does not know which ref wrote the comment.

| Column | Meaning |
|---|---|
| Found | Expected findings that the comment reports |
| False positives | Findings in a case without a bug |
| Other findings | Findings beyond the expected ones, in a case with a bug. Many are valid: read them in `--output` |
| Wrong verdicts | The merge verdict is missing or is not the expected one |

## Read the result

- Runs differ. Compare the ranges, not one number, and use at least 3 runs. With 3 runs, ranges that overlap
  are no improvement. For a smaller effect use 10 runs or more, and compare the findings of each run in `--output`.
- The small cases find a change that makes the review worse: nearly every finding in them is found today. Only the
  **history cases** show that a change finds more.
- Findings in clean cases and "other findings" can be valid. Read them before you call them noise.
- A review that failed is left out for every ref, and the report says so. Run again before you decide.
- `--model haiku` is a harder test of the prompts, not a measurement of the real lane.

## Add a case

Best are bugs that our review missed, and false positives that it reported.

**This repository is public. Never copy code, names or links from a private product.** Write a new small example
with the same kind of mistake.

```
cases/<name>/
  case.json     lane, title, issue, body, verdict (PASS, HOLD or ANY), expected, deleted
  base/         the files before the change
  head/         only the files that the change adds or replaces
```

A **history case** has no `base/` and `head/`, but `commits` with the full SHAs of two commits of this repository, and
usually a `product_prompt`. Use the first version of a pull request whose bugs came out in later review rounds or after
the merge. These findings are known to be missed, and the large change is part of the difficulty.

Each expected finding has an `id`, the `problem` in one or two sentences with its cause, and the `skill`: the review
viewpoint that should find it. A case without a bug has an empty `expected`. Claude never sees the name of the case
or `case.json`, apart from the title, the issue and the body; do not give the bug away in them or in a code comment.

Then run the case and read the comments. A valid finding that you did not plan is a flaw of the case: fix it.

## Baseline

2027-01-01, prompts of v1.3.4, claude-sonnet-5-6, Claude Code 2.1.358:

| Cases | Runs | Found | False positives per run | Other findings per run | Wrong verdicts per run | Cost per review (USD) |
|---|---|---|---|---|---|---|
| 23 small cases | 3 | 98/99 | 0 | 9-11 | 0 | 0.054 |
| `history-49` | 10 | 36/70 | - | 0-2 | 0 | 0.53 |
| `history-29` | 10 | 12/60 | - | 1-4 | 0 | 0.53 |
