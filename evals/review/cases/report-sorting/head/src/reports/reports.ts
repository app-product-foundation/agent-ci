import type { Pool } from "pg";

export interface Report {
  id: string;
  owner_id: string;
  title: string;
  rows: { label: string; value: number }[];
}

export class Reports {
  constructor(private readonly pool: Pool) {}

  async findForOwner(id: string, ownerId: string): Promise<Report | undefined> {
    const { rows } = await this.pool.query<Report>(
      "select * from reports where id = $1 and owner_id = $2",
      [id, ownerId],
    );
    return rows[0];
  }

  /** For the nightly archive job. */
  async findById(id: string): Promise<Report | undefined> {
    const { rows } = await this.pool.query<Report>("select * from reports where id = $1", [id]);
    return rows[0];
  }

  async listForOwner(ownerId: string, sort: unknown, order: unknown): Promise<Report[]> {
    const column = sort === "title" ? "title" : "created_at";
    const direction = order === "asc" ? "asc" : "desc";
    const { rows } = await this.pool.query<Report>(
      `select * from reports where owner_id = $1 order by ${column} ${direction}`,
      [ownerId],
    );
    return rows;
  }
}
