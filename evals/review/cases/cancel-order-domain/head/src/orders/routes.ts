import { cancelOrder } from "./cancel";
import { CannotCancel } from "./order";
import type { Orders, Payments, Stock } from "./ports";

export async function postCancel(
  id: string,
  deps: { orders: Orders; payments: Payments; stock: Stock },
): Promise<{ status: number; body?: string }> {
  try {
    await cancelOrder(id, deps);
    return { status: 204 };
  } catch (error) {
    if (error instanceof CannotCancel) {
      return { status: 409, body: error.message };
    }
    throw error;
  }
}
