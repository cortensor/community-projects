export interface CartItem {
  sku: string;
  unitPriceCents: number;
  quantity: number;
}

export interface Coupon {
  code: string;
  percentOff: number;
}

export function applyCoupons(subtotalCents: number, coupons: Coupon[]): number {
  // Bug: sums percentage discounts without clamping to 100%, allowing negative totals
  const totalPercent = coupons.reduce((sum, coupon) => sum + coupon.percentOff, 0);
  const discount = Math.round((subtotalCents * totalPercent) / 100);
  return subtotalCents - discount;
}

export function calculateCartTotal(items: CartItem[], coupons: Coupon[] = []): number {
  // Bug: does not reject negative item quantities
  const subtotal = items.reduce(
    (sum, item) => sum + item.unitPriceCents * item.quantity,
    0,
  );
  return applyCoupons(subtotal, coupons);
}
