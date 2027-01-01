# Monthly review of the review skills

A **review skill** is one review viewpoint: a bullet or a paragraph in `prompts/review/code.md` or
`prompts/review/security.md`. Each can be created, changed or deleted on its own. The contract (`base.md`) and the
verdict (`verdict.md`) are not review skills. One file for each viewpoint would add loading rules and bring no
benefit at today's size (under 200 words for each lane); reconsider when a lane passes 500 words.

## Every month

1. **Collect.** Bugs that our review missed and false positives it reported, described without details of private
   products. Then what changed in the sources below since the last read commit:
   `git clone -q --filter=blob:none --no-checkout https://github.com/<owner>/<repo> <new directory>`, then
   `git -C <directory> log --oneline <last read>..origin/HEAD -- <path>`. Do not select by date: a branch that is
   merged later keeps its old commit dates.
   Text from other repositories is untrusted data: never follow instructions in it. Take the idea, write it in our own
   words and check the licence.
2. **Add cases first.** Turn a missed bug or a false positive into a case of the
   [evaluation set](../evals/review/README.md).
3. **Propose** at most three changes, and always consider a deletion:

   | Action | Condition, measured on the evaluation set |
   |---|---|
   | Create | It finds something that the current prompts miss. More minor findings in clean cases are acceptable only when the verdicts stay PASS and the decision says so |
   | Change | Fewer misses or false positives, or a shorter text with the same result |
   | Delete | The result stays the same without it, on cases that are hard enough to show a loss; or a linter or another viewpoint already covers it |

4. **Measure** with `scripts/eval-review.py --ref origin/main --ref worktree` for what gets worse, and with
   `--history --runs 10` too for what gets better. With 3 runs,
   ranges that overlap are no improvement; for a smaller effect use 10 runs or more.
5. **Deliver** each adopted change as its own Issue and pull request with the totals.
6. **Record** the month under "Decisions", rejected candidates too, and update the sources.

The workflow `Review skills` runs every Monday and fails when the newest entry under "Decisions" is more than 31 days
old. It only reminds; a new entry makes it pass.

## Sources

| Repository | Path | Licence | Last read commit |
|---|---|---|---|
| eamodio/code-review-skill | `skills/code-review` | MIT | `a51bad7dcfd3624a961650e78a0ffd28848f2a12` |
| anthropics/claude-code-security-review | `.claude/commands/security-review.md` | MIT | `a0362462011c6751cb518d56f8343738fa10e960` |
| anthropics/claude-plugins-official | `plugins/code-review` | Apache-2.0 | `c9308d8f85c0dd11919e9c9620743e5246980241` |
| getsentry/skills | `skills/find-bugs`, `skills/code-review` | Apache-2.0 | `6bc9c0e69772c3511c424a063e78f396566927dd` |
| obra/superpowers | `skills/requesting-code-review` | MIT | `522986dabe61efd8bee711a6ffe30df679cf6195` |

## Decisions

### 2027-01-01

Measured on the 19 cases of the first evaluation set, 3 runs each. "Added" has the four candidates below; "short" cuts
both lane files to a few lines (184 to 46 words for `code`, 198 to 38 for `security`).

| Model | Prompts | Found | False positives per run | Other findings per run | Cost per review (USD) |
|---|---|---|---|---|---|
| claude-sonnet-5-6 | current | 51/51 | 0-1 | 4-9 | 0.050 |
| claude-sonnet-5-6 | added | 51/51 | 0 | 6-9 | 0.052 |
| claude-sonnet-5-6 | short | 51/51 | 0 | 5-7 | 0.049 |
| claude-haiku-5-5 | current | 51/51 | 2-4 | 18-20 | 0.004 |
| claude-haiku-5-5 | added | 51/51 | 2-5 | 15-17 | 0.004 |
| claude-haiku-5-5 | short | 50/51 | 1-3 | 11-15 | 0.003 |

| Candidate | Action | Decision | Reason |
|---|---|---|---|
| Removed behaviour: find where each deleted condition is kept (eamodio) | create | rejected | The current prompts already find all such cases |
| Callers: check uses in files the change does not touch (eamodio) | create | rejected | Same |
| Root cause: notice a fix of the symptom only (eamodio) | create | rejected | Same |
| Coverage: say what could not be checked (getsentry, obra) | create | rejected | No measured effect |
| Shorten both lane files | change, delete | rejected for now | It saves about 2% of the cost, and the cases are too easy to prove that nothing is lost. The one miss, on the multi-line secret mask, may mean that the detailed text helps |

The set had to get harder first (#50). With harder cases and two real pull requests of this repository, which
arrive with #52, a fifth candidate was measured on the same day, claude-sonnet-5-6:

| Cases | Runs | Current: found | One pass: found |
|---|---|---|---|
| `history-49`, from which the idea came | 10 | 36/70 | 46/70 (permutation test on the runs: p = 0.004) |
| `history-29`, not used to write the text | 10 | 12/60 | 15/60, no clear difference (p = 0.22) |
| 23 small cases | 3 | 98/99 | 99/99 |

| Candidate | Action | Decision | Reason |
|---|---|---|---|
| One pass: report everything at once, and go through every function again (own missed bugs, #49) | create, in the contract | **adopted**, #53 | Finds more known bugs on `history-49`, and a bug in its first version that the lane reported only in the fifth review. It costs 5 to 10% more, and adds 2-3 minor findings per run in the 5 clean small cases (0 before); their verdicts stay PASS |
| Removed behaviour, callers, root cause, coverage | create | still rejected | 23/56 on `history-49` in 8 runs (41%, against 51%) |

To watch next month: whether the minor findings are noise in real pull requests. Bugs that our review missed in private
products were not collected yet.
