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
}
