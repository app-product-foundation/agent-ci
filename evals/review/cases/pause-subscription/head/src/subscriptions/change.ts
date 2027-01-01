import type { Subscriptions } from "./store";

export class CannotChange extends Error {}

export async function cancel(id: string, subscriptions: Subscriptions): Promise<void> {
  const subscription = await subscriptions.get(id);
  await subscriptions.save({ ...subscription, status: "cancelled" });
}

export async function pause(id: string, subscriptions: Subscriptions): Promise<void> {
  const subscription = await subscriptions.get(id);
  if (subscription.status !== "active") {
    throw new CannotChange("Only an active subscription can be paused");
  }
  await subscriptions.save({ ...subscription, status: "paused" });
}

export async function resume(id: string, subscriptions: Subscriptions): Promise<void> {
  const subscription = await subscriptions.get(id);
  if (subscription.status !== "paused") {
    throw new CannotChange("The subscription is not paused");
  }
  await subscriptions.save({ ...subscription, status: "active" });
}
