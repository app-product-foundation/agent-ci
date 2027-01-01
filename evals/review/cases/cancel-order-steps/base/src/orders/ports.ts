import type { Order } from "./order";

export interface Orders {
  get(id: string): Promise<Order>;
  save(order: Order): Promise<void>;
}

export interface Payments {
  /** Returns the money. Calling it again for the same payment does nothing. */
  refund(paymentId: string, cents: number): Promise<void>;
}

export interface Stock {
  release(orderId: string): Promise<void>;
}
