'use client';

import React, { useState, useEffect } from 'react';
import { Select } from '../ui/Select';
import {
  FaTags,
  FaPlus,
  FaPen,
  FaTrash,
  FaCircleCheck,
  FaXmark,
  FaSpinner
} from 'react-icons/fa6';
import { adminApi, type Promotion } from '../../lib/api';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { DateTimePicker } from '../ui/DateTimePicker';

const initialForm = { id: '', productId: '', rate: '', quantity: '', expires: '' };

export function DealsSection({ initialSku }: { initialSku?: string }) {
  const [deals, setDeals] = useState<Promotion[]>([]);
  const [skus, setSkus] = useState<Awaited<ReturnType<typeof adminApi.getPromotionSkus>>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [removing, setRemoving] = useState<Promotion | null>(null);
  const [form, setForm] = useState(initialForm);
  const [submitting, setSubmitting] = useState(false);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const selected = skus.find(sku => sku.id === form.productId);

  useEffect(() => {
    let mounted = true;
    Promise.all([adminApi.getDeals(), adminApi.getPromotionSkus()])
      .then(([deals, skus]) => {
        if (mounted) {
          setDeals(deals);
          setSkus(skus);
          if (initialSku) {
            const sku = skus.find(product => product.id === initialSku);
            if (sku) {
              setForm({ ...initialForm, productId: sku.id, quantity: String(sku.moq) });
              setModalOpen(true);
            } else {
              setError('This Material SKU is unavailable for promotion.');
            }
          }
        }
      })
      .catch((error: Error) => { if (mounted) setError(error.message); })
      .finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [initialSku]);

  function openEditor(deal?: Promotion) {
    setError(null);
    const expires = deal?.expiresAt ? new Date(deal.expiresAt) : null;
    if (expires) expires.setMinutes(expires.getMinutes() - expires.getTimezoneOffset());
    setForm(deal ? {
      id: deal.id, productId: deal.productId ?? '', rate: String(deal.dealRate),
      quantity: deal.minQuantity ? String(deal.minQuantity) : '', expires: expires?.toISOString().slice(0, 16) ?? '',
    } : initialForm);
    setModalOpen(true);
  }

  async function updatePromotion(action: () => Promise<unknown>, message: string) {
    setError(null);
    setActionSuccess(null);
    setSubmitting(true);
    try {
      await action();
      setModalOpen(false);
      setRemoving(null);
      setActionSuccess(message);
      setDeals(await adminApi.getDeals());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update the promotion.');
    } finally {
      setSubmitting(false);
    }
  }

  const validForm = selected && Number(form.rate) > 0 && Number(form.rate) < selected.price
    && Number.isInteger(Number(form.quantity)) && Number(form.quantity) >= selected.moq
    && Number(form.quantity) <= 10000 && Number.isFinite(Date.parse(form.expires));

  function handleSubmit() {
    if (!validForm) return;
    if (Date.parse(form.expires) <= Date.now()) {
      setError('Choose an expiry in the future.');
      return;
    }
    void updatePromotion(() => adminApi.saveDeal({
      id: form.id || undefined, productId: form.productId, dealRate: Number(form.rate),
      minQuantity: Number(form.quantity), expiresAt: new Date(form.expires).toISOString(),
    }), form.id ? 'Promotion saved.' : 'Promotion published.');
  }

  return (
    <div className="space-y-3 sm:space-y-4">
      {actionSuccess && (
        <div className="p-3.5 bg-emerald-50 border border-emerald-200 rounded-2xl flex items-center gap-2.5 text-xs font-medium text-emerald-800">
          <FaCircleCheck className="h-4 w-4 text-emerald-600 shrink-0" />
          <span>{actionSuccess}</span>
        </div>
      )}

      {error && !modalOpen && !removing && (
        <div className="p-3.5 bg-rose-50 border border-rose-200 rounded-2xl flex items-center justify-between text-xs font-medium text-rose-800">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="text-rose-600 hover:text-rose-800">
            <FaXmark className="h-4 w-4" />
          </button>
        </div>
      )}

      <div className="p-4 bg-white rounded-2xl shadow-xs flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-medium text-slate-900">Promotions &amp; Flash Deals</h2>
          <p className="text-xs text-slate-500">Offer a discount on an approved material or review a store's proposal.</p>
        </div>
        <Button size="sm" variant="primary" icon={<FaPlus />} disabled={loading} onClick={() => openEditor()}>
          Create Promotion
        </Button>
      </div>

      {loading && <p className="text-xs text-slate-500 flex items-center gap-2"><FaSpinner className="animate-spin" /> Loading promotions…</p>}
      {!loading && deals.length === 0 && <p className="text-xs text-slate-500 flex items-center gap-2"><FaTags /> No promotions yet.</p>}

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5">
        {deals.map(deal => (
          <article key={deal.id} className="bg-white rounded-2xl shadow-xs p-4 flex flex-col gap-3">
            <div className="space-y-1">
              <p className="text-xs text-slate-600">
                {!deal.productId ? 'SKU link required' : deal.status === 'pending' ? 'Awaiting review'
                  : deal.status === 'rejected' ? 'Withdrawn' : deal.active ? 'Active' : 'Inactive'}
              </p>
              <h3 className="text-sm font-semibold text-slate-900">{deal.material}</h3>
              <p className="text-xs text-slate-500">{deal.brand}</p>
            </div>
            <div className="rounded-xl bg-slate-50 p-3 text-xs space-y-1 text-slate-600">
              <p><span className="font-semibold text-slate-900">₹{deal.dealRate.toLocaleString('en-IN')}</span> / {deal.unit}</p>
              <p>Minimum {deal.minOrder}</p>
              {deal.expiresAt && <p>Ends {new Date(deal.expiresAt).toLocaleString('en-IN')}</p>}
            </div>
            <div className="mt-auto flex flex-wrap items-center gap-2">
              {deal.productId && deal.status !== 'approved' && (
                <Button size="sm" variant="primary" disabled={submitting} icon={<FaCircleCheck />}
                  onClick={() => updatePromotion(() => adminApi.saveDeal({ id: deal.id, status: 'approved' }), 'Promotion approved.')}>
                  {deal.status === 'pending' ? 'Approve' : 'Publish'}
                </Button>
              )}
              {deal.productId && deal.status !== 'rejected' && (
                <Button size="sm" variant="ghost" disabled={submitting} icon={<FaXmark />}
                  onClick={() => updatePromotion(() => adminApi.saveDeal({ id: deal.id, status: 'rejected' }), 'Promotion withdrawn.')}>
                  {deal.status === 'pending' ? 'Reject' : 'Withdraw'}
                </Button>
              )}
              <Button size="sm" variant="outline" disabled={submitting} icon={<FaPen />} onClick={() => openEditor(deal)}>
                {deal.productId ? 'Edit' : 'Link SKU'}
              </Button>
              <Button size="sm" variant="ghost" disabled={submitting} icon={<FaTrash />} onClick={() => {
                setError(null);
                setRemoving(deal);
              }}>Delete</Button>
            </div>
          </article>
        ))}
      </div>

      <Modal isOpen={modalOpen} onClose={() => { setModalOpen(false); setError(null); }}
        title={form.id ? 'Edit Promotion' : 'Create Promotion'}
        footer={<Button variant="primary" size="sm" isLoading={submitting} disabled={!validForm || submitting} onClick={handleSubmit}>
          {form.id ? 'Save Changes' : 'Publish Promotion'}
        </Button>}>
        <div className="space-y-3 text-xs [&_label]:!text-[#e6f7ff]">
          <Select label="Material" variant="dark" value={form.productId} placeholder="Choose an approved material"
            options={skus.map(sku => ({ value: sku.id, label: sku.title, description: sku.merchantName }))}
            onChange={value => {
              const sku = skus.find(product => product.id === value);
              if (sku) setForm({ ...form, productId: sku.id, quantity: String(sku.moq), rate: '' });
            }} />
          {selected && <p className="text-[#e6f7ff]">Wholesale price ₹{selected.price.toLocaleString('en-IN')} / {selected.unit}</p>}
          {skus.length === 0 && <p className="text-[#e6f7ff]">Add an approved material before creating a deal.</p>}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Promotional rate (₹)" type="number" min="0.01" step="0.01" value={form.rate}
              onChange={e => setForm({ ...form, rate: e.target.value })} />
            <Input label="Minimum quantity" type="number" min={selected?.moq ?? 1} max={10000} value={form.quantity}
              onChange={e => setForm({ ...form, quantity: e.target.value })} />
          </div>
          <DateTimePicker label="Expires at (local time)" withTime value={form.expires}
            onChange={value => setForm({ ...form, expires: value })} />
          {error && <p role="alert" className="text-rose-200">{error}</p>}
        </div>
      </Modal>

      <Modal isOpen={removing !== null} onClose={() => { setRemoving(null); setError(null); }} title="Remove Promotion"
        footer={removing && <Button variant="primary" size="sm" isLoading={submitting} disabled={submitting}
          onClick={() => updatePromotion(() => adminApi.deleteDeal(removing.id), 'Promotion removed.')}>Delete Promotion</Button>}>
        <p className="text-sm text-[#e6f7ff]">Remove the promotion for {removing?.material}?</p>
        {error && <p role="alert" className="mt-2 text-xs text-rose-200">{error}</p>}
      </Modal>
    </div>
  );
}
