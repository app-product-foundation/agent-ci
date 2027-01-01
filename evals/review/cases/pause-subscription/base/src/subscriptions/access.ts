import type { Subscription } from "./subscription";

export const hasAccess = (subscription: Subscription): boolean => subscription.status === "active";
