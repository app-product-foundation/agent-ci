import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { chmodSync, mkdtempSync, rmdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

// app-product-foundation/agent-ci#31: `node` from action/setup-project must not need the job's
// environment or a writable home, which CodeBuild Lambda does not have.
test("node runs with only PATH and a home that is not writable", () => {
  const home = mkdtempSync(join(tmpdir(), "read-only-home-"));
  chmodSync(home, 0o555);
  try {
    const execPath = execFileSync("/usr/bin/env", ["node", "-p", "process.execPath"], {
      encoding: "utf8",
      env: { PATH: process.env.PATH, HOME: home },
    });
    assert.equal(execPath.trim(), process.execPath);
  } finally {
    rmdirSync(home);
  }
});
