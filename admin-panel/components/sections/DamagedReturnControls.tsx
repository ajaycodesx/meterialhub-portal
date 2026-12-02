'use client';

import React, { useState } from 'react';
import { adminApi } from '../../lib/api';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';

export type DamageAction = { id: string; action: string; quantity: number; note: string };
type Payload = { quantity: number; action: string; note: string; confirmAction: true };

export function DamagedReturnControls({ receiptId, quantity, unit, actions, onRefresh }: {
  receiptId: string; quantity: number; unit: string; actions: DamageAction[]; onRefresh: () => Promise<void>;
}) {
  const [count, setCount] = useState('');
  const [action, setAction] = useState('');
  const [note, setNote] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [pending, setPending] = useState<{ key: string; payload: Payload } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const remaining = quantity - actions.reduce((sum, entry) => sum + entry.quantity, 0);
  const amount = Number(count);
  const valid = Number.isInteger(amount) && amount > 0 && amount <= remaining && !!action && note.trim().length >= 3 && confirmed;

  async function submit() {
    if (busy || (!pending && !valid)) return;
    const submission = pending || { key: crypto.randomUUID(), payload: { quantity: amount, action, note: note.trim(), confirmAction: true as const } };
    setPending(submission); setBusy(true); setMessage('');
    try {
      await adminApi.recordDamagedAction(receiptId, submission.payload, submission.key);
      await onRefresh();
      setPending(null); setCount(''); setAction(''); setNote(''); setConfirmed(false);
      setMessage('Action recorded.');
    } catch (error) {
      setMessage(`${error instanceof Error ? error.message : 'Could not record action.'} Retry the same action or reopen the claim to check its status.`);
    } finally { setBusy(false); }
  }

  return <div className="space-y-2 rounded-xl bg-slate-50 p-3">
    <p className="font-medium text-slate-800">Damaged material awaiting action: {remaining} {unit}</p>
    {actions.map(entry => <p key={entry.id} className="text-slate-600">{entry.quantity} {unit} · {entry.action === 'restocked' ? 'Inspected and added to stock' : 'Disposal recorded'} · {entry.note}</p>)}
    {(remaining > 0 || pending) && <>
      <div className="grid w-full grid-cols-1 gap-3 sm:grid-cols-2">
        <Input label="Quantity" type="number" min={1} max={remaining} value={count} disabled={busy || !!pending} onChange={e => setCount(e.target.value)} />
        <Select label="Action taken" value={action} placeholder="Choose the completed action" disabled={busy || !!pending} onChange={value => setAction(String(value))} options={[
          { value: 'restocked', label: 'Inspected and suitable for sale' },
          { value: 'disposed', label: 'Disposal completed' },
        ]} />
      </div>
      <Input label="Action notes" value={note} maxLength={500} disabled={busy || !!pending} onChange={e => setNote(e.target.value)} placeholder="Describe inspection or disposal" />
      <label className="flex items-start gap-2 text-slate-700"><input type="checkbox" checked={confirmed} disabled={busy || !!pending} onChange={e => setConfirmed(e.target.checked)} /> I confirm this action has actually been completed.</label>
      <Button variant="secondary" size="sm" disabled={!pending && !valid} isLoading={busy} onClick={submit}>{pending ? 'Retry same action' : 'Record action'}</Button>
    </>}
    {message && <p role="status" className="text-slate-700">{message}</p>}
  </div>;
}
