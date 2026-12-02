'use client';

import { useEffect, useState } from 'react';
import { adminApi, type StockMovementRecord } from '../../lib/api';

const labels: Record<string, string> = {
  initial: 'Starting stock', reserved: 'Reserved for order', released: 'Returned to available stock',
  adjustment: 'Stock adjustment', stock_count: 'Stock count', admin_edit: 'Admin stock update',
  vendor_edit: 'Store stock update', identity_changed: 'Material details changed', returned: 'Received return added to stock', damage_recovered: 'Inspected return added to stock',
};

export function ProductStockHistory({ productId }: { productId: string }) {
  const [records, setRecords] = useState<StockMovementRecord[] | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setRecords(null);
    adminApi.getStockHistory(productId).then(result => { if (active) setRecords(result.records); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load stock history.'); });
    return () => { active = false; };
  }, [productId, attempt]);
  return <section className="grid w-full gap-3 rounded-2xl bg-white p-6 shadow-xs">
    <div><h3 className="text-base font-medium text-slate-900">Stock history</h3>
      <p className="text-xs leading-relaxed text-slate-600">The latest 100 recorded changes to available stock. Older changes made before tracking began are not included.</p></div>
    {error ? <div role="alert" className="text-sm text-rose-700">{error} <button type="button" className="underline" onClick={() => { setError(''); setAttempt(n => n + 1); }}>Retry</button></div> :
      records === null ? <p role="status" className="text-sm text-slate-500">Loading stock history…</p> :
      records.length === 0 ? <p className="text-sm text-slate-500">No recorded stock changes yet.</p> :
      <ul className="grid gap-2">{records.map(row => <li key={row.id} className="grid gap-1 rounded-xl bg-slate-50 px-4 py-3 text-sm sm:grid-cols-[1fr_auto]">
        <div className="min-w-0"><p className="font-medium text-slate-900">{labels[row.kind] || 'Stock update'}</p>
          <p className="text-xs text-slate-600">{new Date(row.createdAt).toLocaleString('en-IN')}{row.orderId ? ` · Order #${row.orderId.slice(-8).toUpperCase()}` : ''}</p>
          {row.merchantName && <p className="text-xs text-slate-600">Store: {row.merchantName}</p>}
          {row.reason && row.kind !== 'released' && <p className="break-words text-xs text-slate-600">{row.reason}</p>}
        </div>
        <div className="text-slate-700 sm:text-right">
          <p>{row.beforeQty === null ? 'Previously unrecorded' : row.beforeQty.toLocaleString('en-IN')} → {row.afterQty === null ? 'Unknown' : row.afterQty.toLocaleString('en-IN')} {row.unit}</p>
          {row.deltaQty !== null && <p className="text-xs text-slate-500">{row.deltaQty > 0 ? '+' : ''}{row.deltaQty.toLocaleString('en-IN')} {row.unit}</p>}
        </div>
      </li>)}</ul>}
  </section>;
}
