'use client';

import { useEffect, useState } from 'react';
import { driverApi, type DriverSettlementStatement as Statement } from '../../lib/api';

const format = (paise: number) => (paise / 100).toLocaleString('en-IN', { style: 'currency', currency: 'INR' });

export function DriverSettlementStatement() {
  const [page, setPage] = useState(1);
  const [statement, setStatement] = useState<Statement | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    driverApi.getSettlements(page).then((value) => {
      if (active) setStatement(value);
    }).catch((failure: unknown) => {
      if (active) setError(failure instanceof Error ? failure.message : 'Could not load the payout statement.');
    });
    return () => { active = false; };
  }, [page]);

  function changePage(next: number) {
    setStatement(null);
    setError('');
    setPage(next);
  }

  if (error) return <p role="alert" className="text-xs text-rose-700">{error}</p>;
  if (!statement) return <p role="status" className="text-xs text-slate-600">Loading payout statement…</p>;
  return (
    <div className="space-y-3 text-xs">
      <p className="text-slate-600">
        {statement.accountLastFour ? `Verified account ends in ${statement.accountLastFour}` : 'Payout account verification pending'}
      </p>
      {statement.paymentHold && <p className="text-amber-800">Payouts are on hold while a payment is reviewed.</p>}
      <dl className="grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-3">
        <div><dt>Net earned</dt><dd className="font-medium">{format(statement.earnedPaise)}</dd></div>
        <div><dt>Available</dt><dd className="font-medium">{format(statement.balancePaise)}</dd></div>
        <div><dt>Reserved for payout</dt><dd className="font-medium">{format(statement.reservedPaise)}</dd></div>
        <div><dt>Paid</dt><dd className="font-medium">{format(statement.paidPaise)}</dd></div>
      </dl>
      <h4 className="font-medium">Reconciled trips</h4>
      {statement.entries.length ? <ul className="max-h-56 divide-y divide-slate-100 overflow-y-auto">
        {statement.entries.map(entry => <li key={entry.id} className="flex justify-between gap-2 py-2">
          <span className="min-w-0 break-all">{entry.orderId}</span><span className="shrink-0">{format(entry.amountPaise)}</span>
        </li>)}
      </ul> : <p className="text-slate-600">No reconciled trips yet.</p>}
      {statement.totalCount > 20 && <div className="flex justify-end gap-2">
        <button type="button" className="rounded-lg border p-2 disabled:opacity-40" disabled={page === 1} onClick={() => changePage(page - 1)}>Previous</button>
        <button type="button" className="rounded-lg border p-2 disabled:opacity-40" disabled={page * 20 >= statement.totalCount} onClick={() => changePage(page + 1)}>Next</button>
      </div>}
      <h4 className="font-medium">Recent payouts</h4>
      {statement.payouts.length ? <ul className="divide-y divide-slate-100">
        {statement.payouts.map(row => <li key={row.id} className="py-2">
          {format(row.amountPaise)} · {row.state}
          {row.bankReference && <p className="break-all text-slate-600">{row.bankReference}</p>}
        </li>)}
      </ul> : <p className="text-slate-600">No payouts recorded.</p>}
    </div>
  );
}
