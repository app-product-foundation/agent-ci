# Evaluation set of the Claude review

Small synthetic pull requests with the findings that a good review reports. Use them to see whether a change to
`prompts/review/` makes the review better, worse or only longer.

```sh
scripts/eval-review.py                                     # the working tree, 3 runs of each case
scripts/eval-review.py --ref origin/main --ref worktree    # before and after a change
scripts/eval-review.py --case upload-schema --runs 1 --output /tmp/result.json
```

It runs on demand only, never in CI. It calls Claude with your own login: one version with 3 runs of every case
takes about 90 seconds and 3.30 USD at list prices with Sonnet, including the judge.

**The script runs Python code from each ref.** Read `action/claude-review/` of somebody else's branch before you
measure it.

## How it works

For each ref, the script takes the prompts, `prepare-pull-request.py`, `render-prompt.py` and the `claude_args` of
`action.yml` from that ref. So a run has the prompts, the default model, the tools and the limits of the real lane. Two
things differ: the rules are read from the head (`rules-ref: head`), and there is no product skill or product prompt. Claude runs in safe
mode, without your own instructions, plugins and hooks. A second Claude call compares the comment with the expected
findings; it does not know which ref wrote the comment.

| Column | Meaning |
|---|---|
| Found | Expected findings that the comment reports |
| False positives | Findings in a case without a bug |
| Other findings | Findings beyond the expected ones, in a case with a bug. Many are valid: read them in `--output` |
| Wrong verdicts | The merge verdict is missing or is not the expected one |

## Read the result

- Runs differ. Compare the ranges, not one number, and use at least 3 runs. Ranges that overlap are no improvement.
- All expected findings are found today (below), so the set can show that a change makes the review worse, but not
  that it finds more. To judge an addition, first add a case that the current prompts miss.
- A review that failed is left out for every ref, and the report says so. Run again before you decide.
- The cases are much smaller than most real pull requests.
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

Each expected finding has an `id`, the `problem` in one or two sentences with its cause, and the `skill`: the review
viewpoint that should find it. A case without a bug has an empty `expected`. Claude never sees the name of the case
or `case.json`, apart from the title, the issue and the body; do not give the bug away in them or in a code comment.

Then run the case and read the comments. A valid finding that you did not plan is a flaw of the case: fix it.

## Baseline

2027-01-01, prompts of v1.3.4, 19 cases, 3 runs, Claude Code 2.1.358:

| Model | Found | False positives per run | Other findings per run | Wrong verdicts per run | Cost per review (USD) |
|---|---|---|---|---|---|
| claude-sonnet-5-6 | 51/51 | 0-1 | 4-9 | 0 | 0.050 |
| claude-haiku-5-5 | 51/51 | 2-4 | 18-20 | 0 | 0.004 |
