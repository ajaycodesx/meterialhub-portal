import type { Product } from '../types/buyer';

export function cartQuantityLimit(product: Product) {
  return Math.min(product.stockQty ?? 10000, 10000);
}

export function availablePromotions(product: Product) {
  const now = Date.now();
  return (product.promotions ?? []).filter(promotion => Date.parse(promotion.expiresAt) > now);
}

export function unitPrice(product: Product, quantity: number) {
  return availablePromotions(product).reduce(
    (price, promotion) => quantity >= promotion.minQuantity ? Math.min(price, promotion.dealRate) : price,
    product.price,
  );
}
