'use client';

import { useEffect, useState } from 'react';
import { vendorApi, type PromotionHistoryRecord } from '../../lib/api';

export function PromotionHistory({ productId }: { productId: string }) {
  const [rows, setRows] = useState<PromotionHistoryRecord[] | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    vendorApi.getPromotionHistory(productId).then(result => { if (active) setRows(result.records); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Unable to load promotion history.'); });
    return () => { active = false; };
  }, [productId, attempt]);
  return <section className="grid w-full gap-3 rounded-2xl bg-white p-6 shadow-xs">
    <div><h3 className="text-base font-medium text-slate-900">Promotion changes</h3>
      <p className="text-xs leading-relaxed text-slate-600">Latest 100 observed changes. Availability and older unrecorded offers are not included; this is not a 30-day prior-price certification.</p></div>
    {error ? <div role="alert" className="text-sm text-rose-700">{error} <button type="button" className="underline" onClick={() => { setError(''); setAttempt(value => value + 1); }}>Retry</button></div> :
      rows === null ? <p role="status" className="text-sm text-slate-500">Loading promotion history…</p> : rows.length === 0 ?
        <p className="text-sm text-slate-500">No promotion changes recorded for this material yet.</p> :
        <ul className="grid gap-2">{rows.map((row, index) => <li key={`${row.dealId}-${row.observedAt}-${index}`} className="grid gap-1 rounded-xl bg-slate-50 px-4 py-3 text-xs text-slate-600 sm:grid-cols-2">
          <span className="font-medium text-slate-900">₹{row.dealRate} · {row.minQuantity}+ units · {row.status}</span>
          <span className="break-words sm:text-right">{row.observation.replaceAll('_', ' ')} · {new Date(row.observedAt).toLocaleString('en-IN')}</span>
          {row.expiresAt && <span className="sm:col-span-2">Expiry recorded: {new Date(row.expiresAt).toLocaleString('en-IN')}</span>}
        </li>)}</ul>}
  </section>;
}
