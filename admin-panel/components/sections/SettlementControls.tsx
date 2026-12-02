'use client';

import { useState } from 'react';
import { adminApi, type OrderLedger, type PayoutDecision, type SettlementParty, type SettlementStatement } from '../../lib/api';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { TestCreditAllocation } from './TestCreditAllocation';

const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const format = (paise: number) => rupees.format(paise / 100);
const amountPaise = (value: string) => /^\d+(\.\d{1,2})?$/.test(value.trim()) ? Math.round(Number(value) * 100) : 0;

const payoutActions: Record<string, { state: PayoutDecision; label: string }[]> = {
  requested: [{ state: 'approved', label: 'Approve' }, { state: 'failed', label: 'Close without transfer' }],
  approved: [{ state: 'paid', label: 'Record bank transfer' }, { state: 'failed', label: 'Record failure' }],
  paid: [{ state: 'reversed', label: 'Record reversal' }],
};

export function SettlementControls() {
  const [orderInput, setOrderInput] = useState('');
  const [order, setOrder] = useState<{ id: string; ledger: OrderLedger } | null>(null);
  const [credited, setCredited] = useState('');
  const [fees, setFees] = useState('');
  const [deductedRefunds, setDeductedRefunds] = useState('');
  const [bankReference, setBankReference] = useState('');
  const [selectedRefund, setSelectedRefund] = useState('');
  const [testRefund, setTestRefund] = useState('');
  const [refundDebit, setRefundDebit] = useState('');
  const [refundReference, setRefundReference] = useState('');
  const [kind, setKind] = useState<SettlementParty>('vendor');
  const [partyInput, setPartyInput] = useState('');
  const [payee, setPayee] = useState<{ kind: SettlementParty; id: string; statement: SettlementStatement } | null>(null);
  const [lastFour, setLastFour] = useState('');
  const [verification, setVerification] = useState('');
  const [payout, setPayout] = useState('');
  const [requestKey, setRequestKey] = useState('');
  const [decision, setDecision] = useState<{ id: string; state: PayoutDecision; label: string } | null>(null);
  const [evidence, setEvidence] = useState('');
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const matchedRefund = order?.ledger.refunds.find(refund => refund.id === selectedRefund);
  const refundDebitLimit = matchedRefund && order
    ? Math.min(matchedRefund.amountPaise - matchedRefund.bankDebitedPaise, order.ledger.unmatchedRefundPaise)
    : 0;

  async function run(operation: () => Promise<void>) {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await operation();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not complete the settlement action.');
    } finally {
      setBusy(false);
    }
  }

  async function loadOrder(id: string) {
    const ledger = await adminApi.getOrderLedger(id);
    setOrder({ id, ledger });
  }

  async function loadPayee(kind: SettlementParty, id: string, nextPage = 1) {
    const statement = await adminApi.getSettlementPayee(kind, id, nextPage);
    setPayee({ kind, id, statement });
    setPage(nextPage);
  }

  return (
    <section aria-labelledby="settlement-controls-title" className="rounded-2xl border border-slate-200 bg-white p-4 space-y-5">
      <h2 id="settlement-controls-title" className="text-sm font-semibold text-slate-900">Settlement ledger and payouts</h2>
      {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}
      {message && <p role="status" className="text-xs text-emerald-700">{message}</p>}
      <div className="grid w-full min-w-0 grid-cols-1 gap-6 xl:grid-cols-2">
        <div className="min-w-0 space-y-3">
          <form className="grid w-full min-w-0 grid-cols-1 items-end gap-2 sm:grid-cols-[minmax(0,1fr)_auto]" onSubmit={(event) => {
            event.preventDefault();
            setOrder(null);
            setCredited('');
            setFees('');
            setDeductedRefunds('');
            setBankReference('');
            setSelectedRefund('');
            setRefundDebit('');
            setRefundReference('');
            void run(() => loadOrder(orderInput.trim()));
          }}>
            <Input label="Order ID" value={orderInput} required onChange={(event) => setOrderInput(event.target.value)} />
            <Button type="submit" size="lg" variant="secondary" disabled={busy}>Find order</Button>
          </form>
          {order && <div className="space-y-3 rounded-xl bg-slate-50 p-3 text-xs">
            <p className="break-all font-medium">{order.id}</p>
            {order.ledger.terms ? <dl className="grid grid-cols-2 gap-2">
              <div><dt>Materials</dt><dd>{format(order.ledger.terms.materialsPaise)}</dd></div>
              <div><dt>Freight and unloading</dt><dd>{format(order.ledger.terms.freightPaise)}</dd></div>
              <div><dt>Estimated tax</dt><dd>{format(order.ledger.terms.estimatedTaxPaise)}</dd></div>
              <div><dt>Vendor commission rate</dt><dd>{order.ledger.terms.commissionBps / 100}%</dd></div>
            </dl> : <p>Historic order. Commercial terms require review.</p>}
            {order.ledger.entries.length ? (
              <ul className="divide-y divide-slate-200">
                {order.ledger.entries.map((entry) => <li key={entry.id} className="py-1.5">
                  <div className="flex justify-between gap-2"><span className="capitalize">{entry.kind.replaceAll('_', ' ')}</span><span>{format(entry.amountPaise)}</span></div>
                  {entry.reference && <p className="break-all text-slate-600">{entry.reference}</p>}
                  {entry.kind === 'refund_bank_debit' && <p className="break-all text-slate-600">
                    Refund {order.ledger.refunds.find(refund => refund.id === entry.refundId)?.providerId ?? entry.refundId}
                  </p>}
                  {(entry.vendorPaise !== 0 || entry.driverPaise !== 0 || entry.commissionPaise !== 0) &&
                    <p className="text-slate-600">Vendor {format(entry.vendorPaise)} · Driver {format(entry.driverPaise)} · Commission {format(entry.commissionPaise)}</p>}
                </li>)}
              </ul>
            ) : <p>Awaiting payment activity.</p>}
            {order.ledger.entries.some((entry) => entry.kind === 'capture') && !order.ledger.entries.some((entry) => entry.kind === 'bank_receipt') && (
              <form className="space-y-2 border-t border-slate-200 pt-2" onSubmit={(event) => {
                event.preventDefault();
                void run(async () => {
                  await adminApi.reconcileOrderCredit(order.id, amountPaise(credited), amountPaise(fees), amountPaise(deductedRefunds), bankReference.trim());
                  await loadOrder(order.id);
                  setMessage('Bank credit reconciled.');
                });
              }}>
                <p>Use the order’s share of the bank credit and gateway fee from the settlement report.</p>
                <div className="grid w-full min-w-0 grid-cols-1 gap-2 sm:grid-cols-2">
                  <Input label="Bank credit (INR)" value={credited} inputMode="decimal" onChange={(event) => setCredited(event.target.value)} />
                  <Input label="Gateway fee (INR)" value={fees} inputMode="decimal" onChange={(event) => setFees(event.target.value)} />
                  <Input label="Refunds deducted by gateway (INR)" value={deductedRefunds} inputMode="decimal" onChange={(event) => setDeductedRefunds(event.target.value)} />
                </div>
                <Input label="Settlement or bank reference" value={bankReference} onChange={(event) => setBankReference(event.target.value)} />
                <Button type="submit" size="sm" variant="secondary" disabled={busy || !amountPaise(credited) || bankReference.trim().length < 3}>Reconcile bank credit</Button>
              </form>
            )}
            {!!order.ledger.refunds.length && (
              <div className="space-y-2 border-t border-slate-200 pt-2">
                <h3 className="font-medium">Refund reconciliation</h3>
                <dl className="grid grid-cols-2 gap-2">
                  <div><dt>Included in original credit</dt><dd>{format(order.ledger.creditOffsetPaise)}</dd></div>
                  <div><dt>Unmatched refunds</dt><dd>{format(order.ledger.unmatchedRefundPaise)}</dd></div>
                </dl>
                {order.ledger.unmatchedRefundPaise > 0 && (
                  <form className="space-y-2" onSubmit={(event) => {
                    event.preventDefault();
                    if (!selectedRefund || !amountPaise(refundDebit) || amountPaise(refundDebit) > refundDebitLimit) return;
                    void run(async () => {
                      await adminApi.reconcileRefundDebit(order.id, selectedRefund, amountPaise(refundDebit), refundReference.trim());
                      await loadOrder(order.id);
                      setSelectedRefund('');
                      setRefundDebit('');
                      setRefundReference('');
                      if (payee) await loadPayee(payee.kind, payee.id, page);
                      setMessage('Refund bank debit reconciled.');
                    });
                  }}>
                    <Select label="Processed refund" value={selectedRefund} onChange={value => setSelectedRefund(String(value))}
                      placeholder="Select a processed refund"
                      options={order.ledger.refunds.filter(refund => refund.bankDebitedPaise < refund.amountPaise).map(refund => ({
                        value: refund.id, label: `${refund.providerId ?? refund.id} · ${format(refund.amountPaise)}`,
                      }))} />
                    <Input label="Separate debit (INR)" aria-label="Separate debit in INR" helperText={matchedRefund ? `Up to ${format(refundDebitLimit)}` : undefined}
                      value={refundDebit} inputMode="decimal" onChange={event => setRefundDebit(event.target.value)} />
                    <Input label="Bank debit reference" aria-label="Bank debit reference" maxLength={128} value={refundReference}
                      onChange={event => setRefundReference(event.target.value)} />
                    <Button type="submit" size="sm" variant="secondary"
                      disabled={busy || !amountPaise(refundDebit) || amountPaise(refundDebit) > refundDebitLimit || refundReference.trim().length < 3}>
                      Reconcile refund debit
                    </Button>
                  </form>
                )}
                {process.env.NODE_ENV === 'development' && <div className="grid gap-2 border-t border-slate-200 pt-3">
                  <Select label="Test refund allocation" value={testRefund} placeholder="Select a processed refund"
                    options={order.ledger.refunds.map(refund => ({ value: refund.id, label: `${refund.providerId ?? refund.id} · ${format(refund.amountPaise)}` }))}
                    onChange={value => setTestRefund(String(value))} />
                  {order.ledger.refunds.some(refund => refund.id === testRefund) && <TestCreditAllocation key={testRefund} refundId={testRefund} />}
                </div>}
              </div>
            )}
          </div>}
        </div>
        <div className="min-w-0 space-y-3">
          <form className="grid w-full min-w-0 grid-cols-1 items-end gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_auto]" onSubmit={(event) => {
            event.preventDefault();
            setPayee(null);
            setDecision(null);
            setPayout('');
            setRequestKey('');
            setLastFour('');
            setVerification('');
            void run(() => loadPayee(kind, partyInput.trim()));
          }}>
            <Select label="Payee type" value={kind} onChange={value => setKind(value as SettlementParty)}
              options={[{ value: 'vendor', label: 'Vendor' }, { value: 'driver', label: 'Driver' }]} />
            <Input label="Payee ID" value={partyInput} required onChange={(event) => setPartyInput(event.target.value)} />
            <Button type="submit" size="lg" variant="secondary" disabled={busy}>Find payee</Button>
          </form>
          {payee && <div className="space-y-3 rounded-xl bg-slate-50 p-3 text-xs">
            <p className="font-medium">{payee.statement.name} · {payee.id}</p>
            <dl className="grid grid-cols-2 gap-2">
              <div><dt>Earned</dt><dd>{format(payee.statement.earnedPaise)}</dd></div>
              <div><dt>Available</dt><dd>{format(payee.statement.balancePaise)}</dd></div>
              <div><dt>Reserved</dt><dd>{format(payee.statement.reservedPaise)}</dd></div>
              <div><dt>Paid</dt><dd>{format(payee.statement.paidPaise)}</dd></div>
            </dl>
            {payee.statement.paymentHold && <p className="text-amber-800">Payout approval is on hold for a payment exception.</p>}
            <p>{payee.statement.accountLastFour ? `Verified account ends in ${payee.statement.accountLastFour}` : 'Bank account verification pending'}</p>
            <details className="border-y border-slate-200 py-2">
              <summary className="cursor-pointer font-medium">Record account verification</summary>
              <form className="mt-2 space-y-2" onSubmit={(event) => {
                event.preventDefault();
                void run(async () => {
                  await adminApi.verifySettlementPayee(payee.kind, payee.id, lastFour, verification.trim());
                  await loadPayee(payee.kind, payee.id, page);
                  setVerification('');
                  setMessage('Verification recorded.');
                });
              }}>
                <Input label="Account last four digits" inputMode="numeric" maxLength={4} value={lastFour} onChange={(event) => setLastFour(event.target.value)} />
                <Input label="Bank verification reference" value={verification} onChange={(event) => setVerification(event.target.value)} />
                <Button type="submit" size="sm" variant="secondary" disabled={busy || !/^\d{4}$/.test(lastFour) || verification.trim().length < 3}>Save verification</Button>
              </form>
            </details>
            {payee.statement.releaseEnabled ? (
              <form className="grid w-full min-w-0 grid-cols-1 items-end gap-2 sm:grid-cols-[minmax(0,1fr)_auto]" onSubmit={(event) => {
                event.preventDefault();
                const key = requestKey || crypto.randomUUID();
                setRequestKey(key);
                void run(async () => {
                  await adminApi.requestSettlementPayout(payee.kind, payee.id, amountPaise(payout), key);
                  setPayout('');
                  setRequestKey('');
                  await loadPayee(payee.kind, payee.id, page);
                  setMessage('Payout requested. A second administrator must approve it.');
                });
              }}>
                <Input label="Payout (INR)" inputMode="decimal" value={payout} onChange={(event) => {
                  setPayout(event.target.value);
                  setRequestKey('');
                }} />
                <Button type="submit" size="sm" variant="secondary" disabled={busy || payee.statement.paymentHold || !payee.statement.accountLastFour || !amountPaise(payout) || amountPaise(payout) > payee.statement.balancePaise}>Request payout</Button>
              </form>
            ) : <p>Payout release is disabled in this environment.</p>}
            {!!payee.statement.payouts.length && <ul className="divide-y divide-slate-200">
              {payee.statement.payouts.map((row) => <li key={row.id} className="space-y-1 py-2">
                <p>{format(row.amountPaise)} · {row.state} · Account ending {row.accountLastFour}</p>
                {row.bankReference && <p className="break-all text-slate-600">{row.bankReference}</p>}
                <div className="flex flex-wrap gap-2">
                  {payoutActions[row.state]?.map((action) => <Button key={action.state} size="sm" variant="outline" disabled={busy} onClick={() => {
                    setDecision({ ...action, id: row.id });
                    setEvidence('');
                  }}>{action.label}</Button>)}
                </div>
              </li>)}
            </ul>}
            {decision && <form className="space-y-2 rounded-xl border border-slate-200 p-2" onSubmit={(event) => {
              event.preventDefault();
              void run(async () => {
                await adminApi.updateSettlementPayout(decision.id, decision.state, evidence.trim() || undefined);
                setDecision(null);
                await loadPayee(payee.kind, payee.id, page);
                setMessage('Payout record updated.');
              });
            }}>
              <p className="font-medium">{decision.label}</p>
              {decision.state !== 'approved' && <Input label="Bank reference or verification evidence" value={evidence} onChange={(event) => setEvidence(event.target.value)} />}
              <div className="flex gap-2">
                <Button type="submit" size="sm" variant="secondary" disabled={busy || (decision.state !== 'approved' && evidence.trim().length < 3)}>Confirm</Button>
                <Button type="button" size="sm" variant="outline" onClick={() => setDecision(null)}>Cancel</Button>
              </div>
            </form>}
            {!!payee.statement.entries.length && <div className="space-y-2">
              <h3 className="font-medium">Statement entries</h3>
              <ul className="divide-y divide-slate-200">
                {payee.statement.entries.map((entry) => <li key={entry.id} className="flex flex-wrap justify-between gap-1 py-1.5">
                  <span>{entry.orderId}</span><span className="capitalize">{entry.kind} · {format(entry.amountPaise)}</span>
                </li>)}
              </ul>
              {payee.statement.totalCount > 20 && <div className="flex justify-end gap-2">
                <Button size="sm" variant="outline" disabled={busy || page === 1} onClick={() => run(() => loadPayee(payee.kind, payee.id, page - 1))}>Previous</Button>
                <Button size="sm" variant="outline" disabled={busy || page * 20 >= payee.statement.totalCount} onClick={() => run(() => loadPayee(payee.kind, payee.id, page + 1))}>Next</Button>
              </div>}
            </div>}
          </div>}
        </div>
      </div>
    </section>
  );
}
