export interface Products {
  all(): Promise<{ sku: string; netCents: number }[]>;
}
