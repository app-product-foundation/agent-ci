export class CouponRejected extends Error {}

export class Coupon {
  constructor(
    readonly code: string,
    readonly percent: number,
    readonly expiresAt: Date,
    readonly maxUses: number,
    public uses: number,
  ) {}

  redeem(now: Date): void {
    if (now >= this.expiresAt) {
      throw new CouponRejected("expired");
    }
    if (this.uses >= this.maxUses) {
      throw new CouponRejected("used up");
    }
    this.uses += 1;
  }

  discounted(cents: number): number {
    return Math.round((cents * (100 - this.percent)) / 100);
  }
}
