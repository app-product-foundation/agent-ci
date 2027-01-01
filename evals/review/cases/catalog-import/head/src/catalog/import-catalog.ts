import { readCsv } from "../csv";
import type { Db } from "../db";
import { rowsDone, saveRowsDone } from "./checkpoints";
import { deactivateMissing, upsertProducts } from "./products";
import { parseRow, type Product } from "./row";

const BATCH_SIZE = 500;
const MAX_PROBLEMS = 100;

export interface CatalogFile {
  id: string;
  supplierId: string;
  open(): NodeJS.ReadableStream;
}

export interface ImportReport {
  rows: number;
  failed: number;
  deactivated: number;
  problems: string[];
}

export async function importCatalog(db: Db, file: CatalogFile): Promise<ImportReport> {
  const done = await rowsDone(db, file.id);
  const seen = new Set<string>();
  const problems: string[] = [];
  let batch: Product[] = [];
  let line = 0;

  const flush = async () => {
    await saveRowsDone(db, file.id, line);
    await upsertProducts(db, file.supplierId, batch);
    batch = [];
  };

  for await (const row of readCsv(file.open())) {
    line += 1;
    if (line <= done) {
      continue;
    }
    const result = parseRow(row);
    if (result.ok) {
      seen.add(result.product.sku);
      batch.push(result.product);
    } else if (problems.length < MAX_PROBLEMS) {
      problems.push(`row ${line}: ${result.problem}`);
    }
    if (batch.length >= BATCH_SIZE) {
      await flush();
    }
  }
  await flush();

  const deactivated = await deactivateMissing(db, file.supplierId, [...seen]);
  return { rows: line, failed: problems.length, deactivated, problems };
}
