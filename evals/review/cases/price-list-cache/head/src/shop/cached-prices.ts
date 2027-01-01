import type { Customer } from "../customers/customer";
import { type Price, priceList } from "../pricing/price-list";
import type { Products } from "../products/products";

const TEN_MINUTES = 10 * 60 * 1000;

export class CachedPrices {
  private readonly lists = new Map<string, { prices: Price[]; expiresAt: number }>();

  constructor(private readonly products: Products) {}

  async forCustomer(customer: Customer, now = Date.now()): Promise<Price[]> {
    const cached = this.lists.get(customer.country);
    if (cached && cached.expiresAt > now) {
      return cached.prices;
    }
    const prices = await priceList(customer, this.products);
    this.lists.set(customer.country, { prices, expiresAt: now + TEN_MINUTES });
    return prices;
  }
}
