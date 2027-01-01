export interface Item {
  id: string;
  orgId: string;
  name: string;
  /** Set while the period is closed. A locked item must not change. */
  lockedAt: Date | null;
}

export interface Store {
  get(id: string): Promise<Item | undefined>;
  update(id: string, values: { name: string }): Promise<void>;
}

function store(): Store {
  const items = new Map<string, Item>();
  return {
    get: async (id) => items.get(id),
    update: async (id, values) => {
      const item = items.get(id);
      if (item) {
        items.set(id, { ...item, ...values });
      }
    },
  };
}

export const invoices = store();
export const contracts = store();
export const tickets = store();
export const assets = store();
export const vendors = store();
export const budgets = store();
export const projects = store();
export const tasks = store();
export const notes = store();
export const tags = store();
export const webhooks = store();
export const devices = store();
export const shifts = store();
export const rooms = store();
export const bookings = store();
export const badges = store();
export const policys = store();
export const surveys = store();
export const goals = store();
export const templates = store();
