'use client';

import React, { useEffect, useState } from 'react';
import { adminApi, type TestCreditEligibility } from '../../lib/api';
import { Input } from '../ui/Input';
import { Button } from '../ui/Button';

function rupees(value: number): string {
  return `₹${(value / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function toPaise(value: string): number | null {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
  const [whole, fraction = ''] = value.split('.');
  const amount = Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
  return Number.isSafeInteger(amount) ? amount : null;
}

export function TestCreditAllocation({ refundId }: { refundId: string }) {
  const [data, setData] = useState<TestCreditEligibility | null>(null);
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [freight, setFreight] = useState('0');
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  useEffect(() => {
    let active = true;
    adminApi.getTestCredit(refundId).then(result => { if (active) setData(result); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Unable to load test allocation.'); });
    return () => { active = false; };
  }, [refundId, attempt]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!data || busy || data.existing) return;
    setError(''); setMessage('');
    const freightPaise = toPaise(freight);
    if (freightPaise === null || freightPaise > data.freightTaxableAvailablePaise) {
      setError('Enter a valid freight amount within the available value.'); return;
    }
    const items: { productId: string; quantity: number }[] = [];
    for (const line of data.items) {
      const value = quantities[line.productId] || '0';
      if (!/^\d{1,5}$/.test(value) || Number(value) > line.availableQuantity) {
        setError(`Enter a valid available quantity for ${line.title}.`); return;
      }
      if (Number(value) > 0) items.push({ productId: line.productId, quantity: Number(value) });
    }
    if (!items.length && !freightPaise) { setError('Choose a material quantity or freight value.'); return; }
    setBusy(true);
    try {
      const result = await adminApi.saveTestCredit({ refundId, items, freightTaxablePaise: freightPaise });
      setData(previous => previous ? { ...previous, existing: result } : previous);
      setMessage('Test allocation recorded. No credit note was issued.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to save the test allocation.'); }
    finally { setBusy(false); }
  }

  async function download() {
    if (busy) return;
    setBusy(true); setError('');
    try { await adminApi.downloadTestCredit(refundId); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to download the test preview.'); }
    finally { setBusy(false); }
  }

  return <section className="grid w-full gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4">
    <div><h3 className="text-sm font-medium text-amber-950">Development refund allocation</h3>
      <p className="text-xs leading-relaxed text-amber-900">Test only. Allocate a processed refund against the original test order. This does not issue a credit note or change the refund.</p></div>
    {error && <div role="alert" className="text-xs text-rose-700">{error} {!data && <button type="button" className="underline" onClick={() => { setError(''); setAttempt(value => value + 1); }}>Retry</button>}</div>}
    {message && <p role="status" className="text-xs text-emerald-700">{message}</p>}
    {!data && !error && <p role="status" className="text-xs text-slate-600">Loading test refund…</p>}
    {data && <><p className="text-xs text-slate-700">Processed refund: <strong>{rupees(data.refundPaise)}</strong>. Allocated value including test tax must match this amount.</p>
      {data.existing ? <div className="grid gap-2"><p className="text-xs font-medium text-emerald-700">Test allocation recorded: {rupees(data.existing.totals.totalPaise)}. No credit note issued.</p>
        <Button type="button" variant="secondary" isLoading={busy} onClick={download} className="w-full sm:w-auto sm:justify-self-start">Download test allocation layout</Button></div> :
        <form onSubmit={save} className="grid w-full gap-3">
          {data.items.map((line, index) => <div key={line.productId} className="grid w-full grid-cols-1 items-end gap-2 sm:grid-cols-[minmax(0,1fr)_8rem]">
            <p className="break-words text-xs text-slate-700">{line.title} · {line.availableQuantity} of {line.orderedQuantity} units available</p>
            <Input aria-label={`Quantity for ${line.title}`} label={index === 0 ? 'Quantity' : undefined} inputMode="numeric" value={quantities[line.productId] || '0'} disabled={busy}
              onChange={event => setQuantities(previous => ({ ...previous, [line.productId]: event.target.value }))} />
          </div>)}
          <Input label={`Freight taxable amount (available ${rupees(data.freightTaxableAvailablePaise)})`} inputMode="decimal" value={freight} disabled={busy} onChange={event => setFreight(event.target.value)} />
          <Button type="submit" variant="secondary" isLoading={busy} className="w-full sm:w-auto sm:justify-self-start">Record test allocation</Button>
        </form>}
    </>}
  </section>;
}
