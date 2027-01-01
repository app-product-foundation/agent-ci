#!/usr/bin/env bash
# Runs in GitHub Actions, before release.sh. Exports SIGNING_KEY, a PEM private key.
set -euo pipefail

key="$(aws ssm get-parameter --name /app/release/signing-key --with-decryption \
  --query Parameter.Value --output text)"

echo "::add-mask::$key"

delimiter="key_$(openssl rand -hex 16)"
{
  echo "SIGNING_KEY<<$delimiter"
  echo "$key"
  echo "$delimiter"
} >> "$GITHUB_ENV"
