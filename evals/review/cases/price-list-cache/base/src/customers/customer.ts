export interface Customer {
  id: string;
  country: string;
  tier: "standard" | "partner" | "wholesale";
}
