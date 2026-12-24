# Security policy

## Report a vulnerability

Do not open a public Issue. Use
[private vulnerability reporting](https://github.com/app-product-foundation/agent-ci/security/advisories/new)
and describe the version, the caller's setup and how the problem can be used.

## Supported versions

Only the latest release gets fixes. A release that fixes a vulnerability says so at the top of its entry in
[CHANGELOG.md](CHANGELOG.md).

## What callers must do

- Pin the full commit SHA of a release, and let Dependabot propose the next one.
- Call the Claude review from `pull_request`. Never call any workflow of this repository from
  `pull_request_target`.
- In a public repository, do not run pull requests from forks on a CodeBuild or other self-hosted runner. See
  "On CodeBuild Lambda" in the [README](README.md).
- Pass only `CLAUDE_CODE_OAUTH_TOKEN`, and grant only the permissions shown in the [README](README.md).
- Keep `rules-ref: base`, so that a pull request cannot change the rules it is reviewed against.

## What the review does not guarantee

The Claude review reads text that others may have written, and such text can mislead it. The action limits
what Claude can reach, not what it concludes. Do not let its verdict be the only condition for a merge.
