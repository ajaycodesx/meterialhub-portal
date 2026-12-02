'use client';

import React, { useEffect, useState } from 'react';
import { adminApi, type SellerTaxProfile } from '../../lib/api';
import { Input } from '../ui/Input';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';

const EMPTY: SellerTaxProfile = {
  legalName: '', gstin: '', address: '', stateName: '', stateCode: '', pincode: '', eInvoiceStatus: 'unknown',
};

export function SellerTaxSettings() {
  const [profile, setProfile] = useState<SellerTaxProfile>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [loadAttempt, setLoadAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    adminApi.getSellerTaxProfile().then(result => {
      if (!active) return;
      setProfile(result.profile ?? EMPTY);
      setLoaded(true);
    }).catch(cause => {
      if (!active) return;
      setLoaded(false);
      setError(cause instanceof Error ? cause.message : 'Unable to load seller details.');
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [loadAttempt]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setError(''); setMessage('');
    const gstin = profile.gstin.trim().toUpperCase();
    if (!/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$/.test(gstin)) {
      setError('Enter a GSTIN in the correct format.'); return;
    }
    if (gstin.slice(0, 2) !== profile.stateCode) {
      setError('The GSTIN state code must match the registered state code.'); return;
    }
    setSaving(true);
    try {
      const result = await adminApi.updateSellerTaxProfile({ ...profile, gstin });
      setProfile(result.profile ?? EMPTY);
      setMessage('Seller details saved. GST invoice issuance is not enabled.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save seller details. Check the GSTIN and address.');
    } finally { setSaving(false); }
  }

  function field(key: keyof Omit<SellerTaxProfile, 'eInvoiceStatus'>, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) {
    return <div className="grid w-full gap-1.5"><label htmlFor={`seller-${key}`} className="text-xs font-medium text-slate-700">{label}</label>
      <Input id={`seller-${key}`} value={profile[key]} onChange={event => setProfile(previous => ({ ...previous, [key]: event.target.value }))} required {...props} /></div>;
  }

  return <section className="grid w-full gap-5 rounded-3xl border border-slate-100 bg-white p-6 shadow-sm sm:p-8">
    <div className="space-y-1"><h2 className="text-base font-medium text-slate-900">MaterialHub seller tax details</h2>
      <p className="text-xs leading-relaxed text-slate-600">Enter the registered details of the MaterialHub entity. Saving this profile does not issue a GST invoice or enable e-invoicing.</p></div>
    {error && <div role="alert" className="grid gap-2 text-sm text-rose-700"><p>{error}</p>{!loading && !loaded && <button type="button" onClick={() => { setError(''); setLoading(true); setLoadAttempt(attempt => attempt + 1); }} className="w-fit underline">Reload seller details</button>}</div>}
    {loading ? <p role="status" className="text-sm text-slate-500">Loading seller details…</p> : loaded && <form onSubmit={save} className="grid w-full gap-4">
      {message && <p role="status" className="rounded-xl bg-emerald-50 p-3 text-xs text-emerald-800">{message}</p>}
      <div className="grid w-full grid-cols-1 gap-4 sm:grid-cols-2">
        {field('legalName', 'Registered legal name', { maxLength: 150 })}
        {field('gstin', 'GSTIN', { maxLength: 15, autoCapitalize: 'characters' })}
      </div>
      {field('address', 'Registered address', { maxLength: 255 })}
      <div className="grid w-full grid-cols-1 gap-4 sm:grid-cols-3">
        {field('stateName', 'Registered state', { maxLength: 80 })}
        {field('stateCode', 'GST state code', { inputMode: 'numeric', pattern: '[0-9]{2}', maxLength: 2 })}
        {field('pincode', 'PIN code', { inputMode: 'numeric', pattern: '[1-9][0-9]{5}', maxLength: 6 })}
      </div>
      <Select label="E-invoicing applicability" value={profile.eInvoiceStatus} onChange={value => setProfile(previous => ({ ...previous, eInvoiceStatus: value as SellerTaxProfile['eInvoiceStatus'] }))}
        options={[{ value: 'unknown', label: 'Not confirmed' }, { value: 'required', label: 'Required' }, { value: 'not_required', label: 'Not required' }]} />
      <p className="text-xs leading-relaxed text-slate-500">Confirm the registration and e-invoicing applicability with your tax adviser. Product tax data, invoice issuance and credit notes require separate setup.</p>
      <Button type="submit" variant="primary" isLoading={saving} className="w-full sm:w-auto sm:justify-self-end">Save seller details</Button>
    </form>}
  </section>;
}
