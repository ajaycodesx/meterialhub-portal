'use client';

import { Suspense } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useAppContext } from '../../context/AppContext';
import { LiveTrackingPage } from '../../components/buyer/LiveTrackingPage';
import { RequireBuyer } from '../../components/buyer/RequireBuyer';

function TrackingContent() {
  const router = useRouter();
  const params = useSearchParams();
  const { placedOrderId } = useAppContext();
  const orderId = params.get('orderId') || placedOrderId;
  if (!orderId) return <div className="mx-auto p-8">Choose an order from <Link className="underline" href="/profile">your order history</Link>.</div>;

  return <LiveTrackingPage
    key={orderId}
    orderId={orderId}
    onBackToSuccess={() => router.push(`/order-success?orderId=${encodeURIComponent(orderId)}`)}
    onReturnHome={() => router.push('/profile')}
  />;
}

export default function TrackingPage() {
  return <RequireBuyer><Suspense fallback={<p className="p-8">Loading order tracking…</p>}><TrackingContent /></Suspense></RequireBuyer>;
}
