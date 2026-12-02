'use client';

import React, { useState } from 'react';
import {
  FaCoins,
  FaTag,
  FaPlus,
  FaArrowTrendUp,
  FaCalendarDays
} from 'react-icons/fa6';
import { vendorApi, type Promotion, type PromotionTerms } from '../../lib/api';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { DateTimePicker } from '../ui/DateTimePicker';
import { Select } from '../ui/Select';

interface VendorPricingSectionProps {
  commodityRates: any[];
  deals: Promotion[];
  onProposeDeal: (data: PromotionTerms) => Promise<void>;
}

export const VendorPricingSection: React.FC<VendorPricingSectionProps> = ({
  commodityRates,
  deals,
  onProposeDeal
}) => {
  const [showDealModal, setShowDealModal] = useState(false);
  const [skus, setSkus] = useState<Awaited<ReturnType<typeof vendorApi.getPromotionSkus>>>([]);
  const [form, setForm] = useState({ productId: '', rate: '', quantity: '', expires: '' });
  const [error, setError] = useState('');
  const [loadingSkus, setLoadingSkus] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const selected = skus.find(sku => sku.id === form.productId);

  async function openDealModal() {
    setShowDealModal(true);
    setError('');
    setForm({ productId: '', rate: '', quantity: '', expires: '' });
    setLoadingSkus(true);
    try {
      setSkus(await vendorApi.getPromotionSkus());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load material SKUs.');
    } finally {
      setLoadingSkus(false);
    }
  }

  const validForm = selected && Number(form.rate) > 0 && Number(form.rate) < selected.price
    && Number.isInteger(Number(form.quantity)) && Number(form.quantity) >= selected.moq
    && Number(form.quantity) <= 10000 && Number.isFinite(Date.parse(form.expires));

  async function handleDealSubmit() {
    if (!validForm) return;
    if (Date.parse(form.expires) <= Date.now()) {
      setError('Choose an expiry in the future.');
      return;
    }
    setError('');
    setIsSubmitting(true);
    try {
      await onProposeDeal({
        productId: form.productId, dealRate: Number(form.rate),
        minQuantity: Number(form.quantity), expiresAt: new Date(form.expires).toISOString(),
      });
      setShowDealModal(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not submit the promotion.');
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-medium text-slate-900">
              Regional Commodity Spot Rate Benchmarks
            </h2>
            <p className="text-xs text-slate-500 font-medium">
              Daily wholesale exchange indices for Kerala construction materials
            </p>
          </div>
          <span className="text-xs font-medium text-emerald-600 flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-xs bg-emerald-500 inline-block" />
            Live Central Feed
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {commodityRates.length === 0 ? (
            <div className="col-span-full py-8 text-center text-slate-400 bg-white rounded-2xl border border-slate-200/80">
              <FaCoins className="h-8 w-8 mx-auto mb-2 text-slate-300" />
              <p className="text-xs font-medium">Loading regional market spot indices...</p>
            </div>
          ) : (
            commodityRates.map((rate, idx) => (
              <div
                key={idx}
                className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-xs font-medium text-slate-500">
                      {rate.category?.toUpperCase() || 'MATERIAL'}
                    </span>
                    <span className="text-[11px] font-medium text-emerald-600 flex items-center gap-0.5">
                      <FaArrowTrendUp className="h-2.5 w-2.5" />
                      +{rate.changePercent || 0.8}%
                    </span>
                  </div>
                  <h3 className="text-sm font-medium text-slate-900 truncate">
                    {rate.material || rate.title}
                  </h3>
                </div>

                <div className="mt-3 pt-3 border-t border-slate-100 flex items-baseline justify-between">
                  <div>
                    <span className="text-lg font-medium text-slate-900">
                      ₹{(rate.rate || rate.currentPrice || 0).toLocaleString('en-IN')}
                    </span>
                    <span className="text-xs text-slate-500"> / {rate.unit || 'unit'}</span>
                  </div>
                  <span className="text-[11px] text-slate-400 font-medium">
                    {rate.region || 'Kochi Hub'}
                  </span>
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-medium text-slate-900">
              Store Promotions
            </h2>
            <p className="text-xs text-slate-500 font-medium">
              Propose a discount on an approved SKU from your store. An admin reviews it before publication.
            </p>
          </div>

          <Button
            variant="primary"
            size="md"
            icon={<FaPlus className="h-3.5 w-3.5" />}
            iconPosition="left"
            onClick={openDealModal}
            className="shrink-0"
          >
            Propose Deal
          </Button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {deals.length === 0 ? (
            <div className="col-span-full py-12 text-center text-slate-400 bg-white rounded-2xl border border-slate-200/80">
              <FaTag className="h-10 w-10 mx-auto mb-2 text-slate-300" />
              <p className="text-sm font-medium">No promotions for this store yet.</p>
            </div>
          ) : (
            deals.map((deal) => (
              <div
                key={deal.id}
                className="p-5 rounded-2xl bg-white border border-slate-200/80 shadow-xs flex flex-col justify-between space-y-4 hover:shadow-md transition-all"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-[#FF6500]">
                      {deal.discountPct}% Wholesale OFF
                    </span>
                    <span className="text-xs font-medium text-emerald-600">
                      {deal.status === 'pending' ? 'Awaiting review' : deal.status === 'rejected' ? 'Withdrawn' : deal.active ? 'Active' : 'Inactive'}
                    </span>
                  </div>

                  <h3 className="text-sm font-medium text-slate-900">
                    {deal.material}
                  </h3>

                  <div className="text-xs text-slate-500 flex items-center gap-1.5">
                    <span>Minimum {deal.minOrder}</span>
                  </div>
                </div>

                <div className="p-3 rounded-xl bg-slate-50 border border-slate-100 flex items-center justify-between text-xs">
                  <div>
                    <span className="text-slate-400 line-through mr-1.5">
                      ₹{deal.originalRate.toLocaleString('en-IN')}
                    </span>
                    <span className="font-medium text-slate-900 text-sm">
                      ₹{deal.dealRate.toLocaleString('en-IN')}
                    </span>
                  </div>
                  <div className="text-right text-[11px] text-slate-500 flex items-center gap-1">
                    <FaCalendarDays className="h-3 w-3 text-slate-400" />
                    <span>Valid: {deal.expiresAt ? new Date(deal.expiresAt).toLocaleString('en-IN') : '—'}</span>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {showDealModal && (
        <Modal
          isOpen={showDealModal}
          onClose={() => setShowDealModal(false)}
          title="Suggest a Material Deal"
          subtitle="Choose a material from your store inventory"
          maxWidth="md"
          footer={
            <div className="flex items-center justify-end gap-2 w-full">
              <Button variant="secondary" size="sm" onClick={() => setShowDealModal(false)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                size="sm"
                loading={isSubmitting}
                disabled={!validForm || loadingSkus || isSubmitting}
                onClick={handleDealSubmit}
              >
                Submit for Review
              </Button>
            </div>
          }
        >
          <div className="space-y-3 text-xs [&_label]:!text-[#e6f7ff]">
            <Select label="Material SKU" variant="dark" value={form.productId}
              disabled={loadingSkus}
              placeholder={loadingSkus ? 'Loading your SKUs…' : 'Choose an approved SKU'}
              options={skus.map(sku => ({ value: sku.id, label: sku.title }))}
              onChange={value => {
                const sku = skus.find(product => product.id === value);
                if (sku) setForm({ ...form, productId: sku.id, quantity: String(sku.moq), rate: '' });
              }} />
            {selected && <p className="text-[#e6f7ff]">Wholesale price ₹{selected.price.toLocaleString('en-IN')} / {selected.unit}</p>}
            {!loadingSkus && skus.length === 0 && <p className="text-[#e6f7ff]">An approved material is required.</p>}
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
      )}
    </div>
  );
};
