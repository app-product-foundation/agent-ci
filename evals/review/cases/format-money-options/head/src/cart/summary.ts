import { formatMoney } from "../money";

export function cartSummary(cart: { count: number; cents: number }, user: { locale: string }): string {
  return `${cart.count} x, ${formatMoney(cart.cents, { currency: "EUR", locale: user.locale })}`;
}
