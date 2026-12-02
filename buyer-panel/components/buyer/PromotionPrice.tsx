import type { Product } from '../../types/buyer';
import { availablePromotions } from '../../lib/pricing';

export function PromotionPrice({ product }: { product: Product }) {
  const best = availablePromotions(product)[0];
  if (!best) return null;
  return (
    <p className="text-xs font-medium text-emerald-700">
      ₹{best.dealRate.toLocaleString('en-IN')} / {product.unit} for {best.minQuantity}+ units
    </p>
  );
}
