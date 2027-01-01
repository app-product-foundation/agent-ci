import { expect, test } from "vitest";
import { customersCsv } from "./export";
import { customerFromRow } from "./from-row";

test("exports a customer without a company", () => {
  const customer = customerFromRow({
    id: "1",
    name: "Ada",
    email: "ada@example.com",
    company_name: null,
    company_vat_id: null,
  });
  expect(customersCsv([customer])).toBe('name,email,company\n"Ada","ada@example.com",""');
});
