export interface Product {
  sku: string;
  name: string;
  priceCents: number;
  stock: number;
}

export type RowResult = { ok: true; product: Product } | { ok: false; problem: string };

const MAX_NAME = 200;

export function parseRow(row: Record<string, string>): RowResult {
  const sku = (row.sku ?? "").trim();
  if (sku === "") {
    return { ok: false, problem: "the SKU is empty" };
  }
  const name = (row.name ?? "").trim();
  if (name === "" || name.length > MAX_NAME) {
    return { ok: false, problem: `${sku}: the name is empty or too long` };
  }
  const price = Number.parseFloat(row.price ?? "");
  if (!Number.isFinite(price) || price < 0) {
    return { ok: false, problem: `${sku}: the price is not valid` };
  }
  const stock = Number(row.stock);
  if (!row.stock || !Number.isInteger(stock) || stock < 0) {
    return { ok: false, problem: `${sku}: the stock is not valid` };
  }
  return { ok: true, product: { sku, name, priceCents: Math.round(price * 100), stock } };
}
