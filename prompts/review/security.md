## Focus: security

Report only high-confidence, exploitable vulnerabilities that this pull request introduces or
makes reachable:

- Authentication and session handling
- Authorization and IDOR: reads or writes that are not scoped to the caller
- Injection (SQL, NoSQL, command, template, header, path traversal)
- SSRF and open redirects
- Secrets in code, configuration or logs, and personal data written to logs
- Unmasked run-time secrets in CI: a workflow or action step that reads a secret while it runs
  (parameter store, secrets manager and similar) and prints it, or writes it to `$GITHUB_ENV` or
  `$GITHUB_OUTPUT`, without `::add-mask::` first. GitHub masks only stored secrets, so anyone who
  can read the job log can read the value. The mask must come before the write, and a multi-line
  value needs every line masked: a plain `echo "::add-mask::$VALUE"` masks its first line and
  prints the rest
- IAM, infrastructure and CI exposure: over-broad roles or policies, public resources, and
  workflow changes that hand secrets or write tokens to untrusted code

For each finding, describe how an attacker reaches it and what they gain. Skip style, theoretical
issues without a reachable path, missing hardening that is not exploitable, and denial of service.
