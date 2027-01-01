import type { SubscriptionStatus } from "../subscriptions/subscription";

const LABELS: Record<SubscriptionStatus, string> = {
  active: "Active",
  cancelled: "Cancelled",
};

export const statusLabel = (status: SubscriptionStatus): string => LABELS[status];
