# 5. Reuse a check result only for an identical Git tree

- Status: accepted
- Date: 2026-12-24
- Issue: app-product-foundation/agent-ci#28

## Context

A product runs its checks on the pull request and again on the push of the merge commit, before the
deploy. GitHub runs a pull request on the merge result, so both runs usually test the same files. The
second run costs as much as the first and finds nothing new, but it is needed whenever the branch moved
in between.

The deploy depends on this decision, so a wrong skip is worse than a check that runs twice.

## Decision

- **The Git tree is the identity.** Two commits with the same tree have the same files, including the
  calling workflow, its commands and its pin of this workflow.
- **The record is a step name.** The `Plan` job names one step `Tree <sha> <check>=<digest> ...`. The jobs
  API returns that name with the result of every job. The digest covers the settings that a tree cannot
  show, such as inputs from repository variables.
- **What is trusted:** a successful run of the same workflow file in the same repository, not from a fork,
  for the pushed commit or a merged head. The record must name the same tree and digest, and the job
  itself must have succeeded in that run. Every pull request run of the workflow for that head must have
  succeeded.
- **Everything else runs the check:** an unreadable answer, a longer job list than one page, two records,
  an unknown version of this workflow. Jobs also run when `Plan` itself fails, because a skipped job
  would count as passed.
- **Path lists apply to a push only when a trusted run tested its tree and the previous push passed.** A tree
  that nothing tested runs every check. Without the second condition, a push without UI changes would deploy
  the UI that failed E2E one push earlier.
- **The secret scan is never reused.** It covers the Git history, and two histories can end in one tree.
- `run-all` turns off both rules, for production.

## Alternatives

- **An artifact or a cache entry as the record.** A cache of a pull request is not visible to its base
  branch. An artifact uses storage and is written with a token that every job of a run has, so code under
  test could write one. A job cannot rename a step of another job.
- **A commit status or check run.** It needs a write permission.
- **Compare commits instead of trees.** The merge commit is new on every merge.
- **Skip the push run whenever the pull request passed.** It misses a base branch that moved.

## Consequences

- The caller grants `actions: read`.
- Pull request checks and the deploy must be in one workflow file to profit.
- Squash and rebase merges are never skipped, because the pushed commit does not name the tested head.
- **Remaining risk:** a record is only as honest as the workflow file of its run, and a person with write
  access controls that file. An edit in the merged head shows in its diff. An edit in another base branch
  does not: a pull request of the same head into that branch runs the edited file. GitHub does not say
  which base a run had, so a head counts only when every pull request run of this workflow for it
  succeeded; the honest run of a broken head fails. Someone who also keeps that run from existing can
  still forge a record. Required checks have the same limit, because they too belong to the head commit.
  A repository that must not accept this sets `run-all: true` on pushes.
- The job names in `checks.yml` and the format of the record are read by `action/plan-checks`; a test keeps
  them in step, and a change of the format changes the digest.
