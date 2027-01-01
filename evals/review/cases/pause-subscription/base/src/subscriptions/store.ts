import type { Subscription } from "./subscription";

export interface Subscriptions {
  get(id: string): Promise<Subscription>;
  renewingBefore(date: Date): Promise<Subscription[]>;
  save(subscription: Subscription): Promise<void>;
}
