'use client';

import React, { useEffect, useState } from 'react';
import { FaCheck, FaTriangleExclamation, FaFlag } from 'react-icons/fa6';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';
import { Input } from '../ui/Input';
import { buyerApi, type DisputeOrderItem } from '../../lib/api';

interface OrderDisputeModalProps {
  isOpen: boolean;
  onClose: () => void;
  orderId: string;
  defaultIssueType?: string;
  onSuccess?: () => void;
}

const ISSUE_TYPES = [
  { value: 'damaged_material', label: 'Material arrived damaged' },
  { value: 'wrong_material', label: 'Wrong material delivered' },
  { value: 'short_quantity', label: 'Quantity is short' },
  { value: 'late_delivery', label: 'Delivery was late' },
  { value: 'other', label: 'Something else' },
];

const MIN_DESCRIPTION_LENGTH = 10;

export const OrderDisputeModal: React.FC<OrderDisputeModalProps> = ({ isOpen, onClose, orderId, onSuccess, defaultIssueType = ISSUE_TYPES[0].value }) => {
  const [issueType, setIssueType] = useState(defaultIssueType);
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSuccess, setIsSuccess] = useState(false);
  const [items, setItems] = useState<DisputeOrderItem[]>([]);
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [itemsError, setItemsError] = useState('');
  const [loadingItems, setLoadingItems] = useState(false);
  const requiresItems = ['damaged_material', 'wrong_material', 'short_quantity'].includes(issueType);

  useEffect(() => {
    if (!isOpen || !orderId || !requiresItems) return;
    let current = true;
    setItems([]);
    setItemsError('');
    setLoadingItems(true);
    buyerApi.getDisputeItems(orderId).then((lines) => {
      if (current) setItems(lines);
    }).catch((err: unknown) => {
      if (current) setItemsError(err instanceof Error ? err.message : 'Could not load order items.');
    }).finally(() => {
      if (current) setLoadingItems(false);
    });
    return () => { current = false; };
  }, [isOpen, orderId, requiresItems]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!orderId) return;
    if (description.trim().length < MIN_DESCRIPTION_LENGTH) {
      setError(`Please describe the problem in at least ${MIN_DESCRIPTION_LENGTH} characters.`);
      return;
    }

    const claimed = requiresItems ? items.flatMap((line) => {
      const quantity = Number(quantities[line.orderItemId] || 0);
      return quantity === 0 ? [] : [{ orderItemId: line.orderItemId, quantity }];
    }) : [];
    if (requiresItems && !claimed.length) {
      setError('Enter the affected quantity for at least one item.');
      return;
    }
    try {
      setSubmitting(true);
      setError(null);
      await buyerApi.raiseDispute(orderId, issueType, description.trim(), claimed);
      setIsSuccess(true);
      setTimeout(() => {
        setIsSuccess(false);
        setDescription('');
        setIssueType(defaultIssueType);
        setQuantities({});
        onClose();
        if (onSuccess) onSuccess();
      }, 1600);
    } catch (err: any) {
      setError(err?.message || 'Could not submit your report. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      maxWidth="md"
      title="Report a Problem"
      subtitle={`Order #${orderId}`}
      icon={<FaFlag className="h-5 w-5" />}
    >
      {isSuccess ? (
        <div className="py-6 text-center space-y-2.5">
          <div className="h-11 w-11 rounded-2xl bg-emerald-500 text-white flex items-center justify-center mx-auto shadow-xs">
            <FaCheck className="h-5 w-5" />
          </div>
          <h3 className="text-sm font-medium text-slate-900">Your report was submitted</h3>
          <p className="text-xs font-medium text-slate-600 max-w-xs mx-auto">
            Our team will review it and update you with the outcome.
          </p>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4 pt-1">
          {error && (
            <div role="alert" className="p-3 rounded-2xl bg-rose-50/80 flex items-start gap-2 text-xs font-medium text-rose-700">
              <FaTriangleExclamation className="h-4 w-4 shrink-0 mt-0.5 text-rose-500" />
              <span>{error}</span>
            </div>
          )}

          <Select
            label="What went wrong?"
            options={ISSUE_TYPES}
            value={issueType}
            onChange={(value) => setIssueType(String(value))}
          />

          {requiresItems && (
            <fieldset className="space-y-2">
              <legend className="text-xs font-medium text-slate-700">Affected materials</legend>
              {loadingItems && <p role="status" className="text-xs text-slate-500">Loading order items…</p>}
              {itemsError && <p role="alert" className="text-xs text-rose-700">{itemsError}</p>}
              {items.map((item) => (
                <div key={item.orderItemId} className="grid w-full min-w-0 grid-cols-1 items-center gap-2 rounded-xl bg-slate-800/70 p-3 text-xs text-slate-100 sm:grid-cols-[minmax(0,1fr)_8rem]">
                  <span className="min-w-0 break-words">{item.title} <span className="text-slate-400">({item.quantity} {item.unit})</span></span>
                  <Input aria-label={`Affected quantity for ${item.title}`} type="number" min={0} max={item.quantity} step={1}
                    value={quantities[item.orderItemId] ?? ''} placeholder="0"
                    onChange={(event) => setQuantities((values) => ({ ...values, [item.orderItemId]: event.target.value }))} />
                </div>
              ))}
            </fieldset>
          )}

          <div className="space-y-1">
            <label htmlFor="dispute-description" className="text-xs font-medium text-slate-700 block">
              Describe the problem
            </label>
            <textarea
              id="dispute-description"
              rows={4}
              maxLength={1000}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="What was affected, how much, and when you noticed it."
              className="w-full text-xs font-medium text-slate-800 p-3 rounded-2xl border border-slate-200 bg-white focus:outline-hidden focus:border-[#FF6500] focus:ring-1 focus:ring-[#FF6500] placeholder:text-slate-400 resize-none transition-all"
            />
          </div>

          <div className="flex items-center justify-end gap-2.5 pt-1">
            <Button type="button" variant="outline" size="sm" onClick={onClose} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" disabled={submitting}>
              {submitting ? 'Submitting...' : 'Submit Report'}
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
};
