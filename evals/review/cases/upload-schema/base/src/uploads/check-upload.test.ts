import { expect, test } from "vitest";
import { checkUpload } from "./check-upload";

const upload = { name: "a.png", type: "image/png", bytes: 10 };

test("accepts a small image", () => {
  expect(checkUpload(upload)).toEqual([]);
});

test("rejects an unknown type", () => {
  expect(checkUpload({ ...upload, type: "text/html" })).toEqual(["type"]);
});

test("rejects a file over 20 MB", () => {
  expect(checkUpload({ ...upload, bytes: 20 * 1024 * 1024 + 1 })).toEqual(["bytes"]);
});
