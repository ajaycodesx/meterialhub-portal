'use client';

import React, { useState } from 'react';
import { adminApi } from '../../lib/api';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { DamagedReturnControls, type DamageAction } from './DamagedReturnControls';

type Claim = { orderItemId: string; title: string; quantity: number; unit: string };
type Receipt = { id: string; orderItemId: string; quantity: number; unit: string; disposition: string; note: string; damageActions?: DamageAction[] };
type Payload = { orderItemId: string; quantity: number; disposition: string; note: string; confirmReceived: true };

export function ReturnReceiptControls({ dispute, onRefresh }: { dispute: { id: string; claimedItems: Claim[]; returnReceipts: Receipt[]; canRecordReturn: boolean }; onRefresh: () => Promise<void> }) {
  const [itemId, setItemId] = useState('');
  const [quantity, setQuantity] = useState('');
  const [disposition, setDisposition] = useState('');
  const [note, setNote] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [pending, setPending] = useState<{ key: string; payload: Payload } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const receipts = dispute.returnReceipts || [];
  const claims = (dispute.claimedItems || []).map(item => ({ ...item, remaining: item.quantity - receipts.filter(r => r.orderItemId === item.orderItemId).reduce((sum, r) => sum + r.quantity, 0) }));
  const selected = claims.find(item => item.orderItemId === itemId);
  const count = Number(quantity);
  const valid = !!selected && !!disposition && Number.isInteger(count) && count > 0 && count <= selected.remaining && note.trim().length >= 3 && confirmed;

  async function save() {
    if (busy || (!pending && !valid)) return;
    const submission = pending || { key: crypto.randomUUID(), payload: { orderItemId: itemId, quantity: count, disposition, note: note.trim(), confirmReceived: true as const } };
    setPending(submission);
    setBusy(true);
    setMessage('');
    try {
      await adminApi.recordReturn(dispute.id, submission.payload, submission.key);
      await onRefresh();
      setPending(null);
      setQuantity(''); setDisposition(''); setNote(''); setConfirmed(false);
      setMessage('Receipt recorded. Refunds are handled separately.');
    } catch (error) {
      setMessage(`${error instanceof Error ? error.message : 'Could not record the receipt.'} Retry the same receipt or refresh the claim to check its status.`);
    } finally { setBusy(false); }
  }

  return <div className="space-y-3 rounded-xl border border-slate-200 p-3">
    <h3 className="font-medium text-slate-900">Returned materials</h3>
    <p className="text-slate-600">Record goods only after they are physically received. Damaged goods do not increase available stock. Refunds are handled separately.</p>
    {receipts.map(receipt => <div key={receipt.id} className="space-y-2">
      <p className="text-slate-600">{claims.find(item => item.orderItemId === receipt.orderItemId)?.title || 'Material'} · {receipt.quantity} {receipt.unit} · {receipt.disposition === 'restocked' ? 'Added to stock' : 'Damaged'} · {receipt.note}</p>
      {receipt.disposition === 'damaged' && <DamagedReturnControls receiptId={receipt.id} quantity={receipt.quantity} unit={receipt.unit} actions={receipt.damageActions || []} onRefresh={onRefresh} />}
    </div>)}
    {dispute.canRecordReturn && claims.some(item => item.remaining > 0) && <>
      <Select label="Material" value={itemId} disabled={busy || !!pending} onChange={value => setItemId(String(value))}
        options={claims.filter(item => item.remaining > 0).map(item => ({ value: item.orderItemId, label: `${item.title} · ${item.remaining} ${item.unit} remaining` }))} />
      <div className="grid w-full grid-cols-1 gap-3 sm:grid-cols-2">
        <Input label="Quantity received" type="number" min={1} max={selected?.remaining} value={quantity} disabled={busy || !!pending} onChange={e => setQuantity(e.target.value)} />
        <Select label="Condition" value={disposition} placeholder="Choose material condition" disabled={busy || !!pending} onChange={value => setDisposition(String(value))} options={[{ value: 'restocked', label: 'Good condition — add to stock' }, { value: 'damaged', label: 'Damaged — do not add to stock' }]} />
      </div>
      <Input label="Receipt notes" value={note} maxLength={500} disabled={busy || !!pending} onChange={e => setNote(e.target.value)} placeholder="Describe the received materials" />
      <label className="flex items-start gap-2 text-slate-700"><input type="checkbox" checked={confirmed} disabled={busy || !!pending} onChange={e => setConfirmed(e.target.checked)} /> I confirm these materials were physically received and checked.</label>
      <Button variant="secondary" size="sm" disabled={!pending && !valid} isLoading={busy} onClick={save}>{pending ? 'Retry same receipt' : 'Record received materials'}</Button>
    </>}
    {message && <p role="status" className="text-slate-700">{message}</p>}
  </div>;
}
