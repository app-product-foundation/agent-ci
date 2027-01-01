import type { Coupons, ImportedOrder, Orders } from "../domain/repositories";

export async function importOrders(
  orders: ImportedOrder[],
  deps: { coupons: Coupons; orders: Orders },
  now: Date,
): Promise<void> {
  for (const order of orders) {
    let cents = order.cents;
    const coupon = order.couponCode ? await deps.coupons.find(order.couponCode) : undefined;
    if (coupon && now < coupon.expiresAt && coupon.uses < coupon.maxUses) {
      coupon.uses += 1;
      await deps.coupons.save(coupon);
      cents = coupon.discounted(cents);
    }
    await deps.orders.add({ id: order.id, cents });
  }
}
