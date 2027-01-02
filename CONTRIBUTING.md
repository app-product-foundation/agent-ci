# Contributing

agent-ci is the CI of its owner's products, published so that others can use and copy it.

## Who can contribute

The owner takes Issues and pull requests from collaborators only. A GitHub interaction limit usually enforces
this; when it has lapsed, others can open them, but should not expect an answer. You are free to fork the
repository under the [MIT License](LICENSE). Report a vulnerability as [SECURITY.md](SECURITY.md)
describes, never in public.

## Make a change

1. Start from an Issue. One Issue has one branch and one pull request into `main`.
2. Run the checks in README, "Development".
3. After a change to `action/` or `prompts/`, update the pins as README, "Versioning", describes.
4. After a change to `prompts/review/`, compare it with `main` on the [evaluation set](evals/review/README.md) and
   put the totals in the pull request. Keep a longer prompt only when the result is better.
5. Add an entry to [CHANGELOG.md](CHANGELOG.md) when callers can notice the change.

Pull requests are merged with a merge commit. The pins name a commit of the branch, so a squash or a rebase
would break them.

## Take in updates

**Dependabot** opens one grouped pull request a week. When it changes a file under `action/`, its
`Release ref` check fails, because the pins still name the old content. Read the release notes, then add the
pins to its branch:

```sh
gh pr checkout <number>
scripts/action-ref.sh pin vX.Y.Z   # the next release
git commit -am "Pin the actions to the X.Y.Z trees" && git push
```

The Claude review does not run on Dependabot's pull requests. For an update of `claude-code-action`, move the
commits to a branch and a pull request of your own, so that the new version reviews itself.

**Downloaded tools** (GitHub CLI, Bun, gitleaks, actionlint, shellcheck, zizmor, Chromium) are pinned by version
and SHA-256 in scripts, which Dependabot does not read. The workflow `Tool versions` fails when one is
behind; for Chromium it only warns, because a new version must first run on CodeBuild Lambda. Take the new
digest from the release page, and change both. Bun follows the version that the pinned `claude-code-action` uses.

**Review skills** (the viewpoints in `prompts/review/`) are reviewed once a month, as
[docs/review-skills.md](docs/review-skills.md) describes. The workflow `Review skills` fails when that is due.
