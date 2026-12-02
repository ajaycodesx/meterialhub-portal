'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { FaBell } from 'react-icons/fa6';
import { RequireBuyer } from '../../components/buyer/RequireBuyer';
import { buyerApi, type BuyerNotification } from '../../lib/api';

function NotificationList() {
  const [items, setItems] = useState<BuyerNotification[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [pending, setPending] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const result = await buyerApi.getNotifications();
      setItems(result.notifications);
      setHasMore(result.hasMore);
      setUnreadCount(result.unreadCount);
    } catch {
      setError('Could not load your updates. Please try again.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function loadMore() {
    setLoadingMore(true);
    setError('');
    try {
      const result = await buyerApi.getNotifications(items.length);
      setItems(current => {
        const existing = new Set(current.map(item => item.id));
        return [...current, ...result.notifications.filter(item => !existing.has(item.id))];
      });
      setHasMore(result.hasMore);
      setUnreadCount(result.unreadCount);
    } catch {
      setError('Could not load more updates. Please try again.');
    } finally {
      setLoadingMore(false);
    }
  }

  async function markRead(id: string) {
    setPending(id);
    setError('');
    try {
      await buyerApi.markNotificationRead(id);
      setItems(current => current.map(item => item.id === id ? { ...item, read: true } : item));
      setUnreadCount(current => Math.max(0, current - 1));
      window.dispatchEvent(new Event('buyer-notifications-changed'));
    } catch {
      setError('Could not update this notification. Please try again.');
    } finally {
      setPending(null);
    }
  }

  async function markAllRead() {
    setPending('all');
    setError('');
    try {
      await buyerApi.markAllNotificationsRead();
      await load();
      window.dispatchEvent(new Event('buyer-notifications-changed'));
    } catch {
      setError('Could not mark updates as read. Please try again.');
    } finally {
      setPending(null);
    }
  }

  return <section className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6 sm:py-12">
    <h1 className="text-2xl font-semibold text-slate-900">Notifications</h1>
    <p className="mt-1 text-sm text-slate-600">Updates about your orders and deliveries.</p>
    {unreadCount > 0 && <button type="button" onClick={() => void markAllRead()} disabled={pending !== null} className="mt-4 text-sm font-medium text-orange-700 hover:underline disabled:opacity-50">{pending === 'all' ? 'Saving…' : 'Mark all as read'}</button>}
    {error && <div role="alert" className="mt-5 rounded-xl bg-rose-50 p-4 text-sm text-rose-800">{error} <button type="button" onClick={() => void load()} className="ml-2 font-semibold underline">Try again</button></div>}
    {loading ? <p role="status" className="mt-6 text-sm text-slate-600">Loading updates…</p> : items.length === 0 && !error ?
      <div className="mt-6 rounded-2xl bg-white p-8 text-center text-slate-600 shadow-sm"><FaBell className="mx-auto mb-3 text-xl text-slate-400" /><p>No updates yet.</p></div> :
      <ul className="mt-6 space-y-3">{items.map(item => <li key={item.id} className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0"><h2 className="text-sm font-semibold text-slate-900">{item.title}{!item.read && <span className="ml-2 rounded-full bg-orange-50 px-2 py-0.5 text-xs font-medium text-orange-700">New</span>}</h2>
            <p className="mt-1 text-sm text-slate-600">{item.message}</p>
            <p className="mt-2 text-xs text-slate-500">Order #{item.orderId.slice(-8).toUpperCase()} <span aria-hidden="true">·</span> <time dateTime={item.createdAt}>{new Date(item.createdAt).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}</time></p></div>
          <div className="flex items-center gap-4 text-sm"><Link href={`/tracking?orderId=${encodeURIComponent(item.orderId)}`} className="font-medium text-orange-700 hover:underline">View order</Link>
            {!item.read && <button type="button" disabled={pending !== null} onClick={() => void markRead(item.id)} className="font-medium text-slate-600 hover:underline disabled:opacity-50">{pending === item.id ? 'Saving…' : 'Mark as read'}</button>}</div>
        </div>
      </li>)}</ul>}
    {!loading && hasMore && <button type="button" onClick={() => void loadMore()} disabled={loadingMore} className="mt-5 rounded-xl bg-slate-100 px-4 py-3 text-sm font-medium text-slate-700 hover:bg-slate-200 disabled:opacity-50">{loadingMore ? 'Loading…' : 'Load more'}</button>}
  </section>;
}

export default function NotificationsPage() {
  return <RequireBuyer description="Sign in to see updates about your orders."><NotificationList /></RequireBuyer>;
}
