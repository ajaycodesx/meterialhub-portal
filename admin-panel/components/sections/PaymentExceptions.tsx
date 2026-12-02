'use client';

import { useEffect, useState } from 'react';
import { adminApi, type PaymentExceptionKind, type PaymentExceptionRow } from '../../lib/api';
import { Button } from '../ui/Button';

const categories: { kind: PaymentExceptionKind; label: string }[] = [
  { kind: 'event', label: 'Gateway events' },
  { kind: 'setup', label: 'Order setup' },
  { kind: 'refund', label: 'Open refunds' },
];

const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const timestamp = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' });

export function PaymentExceptions({ onReconciled }: { onReconciled: () => void }) {
  const [kind, setKind] = useState<PaymentExceptionKind>('event');
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [items, setItems] = useState<PaymentExceptionRow[]>([]);
  const [count, setCount] = useState(0);
  const [gatewayConfigured, setGatewayConfigured] = useState(false);
  const [loading, setLoading] = useState(true);
  const [checking, setChecking] = useState<string | null>(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    adminApi.getPaymentExceptions(kind, page)
      .then((response) => {
        if (!active) return;
        setItems(response.items);
        setCount(response.totalCount);
        setGatewayConfigured(response.gatewayConfigured);
        if (page > 1 && !response.items.length) setPage(page - 1);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : 'Could not load payment exceptions.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [kind, page, refresh]);

  function changePage(nextPage: number) {
    setPage(nextPage);
    setLoading(true);
    setError('');
  }

  async function check(row: PaymentExceptionRow) {
    setChecking(row.id);
    setError('');
    setMessage('');
    try {
      const { result } = await adminApi.checkPaymentException(row.kind, row.id);
      if (result === 'check_failed') {
        setError('Could not verify this reference with Razorpay. The case is still open.');
      } else {
        setMessage(result === 'resolved' ? 'Provider records matched. The case is resolved.' : 'The case remains open after the provider check.');
      }
      setRefresh((version) => version + 1);
      if (result === 'resolved') onReconciled();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not check payment exception.');
    } finally {
      setChecking(null);
    }
  }

  return (
    <section aria-labelledby="payment-exceptions-title" className="rounded-2xl border border-slate-200 bg-white p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="payment-exceptions-title" className="text-sm font-semibold text-slate-900">Payment exceptions</h2>
        <div className="flex flex-wrap gap-1">
          {categories.map((category) => (
            <Button key={category.kind} size="sm" variant={kind === category.kind ? 'primary' : 'secondary'}
              disabled={!!checking} aria-pressed={kind === category.kind} onClick={() => {
                if (category.kind === kind) return;
                setKind(category.kind);
                changePage(1);
                setMessage('');
              }}>
              {category.label}
            </Button>
          ))}
        </div>
      </div>
      {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}
      {message && <p role="status" className="text-xs text-slate-600">{message}</p>}
      {loading ? (
        <p role="status" className="text-xs text-slate-600">Loading exceptions…</p>
      ) : items.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>{['Reference', 'Order', 'Amount', 'Status', 'Opened', 'Last checked', 'Action'].map((label) => (
                <th key={label} scope="col" className="p-2 whitespace-nowrap">{label}</th>
              ))}</tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {items.map((row) => (
                <tr key={row.id}>
                  <td className="p-2 whitespace-nowrap">{row.reference}{row.paymentId && <span className="block text-slate-500">{row.paymentId}</span>}</td>
                  <td className="p-2 whitespace-nowrap">{row.orderId ?? 'Unmatched'}</td>
                  <td className="p-2 whitespace-nowrap">{currency.format(row.amountPaise / 100)}</td>
                  <td className="p-2 capitalize">{row.status}</td>
                  <td className="p-2 whitespace-nowrap">{row.openedAt ? timestamp.format(new Date(row.openedAt)) : '—'}</td>
                  <td className="p-2 whitespace-nowrap">{row.checkedAt ? timestamp.format(new Date(row.checkedAt)) : '—'}</td>
                  <td className="p-2 whitespace-nowrap">
                    <Button size="sm" variant="secondary" disabled={!gatewayConfigured || !!checking} onClick={() => check(row)}>
                      {checking === row.id ? 'Checking…' : 'Check provider'}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!gatewayConfigured && <p className="p-2 text-xs text-slate-600">Provider checks require configured Razorpay credentials.</p>}
        </div>
      ) : !error && <p className="text-xs text-slate-600">No open exceptions in this queue.</p>}
      {count > 15 && <div className="flex items-center justify-end gap-2 text-xs">
        <Button size="sm" variant="secondary" disabled={page === 1 || loading || !!checking} onClick={() => changePage(page - 1)}>Previous</Button>
        <span>{page} / {Math.ceil(count / 15)}</span>
        <Button size="sm" variant="secondary" disabled={page * 15 >= count || loading || !!checking} onClick={() => changePage(page + 1)}>Next</Button>
      </div>}
    </section>
  );
}
