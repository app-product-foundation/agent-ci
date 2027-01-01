import { assertCancellable } from "./order";
import type { Orders, Payments, Stock } from "./ports";

export async function cancelOrder(
  id: string,
  deps: { orders: Orders; payments: Payments; stock: Stock },
): Promise<void> {
  const order = await deps.orders.get(id);

  if (order.status === "cancelled") {
    return;
  }
  assertCancellable(order);

  if (order.status === "paid" && order.paymentId !== null) {
    await deps.payments.refund(order.paymentId, order.totalCents);
  }
  await deps.stock.release(order.id);
  await deps.orders.save({ ...order, status: "cancelled" });
}
