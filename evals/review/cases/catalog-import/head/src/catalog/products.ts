import type { Db } from "../db";
import type { Product } from "./row";

export async function upsertProducts(db: Db, supplierId: string, products: Product[]): Promise<void> {
  if (products.length === 0) {
    return;
  }
  await db.query(
    `insert into products (supplier_id, sku, name, price_cents, stock, active)
     select $1, t.sku, t.name, t.price_cents, t.stock, true
     from unnest($2::text[], $3::text[], $4::int[], $5::int[]) as t (sku, name, price_cents, stock)
     on conflict (supplier_id, sku) do update
     set name = excluded.name, price_cents = excluded.price_cents, stock = excluded.stock, active = true`,
    [
      supplierId,
      products.map((product) => product.sku),
      products.map((product) => product.name),
      products.map((product) => product.priceCents),
      products.map((product) => product.stock),
    ],
  );
}

export async function deactivateMissing(db: Db, supplierId: string, skus: string[]): Promise<number> {
  const { rowCount } = await db.query(
    `update products set active = false
     where supplier_id = $1 and active and sku <> all ($2::text[])`,
    [supplierId, skus],
  );
  return rowCount ?? 0;
}
