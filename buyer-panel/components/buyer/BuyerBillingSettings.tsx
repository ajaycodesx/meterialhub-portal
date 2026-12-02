'use client';

import React, { useEffect, useState } from 'react';
import { buyerApi, type BuyerBillingProfile } from '../../lib/api';
import { Input } from '../ui/Input';
import { Button } from '../ui/Button';

const EMPTY: BuyerBillingProfile = { legalName: '', gstin: null, address: '', stateName: '', stateCode: '', pincode: '' };

export function BuyerBillingSettings() {
  const [profile, setProfile] = useState<BuyerBillingProfile>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [loadAttempt, setLoadAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    buyerApi.getBillingProfile().then(result => {
      if (!active) return;
      setProfile(result.profile ?? EMPTY); setLoaded(true);
    }).catch(cause => {
      if (!active) return;
      setLoaded(false); setError(cause instanceof Error ? cause.message : 'Unable to load billing details.');
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [loadAttempt]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setError(''); setMessage('');
    const gstin = profile.gstin?.trim().toUpperCase() || null;
    if (gstin && !/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$/.test(gstin)) { setError('Enter a GSTIN in the correct format.'); return; }
    if (gstin && gstin.slice(0, 2) !== profile.stateCode) { setError('The GSTIN state code must match the billing state code.'); return; }
    setSaving(true);
    try {
      const result = await buyerApi.saveBillingProfile({ ...profile, gstin });
      setProfile(result.profile); setMessage('Billing details saved. Previous orders are unchanged.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save billing details.');
    } finally { setSaving(false); }
  }

  function field(key: keyof BuyerBillingProfile, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) {
    return <div className="grid w-full gap-1.5"><label htmlFor={`billing-${key}`} className="text-xs font-medium text-slate-700">{label}</label>
      <Input id={`billing-${key}`} value={profile[key] ?? ''} onChange={event => setProfile(previous => ({ ...previous, [key]: event.target.value }))} {...props} /></div>;
  }

  return <section className="grid w-full gap-4 rounded-2xl border border-slate-200 bg-slate-50/70 p-4 sm:p-5">
    <div className="space-y-1"><h3 className="text-sm font-medium text-slate-900">Billing details</h3>
      <p className="text-xs leading-relaxed text-slate-600">Future orders keep a copy of the billing details saved at checkout. Updating them does not change past orders or issue a tax invoice.</p></div>
    {error && <div role="alert" className="grid gap-2 text-xs text-rose-700"><p>{error}</p>{!loading && !loaded && <button type="button" onClick={() => { setError(''); setLoading(true); setLoadAttempt(attempt => attempt + 1); }} className="w-fit underline">Reload billing details</button>}</div>}
    {loading ? <p role="status" className="text-xs text-slate-500">Loading billing details…</p> : loaded && <form onSubmit={save} className="grid w-full gap-4">
      {message && <p role="status" className="text-xs text-emerald-700">{message}</p>}
      <div className="grid w-full grid-cols-1 gap-4 sm:grid-cols-2">
        {field('legalName', 'Billing name', { required: true, maxLength: 150 })}
        {field('gstin', 'GSTIN (optional)', { maxLength: 15, autoCapitalize: 'characters' })}
      </div>
      {field('address', 'Billing address', { required: true, maxLength: 255 })}
      <div className="grid w-full grid-cols-1 gap-4 sm:grid-cols-3">
        {field('stateName', 'Billing state', { required: true, maxLength: 80 })}
        {field('stateCode', 'GST state code', { required: true, inputMode: 'numeric', pattern: '[0-9]{2}', maxLength: 2 })}
        {field('pincode', 'PIN code', { required: true, inputMode: 'numeric', pattern: '[1-9][0-9]{5}', maxLength: 6 })}
      </div>
      <Button type="submit" variant="primary" isLoading={saving} className="w-full sm:w-auto sm:justify-self-end">Save billing details</Button>
    </form>}
  </section>;
}
