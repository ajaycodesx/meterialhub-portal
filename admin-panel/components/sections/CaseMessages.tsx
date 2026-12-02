'use client';

import React, { useEffect, useState } from 'react';
import { adminApi } from '../../lib/api';
import { Button } from '../ui/Button';

type Message = { id: string; sender: string; body: string; createdAt: string };

export function CaseMessages({ caseId }: { caseId: string }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [canReply, setCanReply] = useState(false);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [body, setBody] = useState('');
  const [pending, setPending] = useState<{ body: string; key: string } | null>(null);
  const [error, setError] = useState('');

  async function load(older = false) {
    setLoading(true); setError('');
    try {
      const result = await adminApi.getCaseMessages(caseId, older ? messages.length : 0);
      setMessages(previous => older ? [...previous, ...result.messages.filter(item => !previous.some(old => old.id === item.id))] : result.messages);
      setHasMore(result.hasMore); setCanReply(result.canReply);
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not load messages.'); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, [caseId]); // Case changes remount this panel.

  async function send() {
    if (busy || (!pending && !body.trim())) return;
    const submission = pending || { body: body.trim(), key: crypto.randomUUID() };
    setBusy(true); setPending(submission); setError('');
    try {
      await adminApi.sendCaseMessage(caseId, submission.body, submission.key);
      setPending(null); setBody('');
      await load();
    } catch (err) { setError(`${err instanceof Error ? err.message : 'Could not send.'} Retry the same message or refresh to check whether it was received.`); }
    finally { setBusy(false); }
  }

  return <section className="space-y-3 rounded-xl border border-slate-200 p-3 text-xs">
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-medium text-slate-900">Messages with buyer</h3><Button size="sm" variant="outline" disabled={loading || busy} onClick={() => void load()}>Refresh</Button></div>
    <p className="text-slate-600">Messages here are visible to the buyer. Resolution notes remain private.</p>
    {error && <p role="alert" className="text-rose-700">{error}</p>}
    {loading && !messages.length && <p role="status" className="text-slate-500">Loading messages…</p>}
    {!loading && !messages.length && <p className="text-slate-500">No messages yet.</p>}
    <ol className="grid gap-2">{messages.map(message => <li key={message.id} className="rounded-xl bg-slate-50 p-3 text-slate-700"><p className="font-medium">{message.sender} · {new Date(message.createdAt).toLocaleString()}</p><p className="whitespace-pre-wrap break-words">{message.body}</p></li>)}</ol>
    {hasMore && <Button size="sm" variant="outline" disabled={loading || busy} onClick={() => void load(true)}>Load older messages</Button>}
    {canReply && <div className="space-y-2"><label htmlFor={`case-message-${caseId}`} className="block font-medium text-slate-700">Reply to buyer</label><textarea id={`case-message-${caseId}`} value={body} maxLength={2000} rows={3} disabled={busy || !!pending} onChange={event => setBody(event.target.value)} className="w-full rounded-xl border border-slate-200 bg-white p-3 text-slate-900 focus:outline-none focus:ring-2 focus:ring-orange-300" /><Button size="sm" isLoading={busy} disabled={!pending && !body.trim()} onClick={send}>{pending ? 'Retry same message' : 'Send message'}</Button></div>}
    {!canReply && !loading && <p className="text-slate-500">This case is closed.</p>}
  </section>;
}
