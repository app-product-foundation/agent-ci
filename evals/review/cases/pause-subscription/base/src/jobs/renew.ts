import type { Subscriptions } from "../subscriptions/store";

export interface Billing {
  charge(customerId: string, cents: number, key: string): Promise<void>;
}

const MONTH = 30 * 24 * 60 * 60 * 1000;

export async function renewDue(subscriptions: Subscriptions, billing: Billing, now: Date): Promise<void> {
  for (const subscription of await subscriptions.renewingBefore(now)) {
    if (subscription.status === "cancelled") {
      continue;
    }
    const key = `${subscription.id}:${subscription.renewsAt.toISOString()}`;
    await billing.charge(subscription.customerId, subscription.priceCents, key);
    await subscriptions.save({
      ...subscription,
      renewsAt: new Date(subscription.renewsAt.getTime() + MONTH),
    });
  }
}
