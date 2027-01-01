import type { Order } from "./order";
import type { Orders, Payments, Stock } from "./ports";

export class CannotCancel extends Error {}

interface Deps {
  orders: Orders;
  payments: Payments;
  stock: Stock;
}

function assertCancellable(order: Order): void {
  if (order.status === "shipped") {
    throw new CannotCancel("The order has shipped");
  }
}

async function refundIfPaid(order: Order, payments: Payments): Promise<void> {
  if (order.status === "paid" && order.paymentId !== null) {
    await payments.refund(order.paymentId, order.totalCents);
  }
}

export async function cancelOrder(id: string, deps: Deps): Promise<void> {
  const order = await deps.orders.get(id);
  if (order.status === "cancelled") {
    return;
  }

  assertCancellable(order);
  await refundIfPaid(order, deps.payments);
  await deps.stock.release(order.id);
  await deps.orders.save({ ...order, status: "cancelled" });
}
