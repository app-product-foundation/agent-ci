import type { Orders, Payments, Stock } from "./ports";

export class CannotCancel extends Error {}

export async function cancelOrder(
  id: string,
  deps: { orders: Orders; payments: Payments; stock: Stock },
): Promise<void> {
  const order = await deps.orders.get(id);

  if (order.status === "cancelled") {
    return;
  }
  if (order.status === "shipped") {
    throw new CannotCancel("The order has shipped");
  }
  if (order.labelPrintedAt !== null) {
    throw new CannotCancel("The parcel is being handed to the carrier");
  }

  if (order.status === "paid" && order.paymentId !== null) {
    await deps.payments.refund(order.paymentId, order.totalCents);
  }
  await deps.stock.release(order.id);
  await deps.orders.save({ ...order, status: "cancelled" });
}
