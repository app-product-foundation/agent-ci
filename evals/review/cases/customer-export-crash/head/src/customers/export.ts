import type { Customer } from "./customer";

const cell = (value: string) => `"${value.replaceAll('"', '""')}"`;

export function customersCsv(customers: Customer[]): string {
  const rows = customers.map((c) => [c.name, c.email, c.company?.name ?? ""].map(cell).join(","));
  return ["name,email,company", ...rows].join("\n");
}
