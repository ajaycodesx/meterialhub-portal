'use client';

import { useEffect, useState } from 'react';
import { adminApi, type CashReconciliationRow } from '../../lib/api';
import { Button } from '../ui/Button';
import { DateTimePicker } from '../ui/DateTimePicker';

const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });

function todayInIndia() {
  const indiaTime = new Date(Date.now() + 330 * 60_000);
  return indiaTime.toISOString().slice(0, 10);
}

export function CashReconciliation({ revision }: { revision: number }) {
  const [day, setDay] = useState(todayInIndia);
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<CashReconciliationRow[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    if (!day) return;
    adminApi.getCashReconciliation(day, page).then(({ drivers, totalCount }) => {
      if (active) {
        setRows(drivers);
        setTotal(totalCount);
      }
    }).catch((failure: unknown) => {
      if (active) setError(failure instanceof Error ? failure.message : 'Could not load cash reconciliation.');
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [day, page, revision]);

  function changePage(nextPage: number) {
    setPage(nextPage);
    setLoading(true);
    setError('');
  }

  return (
    <section aria-labelledby="cash-reconciliation-title" className="rounded-2xl border border-slate-200 bg-white p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="cash-reconciliation-title" className="text-sm font-semibold text-slate-900">Daily cash reconciliation</h2>
        <div className="w-full sm:w-80">
          <DateTimePicker label="Date (IST)" value={day} max={todayInIndia()}
            onChange={(value) => {
              setDay(value);
              changePage(1);
            }} />
        </div>
      </div>
      {error ? <p role="alert" className="text-xs text-rose-700">{error}</p>
        : day && loading ? <p role="status" className="text-xs text-slate-600">Loading cash balances…</p>
        : day && rows.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>{['Driver', 'Opening balance', 'Collected', 'Deposited', 'Closing balance'].map((heading) => (
                  <th key={heading} scope="col" className="p-2 whitespace-nowrap">{heading}</th>
                ))}</tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {rows.map((row) => <tr key={row.driverId}>
                  <td className="p-2 whitespace-nowrap">{row.name}</td>
                  {[row.openingPaise, row.collectedPaise, row.remittedPaise, row.closingPaise].map((amount, index) => (
                    <td key={index} className="p-2 whitespace-nowrap">{currency.format(amount / 100)}</td>
                  ))}
                </tr>)}
              </tbody>
            </table>
          </div>
        ) : day ? <p className="text-xs text-slate-600">No cash movements or opening balances for this date.</p> : null}
      {!!day && total > 15 && <div className="flex items-center justify-end gap-2 text-xs">
        <Button size="sm" variant="secondary" disabled={page === 1 || loading} onClick={() => changePage(page - 1)}>Previous</Button>
        <span>{page} / {Math.ceil(total / 15)}</span>
        <Button size="sm" variant="secondary" disabled={page * 15 >= total || loading} onClick={() => changePage(page + 1)}>Next</Button>
      </div>}
    </section>
  );
}
