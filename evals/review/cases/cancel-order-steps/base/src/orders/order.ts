export type OrderStatus = "open" | "paid" | "shipped" | "cancelled";

export interface Order {
  id: string;
  customerId: string;
  status: OrderStatus;
  labelPrintedAt: Date | null;
  totalCents: number;
  paymentId: string | null;
}
