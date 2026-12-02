'use client';

import React, { useEffect, useState } from 'react';
import { adminApi, type TaxPreview as TaxPreviewResult } from '../../lib/api';
import { Input } from '../ui/Input';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';

type Sku = { id: string; title: string; merchantName: string; unit: string; price: number };
type Row = { key: number; productId: string; quantity: string };

function decimalToHundredths(value: string): number | null {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
  const [whole, fraction = ''] = value.split('.');
  const result = Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
  return Number.isSafeInteger(result) ? result : null;
}

function rupees(paise: number) {
  return `₹${(paise / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function TaxPreview() {
  const [skus, setSkus] = useState<Sku[] | null>(null);
  const [rows, setRows] = useState<Row[]>([{ key: 1, productId: '', quantity: '1' }]);
  const [nextKey, setNextKey] = useState(2);
  const [stateCode, setStateCode] = useState('');
  const [treatment, setTreatment] = useState<'' | 'cgst_sgst' | 'cgst_utgst' | 'igst'>('');
  const [freight, setFreight] = useState('0');
  const [freightRate, setFreightRate] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<TaxPreviewResult | null>(null);

  useEffect(() => {
    let active = true;
    adminApi.getPromotionSkus().then(value => { if (active) setSkus(value); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Unable to load materials.'); });
    return () => { active = false; };
  }, [attempt]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(''); setResult(null);
    const freightPaise = decimalToHundredths(freight);
    const rateBps = freightRate ? decimalToHundredths(freightRate) : null;
    if (!/^\d{2}$/.test(stateCode)) { setError('Enter the assumed two-digit place-of-supply state code.'); return; }
    if (!treatment) { setError('Select the assumed tax treatment.'); return; }
    if (freightPaise === null || freightPaise > 100_000_000_000) { setError('Enter a valid freight value with up to two decimal places.'); return; }
    if ((freightPaise > 0 && rateBps === null) || (freightRate && rateBps === null) || (rateBps !== null && rateBps > 10000)) {
      setError('Enter the assumed freight rate from 0 to 100%.'); return;
    }
    if (rows.some(row => !row.productId || !/^\d+$/.test(row.quantity) || Number(row.quantity) < 1 || Number(row.quantity) > 10000)) {
      setError('Select a material and enter a whole quantity from 1 to 10,000 for each row.'); return;
    }
    setBusy(true);
    try {
      setResult(await adminApi.previewTax({ items: rows.map(row => ({ productId: row.productId, quantity: Number(row.quantity) })),
        placeOfSupplyStateCode: stateCode, taxTreatment: treatment, freightTaxablePaise: freightPaise, freightTaxRateBps: rateBps }));
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to calculate preview.'); }
    finally { setBusy(false); }
  }

  return <section className="grid w-full gap-5 rounded-3xl border border-slate-100 bg-white p-6 shadow-sm sm:p-8">
    <div className="space-y-1"><h2 className="text-base font-medium text-slate-900">Tax calculation simulator</h2>
      <p className="text-xs leading-relaxed text-slate-600">For development and review only. Uses catalog base prices and saved SKU tax classifications; promotions are excluded. Enter assumed place of supply, tax treatment and freight treatment. This does not change checkout or issue documents.</p></div>
    {error && <div role="alert" className="text-sm text-rose-700">{error} {skus === null && <button type="button" className="underline" onClick={() => { setError(''); setAttempt(n => n + 1); }}>Retry</button>}</div>}
    {skus === null ? <p role="status" className="text-sm text-slate-500">{error ? 'Materials could not be loaded.' : 'Loading materials…'}</p> :
      <form className="grid gap-4" onSubmit={submit} onChange={() => setResult(null)}>
        <fieldset disabled={busy} className="grid w-full gap-4">
        {rows.map(row => <div key={row.key} className="grid w-full grid-cols-1 items-end gap-3 sm:grid-cols-[minmax(0,1fr)_8rem_auto]">
          <Select label="Material SKU" placeholder="Select a material" value={row.productId} disabled={busy}
            options={skus.map(sku => ({ value: sku.id, label: `${sku.title} · ${sku.merchantName}` }))}
            onChange={value => { setResult(null); setRows(previous => previous.map(item => item.key === row.key ? { ...item, productId: String(value) } : item)); }} />
          <Input label="Quantity" inputMode="numeric" value={row.quantity} onChange={event => setRows(previous => previous.map(item => item.key === row.key ? { ...item, quantity: event.target.value } : item))} />
          {rows.length > 1 && <Button type="button" variant="outline" onClick={() => { setResult(null); setRows(previous => previous.filter(item => item.key !== row.key)); }}>Remove</Button>}
        </div>)}
        <button type="button" className="w-fit text-xs font-medium text-orange-700 underline disabled:opacity-50" disabled={rows.length >= 100}
          onClick={() => { setResult(null); setRows(previous => [...previous, { key: nextKey, productId: '', quantity: '1' }]); setNextKey(value => value + 1); }}>Add material</button>
        <div className="grid w-full grid-cols-1 gap-4 sm:grid-cols-3">
          <Input label="Place of supply state code" inputMode="numeric" maxLength={2} value={stateCode} onChange={event => setStateCode(event.target.value)} />
          <Input label="Assumed freight value (₹)" inputMode="decimal" value={freight} onChange={event => setFreight(event.target.value)} />
          <Input label="Assumed freight tax rate (%)" inputMode="decimal" value={freightRate} onChange={event => setFreightRate(event.target.value)} />
        </div>
        <Select label="Assumed tax treatment" placeholder="Select a treatment" disabled={busy} value={treatment}
          options={[{ value: 'cgst_sgst', label: 'CGST + SGST' }, { value: 'cgst_utgst', label: 'CGST + UTGST' }, { value: 'igst', label: 'IGST' }]}
          onChange={value => { setResult(null); setTreatment(value as typeof treatment); }} />
        </fieldset>
        <Button type="submit" variant="primary" isLoading={busy} className="w-full sm:w-auto sm:justify-self-end">Calculate simulation</Button>
      </form>}
    {result && <div role="status" className="grid gap-3 rounded-2xl bg-slate-50 p-4 text-sm text-slate-700">
      <p className="font-medium text-slate-900">Simulation: {result.taxTreatment.toUpperCase().replace('_', ' + ')} · seller {result.sellerStateCode} → place of supply {result.placeOfSupplyStateCode}</p>
      {result.lines.map(line => <div key={line.productId} className="flex flex-wrap justify-between gap-2 text-xs"><span>{skus?.find(sku => sku.id === line.productId)?.title ?? line.productId} · {line.quantity} · HSN {line.hsn}</span><span>Tax {rupees(line.taxPaise)}</span></div>)}
      <div className="grid gap-1 border-t border-slate-200 pt-3 text-xs">
        <div>Taxable value: {rupees(result.totals.taxablePaise)}</div><div>CGST: {rupees(result.totals.cgstPaise)} · SGST: {rupees(result.totals.sgstPaise)} · UTGST: {rupees(result.totals.utgstPaise)} · IGST: {rupees(result.totals.igstPaise)}</div>
        <div className="font-medium text-slate-900">Estimated total: {rupees(result.totals.totalPaise)}</div>
      </div>
      <p className="text-xs text-slate-500">Simulation only. Verify the tax assumptions and rounding with your tax adviser.</p>
    </div>}
  </section>;
}
