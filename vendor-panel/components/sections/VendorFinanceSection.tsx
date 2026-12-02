'use client';

import { useEffect, useState } from 'react';
import { vendorApi, type VendorSettlementStatement } from '../../lib/api';
import { Button } from '../ui/Button';

const format = (paise: number) => (paise / 100).toLocaleString('en-IN', { style: 'currency', currency: 'INR' });

export function VendorFinanceSection() {
  const [data, setData] = useState<VendorSettlementStatement | null>(null);
  const [error, setError] = useState('');
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let current = true;
    vendorApi.getSettlements(page).then((value) => {
      if (current) setData(value);
    }).catch((failure: unknown) => {
      if (current) setError(failure instanceof Error ? failure.message : 'Could not load your settlement statement.');
    });
    return () => { current = false; };
  }, [page, revision]);

  function reload(nextPage: number) {
    setData(null);
    setError('');
    setPage(nextPage);
    setRevision(value => value + 1);
  }

  return (
    <section className="space-y-5" aria-labelledby="vendor-settlement-title">
      <div className="flex items-center justify-between gap-3">
        <h2 id="vendor-settlement-title" className="text-base font-medium text-slate-900">Settlement statement</h2>
        <Button size="sm" variant="secondary" onClick={() => reload(page)}>Refresh</Button>
      </div>
      {error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : !data ? (
        <p role="status" className="text-sm text-slate-600">Loading settlement statement…</p>
      ) : <>
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ['Net earned', data.earnedPaise], ['Available balance', data.balancePaise],
            ['Reserved for payout', data.reservedPaise], ['Paid', data.paidPaise],
          ].map(([label, amount]) => (
            <div key={label} className="rounded-xl border border-slate-200 bg-white p-3">
              <dt className="text-xs text-slate-600">{label}</dt>
              <dd className="mt-1 text-base font-medium">{format(Number(amount))}</dd>
            </div>
          ))}
        </dl>
        {data.paymentHold && <p className="rounded-xl bg-amber-50 p-3 text-xs text-amber-800">Payouts are on hold while a payment is reviewed.</p>}
        <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
          {data.accountLastFour ? `Verified payout account ends in ${data.accountLastFour}` : 'Payout account verification pending'}
        </div>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="mb-3 text-sm font-medium">Order entries</h3>
          {!data.entries.length ? <p className="text-xs text-slate-600">Entries appear after delivery and payment reconciliation.</p> : (
            <table className="w-full text-left text-xs">
              <thead className="text-slate-600"><tr>{['Order', 'Date', 'Type', 'Commission', 'Net amount'].map(label =>
                <th key={label} scope="col" className="p-2 whitespace-nowrap">{label}</th>
              )}</tr></thead>
              <tbody className="divide-y divide-slate-100">
                {data.entries.map(entry => <tr key={entry.id}>
                  <td className="p-2">{entry.orderId}</td><td className="p-2 whitespace-nowrap">{new Date(entry.createdAt).toLocaleDateString('en-IN')}</td>
                  <td className="p-2 capitalize">{entry.kind}</td><td className="p-2">{format(entry.commissionPaise)}</td><td className="p-2">{format(entry.amountPaise)}</td>
                </tr>)}
              </tbody>
            </table>
          )}
          {data.totalCount > 20 && <div className="mt-3 flex justify-end gap-2">
            <Button size="sm" variant="outline" disabled={page === 1} onClick={() => reload(page - 1)}>Previous</Button>
            <Button size="sm" variant="outline" disabled={page * 20 >= data.totalCount} onClick={() => reload(page + 1)}>Next</Button>
          </div>}
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="mb-3 text-sm font-medium">Recent payouts</h3>
          {!data.payouts.length ? <p className="text-xs text-slate-600">No payouts recorded.</p> : (
            <ul className="divide-y divide-slate-100 text-xs">
              {data.payouts.map(row => <li key={row.id} className="py-2">
                {format(row.amountPaise)} · {row.state} · Account ending {row.accountLastFour}
                {row.bankReference && <div className="break-all text-slate-600">{row.bankReference}</div>}
              </li>)}
            </ul>
          )}
        </div>
      </>}
    </section>
  );
}
