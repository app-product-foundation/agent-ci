import type { Coupons, Orders } from "../domain/repositories";

export async function checkout(
  order: { id: string; cents: number; couponCode: string },
  deps: { coupons: Coupons; orders: Orders },
  now: Date,
): Promise<void> {
  const coupon = await deps.coupons.find(order.couponCode);
  if (!coupon) {
    throw new Error("unknown coupon");
  }
  coupon.redeem(now);
  await deps.coupons.save(coupon);
  await deps.orders.add({ id: order.id, cents: coupon.discounted(order.cents) });
}
