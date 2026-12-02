'use client';

import { Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useAppContext } from '../../context/AppContext';
import { OrderSuccess } from '../../components/buyer/OrderSuccess';
import { RequireBuyer } from '../../components/buyer/RequireBuyer';

function OrderSummary() {
  const params = useSearchParams();
  const { placedOrderId } = useAppContext();
  const orderId = params.get('orderId') || placedOrderId;
  if (!orderId) return <div className="mx-auto p-8">Choose an order from <Link className="underline" href="/profile">your order history</Link>.</div>;
  return <OrderSuccess key={orderId} orderId={orderId} />;
}

export default function OrderSuccessPage() {
  return <RequireBuyer><Suspense fallback={<p className="p-8">Loading order…</p>}><OrderSummary /></Suspense></RequireBuyer>;
}
