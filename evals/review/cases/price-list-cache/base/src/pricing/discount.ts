import type { Customer } from "../customers/customer";

const TIERS = { standard: 0, partner: 15, wholesale: 30 } as const;

export const discountFor = (customer: Customer): number => TIERS[customer.tier];
