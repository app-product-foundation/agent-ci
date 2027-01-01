const RATES: Record<string, number> = { DE: 19, FR: 20, JP: 10 };

export function taxRate(country: string): number {
  const rate = RATES[country];
  if (rate === undefined) {
    throw new Error(`No tax rate for ${country}`);
  }
  return rate;
}
