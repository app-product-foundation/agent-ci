import type { Subscriptions } from "./store";

export async function cancel(id: string, subscriptions: Subscriptions): Promise<void> {
  const subscription = await subscriptions.get(id);
  await subscriptions.save({ ...subscription, status: "cancelled" });
}
