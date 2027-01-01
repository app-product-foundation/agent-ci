export function formatMoney(cents: number, options: { currency: string; locale: string }): string {
  const { currency, locale } = options;
  return new Intl.NumberFormat(locale, { style: "currency", currency }).format(cents / 100);
}
