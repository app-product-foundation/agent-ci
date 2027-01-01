export type SubscriptionStatus = "active" | "cancelled";

export interface Subscription {
  id: string;
  customerId: string;
  status: SubscriptionStatus;
  priceCents: number;
  renewsAt: Date;
}
