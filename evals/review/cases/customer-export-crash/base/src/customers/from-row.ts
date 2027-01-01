import type { Company, Customer, CustomerRow } from "./customer";

export function customerFromRow(row: CustomerRow): Customer {
  const company = row.company_name
    ? { name: row.company_name, vatId: row.company_vat_id ?? "" }
    : undefined;
  return { id: row.id, name: row.name, email: row.email, company: company as Company };
}
