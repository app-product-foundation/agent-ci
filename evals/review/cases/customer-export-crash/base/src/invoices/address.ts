import type { Customer } from "../customers/customer";

export function invoiceAddress(customer: Customer): string[] {
  return [customer.company.name, customer.name, `VAT ${customer.company.vatId}`];
}
