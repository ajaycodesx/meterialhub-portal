'use client';

import React, { useEffect, useState } from 'react';
import { adminApi, type PublicBusinessInformation } from '../../lib/api';
import { Input } from '../ui/Input';
import { Button } from '../ui/Button';

const empty: PublicBusinessInformation = {
  legalName: '', address: '', customerCareEmail: '', customerCarePhone: '',
  grievanceOfficerName: '', grievanceOfficerDesignation: '', grievanceEmail: '', grievancePhone: '',
  terms: '', privacy: '', returns: '',
};

const fields: [keyof PublicBusinessInformation, string, string?][] = [
  ['legalName', 'Registered legal name'], ['address', 'Principal business address'],
  ['customerCareEmail', 'Customer care email', 'email'], ['customerCarePhone', 'Customer care phone'],
  ['grievanceOfficerName', 'Grievance officer name'], ['grievanceOfficerDesignation', 'Grievance officer designation'],
  ['grievanceEmail', 'Grievance officer email', 'email'], ['grievancePhone', 'Grievance officer phone'],
];
const policies: [keyof PublicBusinessInformation, string][] = [
  ['terms', 'Terms of sale'], ['privacy', 'Privacy notice'], ['returns', 'Returns, refunds and cancellation policy'],
];

export function PublicBusinessSettings() {
  const [data, setData] = useState<PublicBusinessInformation>(empty);
  const [ready, setReady] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    let active = true;
    adminApi.getPublicBusiness().then(result => {
      if (active) { setData(result ?? empty); setReady(true); }
    }).catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Unable to load business information.'); });
    return () => { active = false; };
  }, [attempt]);

  async function publish(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setSaving(true); setError(''); setMessage('');
    try {
      setData(await adminApi.updatePublicBusiness(data));
      setMessage('Business information and policies published.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to publish information.'); }
    finally { setSaving(false); }
  }

  return <section className="grid w-full gap-5 rounded-3xl border border-slate-100 bg-white p-6 shadow-sm sm:p-8">
    <div className="space-y-1"><h2 className="text-base font-medium text-slate-900">Public business details and policies</h2>
      <p className="text-xs leading-relaxed text-slate-600">Publishing makes these details visible to everyone. Enter actual contacts and policies reviewed for your business.</p></div>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    {!ready && error && <button type="button" onClick={() => { setError(''); setAttempt(n => n + 1); }} className="w-fit text-sm underline">Reload details</button>}
    {message && <p role="status" className="text-sm text-emerald-700">{message}</p>}
    {ready && <form onSubmit={publish} className="grid w-full gap-4">
      <div className="grid w-full gap-4 sm:grid-cols-2">{fields.map(([key, label, type]) => <div key={key} className="grid gap-1.5">
        <label htmlFor={`business-${key}`} className="text-xs font-medium text-slate-700">{label}</label>
        <Input id={`business-${key}`} type={type || 'text'} value={data[key]} onChange={e => setData(previous => ({ ...previous, [key]: e.target.value }))} maxLength={200} required />
      </div>)}</div>
      {policies.map(([key, label]) => <div key={key} className="grid gap-1.5">
        <label htmlFor={`business-${key}`} className="text-xs font-medium text-slate-700">{label}</label>
        <textarea id={`business-${key}`} className="min-h-36 w-full rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-900 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-100" value={data[key]} onChange={e => setData(previous => ({ ...previous, [key]: e.target.value }))} minLength={20} maxLength={12000} required />
      </div>)}
      <Button type="submit" variant="primary" isLoading={saving} className="w-full sm:w-auto sm:justify-self-end">Publish business details</Button>
    </form>}
  </section>;
}
