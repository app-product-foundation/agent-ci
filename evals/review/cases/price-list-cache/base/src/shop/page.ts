import type { Customer } from "../customers/customer";
import { priceList } from "../pricing/price-list";
import type { Products } from "../products/products";

export async function shopPage(customer: Customer, products: Products) {
  return { country: customer.country, prices: await priceList(customer, products) };
}
