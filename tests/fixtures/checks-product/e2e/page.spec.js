import { expect, test } from "@playwright/test";
import { page as html } from "../src/page.js";

test("a browser shows the page", async ({ page }) => {
  await page.setContent(html("Checks"));
  await expect(page.getByRole("heading")).toHaveText("Checks");
});
