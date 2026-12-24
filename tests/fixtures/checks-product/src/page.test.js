import assert from "node:assert/strict";
import test from "node:test";
import { page } from "./page.js";

test("the page shows its title", () => {
  assert.match(page("Checks"), /<h1>Checks<\/h1>/);
});
