'use client';

import { useEffect, useState } from 'react';
import { vendorApi } from '../../lib/api';

type Row = { price: string; observation: string; observedAt: string };
export function ProductPriceHistory({ productId }: { productId: string }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    vendorApi.getPriceHistory(productId).then(result => { if (active) setRows(result.records); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Unable to load price history.'); });
    return () => { active = false; };
  }, [productId, attempt]);
  return <section className="grid w-full gap-3 rounded-2xl bg-white p-6 shadow-xs">
    <div><h3 className="text-base font-medium text-slate-900">Base price history</h3>
      <p className="text-xs leading-relaxed text-slate-600">Most recent 100 recorded base prices. Promotional prices and unrecorded older prices are not included.</p></div>
    {error ? <div role="alert" className="text-sm text-rose-700">{error} <button type="button" className="underline" onClick={() => { setError(''); setAttempt(n => n + 1); }}>Retry</button></div> : rows === null ? <p role="status" className="text-sm text-slate-500">Loading history…</p> : rows.length === 0 ?
      <p className="text-sm text-slate-500">No base price history recorded for this material yet.</p> :
      <ul className="grid gap-2">{rows.map((row, index) => <li key={`${row.observedAt}-${index}`} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 px-4 py-3 text-sm">
        <span className="font-medium text-slate-900">₹{row.price}</span><span className="text-slate-600">{row.observation === 'initial' ? 'Initial price' : row.observation === 'observed' ? 'Price observed before change' : 'Price changed'} · {new Date(row.observedAt).toLocaleString('en-IN')}</span>
      </li>)}</ul>}
  </section>;
}
