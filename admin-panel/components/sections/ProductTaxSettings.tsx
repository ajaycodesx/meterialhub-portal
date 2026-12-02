'use client';

import React, { useEffect, useState } from 'react';
import { adminApi } from '../../lib/api';
import { Input } from '../ui/Input';
import { Button } from '../ui/Button';

export function ProductTaxSettings({ productId }: { productId: string }) {
  const [hsn, setHsn] = useState('');
  const [unit, setUnit] = useState('');
  const [rate, setRate] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    let active = true;
    adminApi.getProductTaxProfile(productId).then(result => {
      if (!active) return;
      setHsn(result.profile?.hsn ?? '');
      setUnit(result.profile?.unitCode ?? '');
      setRate(result.profile ? String(result.profile.taxRateBps / 100) : '');
      setLoaded(true);
    }).catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Unable to load tax details.'); });
    return () => { active = false; };
  }, [productId, loadAttempt]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setError(''); setMessage('');
    if (!/^(?:[0-9]{4}|[0-9]{6}|[0-9]{8})$/.test(hsn)) { setError('Enter a 4, 6, or 8 digit HSN code.'); return; }
    if (!/^[A-Z0-9]{2,10}$/.test(unit.trim().toUpperCase())) { setError('Enter a valid unit code.'); return; }
    if (!/^(?:[0-9]{1,2}|100)(?:\.[0-9]{1,2})?$/.test(rate)) { setError('Enter a tax rate between 0 and 100 with up to two decimal places.'); return; }
    const [whole, fraction = ''] = rate.split('.');
    const taxRateBps = Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
    if (taxRateBps > 10000) { setError('Tax rate must not exceed 100%.'); return; }
    setSaving(true);
    try {
      await adminApi.updateProductTaxProfile(productId, { hsn, unitCode: unit.trim().toUpperCase(), taxRateBps });
      setMessage('Tax classification saved. It is available for development scenarios only.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save tax details.');
    } finally { setSaving(false); }
  }

  return <section className="grid w-full gap-4 rounded-2xl bg-white p-6 shadow-xs">
    <div className="space-y-1"><h3 className="text-base font-medium text-slate-900">Material tax classification</h3>
      <p className="text-xs leading-relaxed text-slate-600">Configure and verify this SKU&apos;s HSN, unit and tax rate with your tax adviser. Development checkout can simulate these rates; live tax calculation and invoices are not enabled.</p></div>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    {!loaded && error && <Button type="button" variant="secondary" onClick={() => { setError(''); setLoadAttempt(attempt => attempt + 1); }} className="w-full sm:w-auto sm:justify-self-start">Retry loading tax classification</Button>}
    {message && <p role="status" className="text-sm text-emerald-700">{message}</p>}
    {loaded && <form onSubmit={save} className="grid w-full gap-4">
      <div className="grid w-full grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="grid gap-1.5"><label htmlFor="sku-hsn" className="text-xs font-medium text-slate-700">HSN code</label><Input id="sku-hsn" value={hsn} onChange={e => setHsn(e.target.value)} inputMode="numeric" maxLength={8} required /></div>
        <div className="grid gap-1.5"><label htmlFor="sku-unit" className="text-xs font-medium text-slate-700">Unit code</label><Input id="sku-unit" value={unit} onChange={e => setUnit(e.target.value)} maxLength={10} required /></div>
        <div className="grid gap-1.5"><label htmlFor="sku-tax-rate" className="text-xs font-medium text-slate-700">Tax rate (%)</label><Input id="sku-tax-rate" type="text" inputMode="decimal" value={rate} onChange={e => setRate(e.target.value)} required /></div>
      </div>
      <Button type="submit" variant="primary" isLoading={saving} className="w-full sm:w-auto sm:justify-self-end">Save tax classification</Button>
    </form>}
  </section>;
}
