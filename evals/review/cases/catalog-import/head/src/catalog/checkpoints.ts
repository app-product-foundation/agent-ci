import type { Db } from "../db";

/** How many data rows of a file are done. */
export async function rowsDone(db: Db, fileId: string): Promise<number> {
  const { rows } = await db.query("select rows_done from import_checkpoints where file_id = $1", [fileId]);
  return rows[0]?.rows_done ?? 0;
}

export async function saveRowsDone(db: Db, fileId: string, count: number): Promise<void> {
  await db.query(
    `insert into import_checkpoints (file_id, rows_done) values ($1, $2)
     on conflict (file_id) do update set rows_done = excluded.rows_done`,
    [fileId, count],
  );
}
