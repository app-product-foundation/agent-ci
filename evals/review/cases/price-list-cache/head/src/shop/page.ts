import type { Customer } from "../customers/customer";
import type { CachedPrices } from "./cached-prices";

export async function shopPage(customer: Customer, prices: CachedPrices) {
  return { country: customer.country, prices: await prices.forCustomer(customer) };
}
