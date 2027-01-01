import type { Coupon } from "./coupon";

export interface ImportedOrder {
  id: string;
  cents: number;
  couponCode?: string;
}

export interface Coupons {
  find(code: string): Promise<Coupon | undefined>;
  save(coupon: Coupon): Promise<void>;
}

export interface Orders {
  add(order: { id: string; cents: number }): Promise<void>;
}
