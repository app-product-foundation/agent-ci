export type OrderStatus = "open" | "paid" | "shipped" | "cancelled";

export interface Order {
  id: string;
  customerId: string;
  status: OrderStatus;
  labelPrintedAt: Date | null;
  totalCents: number;
  paymentId: string | null;
}

export class CannotCancel extends Error {}

export function assertCancellable(order: Order): void {
  if (order.status === "shipped") {
    throw new CannotCancel("The order has shipped");
  }
  if (order.labelPrintedAt !== null) {
    throw new CannotCancel("The parcel is being handed to the carrier");
  }
}
