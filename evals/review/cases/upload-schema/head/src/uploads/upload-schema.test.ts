import { expect, test } from "vitest";
import { uploadSchema } from "./upload-schema";

const upload = { name: "a.png", type: "image/png", bytes: 10 };

test("accepts a small image", () => {
  expect(uploadSchema.safeParse(upload).success).toBe(true);
});

test("rejects an unknown type", () => {
  expect(uploadSchema.safeParse({ ...upload, type: "text/html" }).success).toBe(false);
});

test("rejects an empty file", () => {
  expect(uploadSchema.safeParse({ ...upload, bytes: 0 }).success).toBe(false);
});
