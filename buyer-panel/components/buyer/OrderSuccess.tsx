'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { buyerApi } from '../../lib/api';

interface OrderSummary {
  status: string;
  createdAt: string | null;
  grandTotal: number;
  deliveryAddress: string;
  paymentMode: string;
  paidAt: string | null;
  refundedAmount: number;
  pendingRefundAmount: number;
  cash?: { collectedPaise: number; duePaise: number } | null;
  store: { name: string | null };
}

export function OrderSuccess({ orderId }: { orderId: string }) {
  const [order, setOrder] = useState<OrderSummary | null>(null);
  const [error, setError] = useState('');
  const [downloadError, setDownloadError] = useState('');
  const [downloading, setDownloading] = useState(false);
  const [testSnapshotOrder, setTestSnapshotOrder] = useState<string | null>(null);

  useEffect(() => {
    if (process.env.NODE_ENV !== 'development') return;
    let active = true;
    buyerApi.getOrderTaxSnapshot(orderId).then(snapshot => {
      if (active) setTestSnapshotOrder(snapshot.kind === 'development_scenario_not_invoice' ? orderId : null);
    }).catch(() => { if (active) setTestSnapshotOrder(null); });
    return () => { active = false; };
  }, [orderId]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const summary = await buyerApi.getOrderTracking<OrderSummary>(orderId);
        if (active) {
          setOrder(summary);
          setError('');
        }
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load order.');
      }
    };
    void load();
    const refresh = window.setInterval(load, 10000);
    return () => {
      active = false;
      window.clearInterval(refresh);
    };
  }, [orderId]);

  async function downloadReceipt() {
    setDownloading(true);
    setDownloadError('');
    try {
      await buyerApi.downloadOrderReceipt(orderId);
    } catch (cause) {
      setDownloadError(cause instanceof Error ? cause.message : 'Unable to download receipt.');
    } finally {
      setDownloading(false);
    }
  }

  async function downloadTestPreview() {
    setDownloading(true);
    setDownloadError('');
    try { await buyerApi.downloadTestInvoicePreview(orderId); }
    catch (cause) { setDownloadError(cause instanceof Error ? cause.message : 'Unable to download the test preview.'); }
    finally { setDownloading(false); }
  }

  if (!order) return <p role={error ? 'alert' : 'status'} className="mx-auto p-8">{error || 'Loading order…'}</p>;
  const closed = order.status === 'cancelled' || order.status === 'refunded';
  const receiptAvailable = !closed && order.status !== 'pending';
  const formatAmount = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
  const paymentStatus = order.status === 'refunded' ? 'Refunded'
    : order.paidAt ? 'Captured' : order.status === 'cancelled' ? 'Cancelled'
      : order.cash?.collectedPaise ? `Cash received ${formatAmount.format(order.cash.collectedPaise / 100)}` : 'Awaiting payment';

  return (
    <section className="mx-auto my-6 w-full max-w-3xl rounded-3xl border border-slate-200 bg-white p-5 shadow-sm sm:p-8">
      <h1 className="text-2xl font-semibold text-slate-900">Order summary</h1>
      <p className="mt-2 break-all font-mono text-sm text-slate-600">{orderId}</p>
      <dl className="mt-6 grid gap-4 sm:grid-cols-2">
        <div><dt className="text-sm text-slate-500">Order status</dt><dd className="capitalize">{order.status.replaceAll('_', ' ')}</dd></div>
        <div><dt className="text-sm text-slate-500">Payment</dt><dd>{paymentStatus} · {order.paymentMode}</dd></div>
        <div><dt className="text-sm text-slate-500">Supplier</dt><dd>{order.store.name || 'Unavailable'}</dd></div>
        <div><dt className="text-sm text-slate-500">Delivery site</dt><dd>{order.deliveryAddress}</dd></div>
        <div><dt className="text-sm text-slate-500">Total</dt><dd>{formatAmount.format(order.grandTotal)}</dd></div>
        {order.refundedAmount > 0 && <div><dt className="text-sm text-slate-500">Refunded</dt><dd>{formatAmount.format(order.refundedAmount)}</dd></div>}
        {order.pendingRefundAmount > 0 && <div><dt className="text-sm text-slate-500">Refund pending</dt><dd>{formatAmount.format(order.pendingRefundAmount)}</dd></div>}
        {order.createdAt && <div><dt className="text-sm text-slate-500">Placed</dt><dd>{new Date(order.createdAt).toLocaleString('en-IN')}</dd></div>}
      </dl>
      <div className="mt-6 flex flex-wrap gap-4">
        <Link className="rounded-xl bg-[#ff6500] px-4 py-2 text-white" href={`/tracking?orderId=${encodeURIComponent(orderId)}`}>Track order</Link>
        {receiptAvailable && <button type="button" className="rounded-xl border border-slate-300 px-4 py-2 disabled:opacity-50"
          disabled={downloading} onClick={downloadReceipt}>{downloading ? 'Downloading…' : 'Download order receipt'}</button>}
        {process.env.NODE_ENV === 'development' && testSnapshotOrder === orderId && <button type="button" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-2 text-amber-950 disabled:opacity-50"
          disabled={downloading} onClick={downloadTestPreview}>Download test invoice layout</button>}
        <Link className="px-2 py-2 underline" href="/profile">Order history</Link>
      </div>
      {(error || downloadError) && <p className="mt-4 text-red-700" role="alert">{downloadError || error}</p>}
    </section>
  );
}
