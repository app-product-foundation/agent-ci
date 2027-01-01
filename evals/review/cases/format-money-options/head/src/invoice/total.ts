import { formatMoney } from "../money";

export function invoiceTotal(lines: { cents: number }[], currency: string, locale: string): string {
  const cents = lines.reduce((sum, line) => sum + line.cents, 0);
  return formatMoney(cents, { currency, locale });
}
