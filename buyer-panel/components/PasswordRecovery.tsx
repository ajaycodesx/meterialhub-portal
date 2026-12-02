'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { Input } from './ui/Input';
import { Button } from './ui/Button';

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

async function post(path: string, body: object) {
  const response = await fetch(`${API}/auth/password-recovery/${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : 'Unable to complete the request. Please try again.');
}

export function PasswordRecovery() {
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [step, setStep] = useState<'request' | 'confirm' | 'done'>('request');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError('');
    if (step === 'confirm') {
      if (password !== confirmation) { setError('Passwords do not match.'); return; }
      if (new TextEncoder().encode(password).length > 72) { setError('Password must not exceed 72 UTF-8 bytes.'); return; }
    }
    setBusy(true);
    try {
      if (step === 'request') {
        await post('request', { email: email.trim() });
        setStep('confirm');
      } else if (step === 'confirm') {
        await post('confirm', { email: email.trim(), code, new_password: password });
        window.dispatchEvent(new Event('buyer-auth-change'));
        setPassword(''); setConfirmation(''); setCode(''); setStep('done');
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to complete the request. Please try again.');
    } finally { setBusy(false); }
  }

  return (
    <section className="mx-auto grid w-full max-w-lg gap-4 px-4 py-10 sm:py-16">
      <div className="grid w-full gap-5 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="space-y-2">
          <p className="text-xs font-medium uppercase tracking-wider text-[#FF6500]">MaterialHub account</p>
          <h1 className="text-2xl font-medium text-slate-900">Reset your password</h1>
          <p className="text-sm text-slate-600">{step === 'request' ? 'Enter your registered email address to request a recovery code.' : step === 'confirm' ? 'If an eligible account exists and email delivery is available, a code will be sent. The code expires in 10 minutes.' : 'Your password has been updated. Sign in with your new password.'}</p>
        </div>
        {error && <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}
        {step !== 'done' && <form onSubmit={submit} className="grid w-full gap-4">
          <div className="grid gap-1.5"><label htmlFor="recovery-email" className="text-xs font-medium text-slate-700">Registered email</label>
            <Input id="recovery-email" type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} disabled={step === 'confirm'} required /></div>
          {step === 'confirm' && <>
            <div className="grid gap-1.5"><label htmlFor="recovery-code" className="text-xs font-medium text-slate-700">Six-digit code</label>
              <Input id="recovery-code" type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ''))} required /></div>
            <div className="grid gap-1.5"><label htmlFor="recovery-password" className="text-xs font-medium text-slate-700">New password</label>
              <Input id="recovery-password" type="password" autoComplete="new-password" minLength={8} maxLength={72} value={password} onChange={e => setPassword(e.target.value)} required /></div>
            <div className="grid gap-1.5"><label htmlFor="recovery-confirm" className="text-xs font-medium text-slate-700">Confirm new password</label>
              <Input id="recovery-confirm" type="password" autoComplete="new-password" minLength={8} maxLength={72} value={confirmation} onChange={e => setConfirmation(e.target.value)} required /></div>
          </>}
          <Button type="submit" variant="primary" isLoading={busy} className="w-full">{step === 'request' ? 'Send recovery code' : 'Update password'}</Button>
          {step === 'confirm' && <button type="button" onClick={() => { setStep('request'); setCode(''); setPassword(''); setConfirmation(''); setError(''); }} className="text-sm font-medium text-slate-700 underline">Use another email or request a new code</button>}
        </form>}
        <Link href="/" className="text-center text-sm font-medium text-[#FF6500] underline">Return to sign in</Link>
      </div>
    </section>
  );
}
