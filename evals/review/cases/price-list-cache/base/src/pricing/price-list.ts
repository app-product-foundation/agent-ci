import type { Customer } from "../customers/customer";
import type { Products } from "../products/products";
import { discountFor } from "./discount";
import { taxRate } from "./tax";

export interface Price {
  sku: string;
  cents: number;
}

export async function priceList(customer: Customer, products: Products): Promise<Price[]> {
  const factor = (1 - discountFor(customer) / 100) * (1 + taxRate(customer.country) / 100);
  const all = await products.all();
  return all.map(({ sku, netCents }) => ({ sku, cents: Math.round(netCents * factor) }));
}
