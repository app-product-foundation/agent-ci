import type { ImportedOrder, Orders } from "../domain/repositories";

export async function importOrders(orders: ImportedOrder[], deps: { orders: Orders }): Promise<void> {
  for (const order of orders) {
    await deps.orders.add({ id: order.id, cents: order.cents });
  }
}
