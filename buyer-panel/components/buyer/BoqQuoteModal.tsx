'use client';

import React, { useEffect, useState } from 'react';
import {
  FaFileArrowUp,
  FaBuilding,
  FaLocationDot,
  FaBoxesStacked,
  FaPaperclip,
  FaCheck,
  FaTriangleExclamation
} from 'react-icons/fa6';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { buyerApi } from '../../lib/api';
import type { HardwareMerchant } from '../../types/buyer';

interface BoqQuoteModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
  initialMerchantId?: string;
  initialMaterials?: string;
}

export const BoqQuoteModal: React.FC<BoqQuoteModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
  initialMerchantId,
  initialMaterials,
}) => {
  const [projectName, setProjectName] = useState('');
  const [deliveryPincode, setDeliveryPincode] = useState('682030');
  const [siteAddress, setSiteAddress] = useState('');
  const [rawMaterialsText, setRawMaterialsText] = useState('');
  const [attachment, setAttachment] = useState<File>();
  const [suppliers, setSuppliers] = useState<HardwareMerchant[]>([]);
  const [merchantIds, setMerchantIds] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSuccess, setIsSuccess] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    setMerchantIds(initialMerchantId ? [initialMerchantId] : []);
    setRawMaterialsText(initialMaterials || '');
    setAttachment(undefined);
    setError(null);
    buyerApi.getCatalog().then(catalog => {
      if (active) setSuppliers(catalog.merchants.filter(merchant => merchant.verified));
    }).catch(() => { if (active) setError('Supplier list is unavailable. You can send the request to MaterialHub operations.'); });
    return () => { active = false; };
  }, [initialMaterials, initialMerchantId, isOpen]);

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf') || file.size === 0 || file.size > 10 * 1024 * 1024) {
      setError('Choose a PDF between 1 byte and 10 MB.');
      return;
    }
    setError(null);
    setAttachment(file);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectName.trim() || !siteAddress.trim() || !deliveryPincode.trim()) {
      setError('Please provide project name, site delivery address, and postal PIN code.');
      return;
    }
    if (!rawMaterialsText.trim() && !attachment) {
      setError('Please enter your material list or upload a document.');
      return;
    }

    try {
      setSubmitting(true);
      setError(null);
      await buyerApi.submitBoqQuote({
        projectName: projectName.trim(),
        deliveryPincode: deliveryPincode.trim(),
        siteAddress: siteAddress.trim(),
        rawMaterialsText: rawMaterialsText.trim(),
        merchantIds,
      }, attachment);
      setIsSuccess(true);
      setTimeout(() => {
        setIsSuccess(false);
        setProjectName('');
        setSiteAddress('');
        setRawMaterialsText('');
        setAttachment(undefined);
        onClose();
        if (onSuccess) onSuccess();
      }, 1500);
    } catch (err: any) {
      setError(err?.message || 'Could not submit your quote request.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      maxWidth="lg"
      title="Request a Material Quote"
      subtitle="Share your material list to request prices for your project"
      icon={<FaFileArrowUp className="h-5 w-5" />}
    >
      {isSuccess ? (
        <div className="py-8 text-center space-y-3">
          <div className="h-12 w-12 rounded-2xl bg-emerald-500 text-white flex items-center justify-center mx-auto shadow-xs">
            <FaCheck className="h-6 w-6" />
          </div>
          <h3 className="text-base font-medium text-slate-900">Quote Request Submitted</h3>
          <p className="text-xs font-medium text-slate-600 max-w-sm mx-auto">
            Your material list has been submitted. You can review your request in your account.
          </p>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4 pt-1">
          {error && (
            <div className="p-3 rounded-2xl bg-rose-50/80 flex items-start gap-2.5 text-xs font-medium text-rose-700">
              <FaTriangleExclamation className="h-4 w-4 shrink-0 mt-0.5 text-rose-500" />
              <span>{error}</span>
            </div>
          )}

          <div className="space-y-3">
            <Input
              label="Project or Site Name *"
              placeholder="e.g. Skyline Residency Phase 2"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              required
            />

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="sm:col-span-2">
                <Input
                  label="Delivery Site Address *"
                  placeholder="Plot/Survey number, Street, Landmark"
                  value={siteAddress}
                  onChange={(e) => setSiteAddress(e.target.value)}
                  required
                />
              </div>
              <div>
                <Input
                  label="PIN Code *"
                  placeholder="682030"
                  value={deliveryPincode}
                  onChange={(e) => setDeliveryPincode(e.target.value)}
                  required
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-medium text-slate-700 block">
                Bill of Quantities / Material Schedule
              </label>
              <textarea
                maxLength={1000}
                rows={4}
                value={rawMaterialsText}
                onChange={(e) => setRawMaterialsText(e.target.value)}
                placeholder="List required materials and quantities, e.g.:
- 500 Bags UltraTech OPC 53 Cement
- 12 MT Tata Tiscon 550D TMT Rebars (12mm, 16mm)
- 400 Mtr Astral CPVC 1 inch pipes
- 20 Buckets Asian Paints Apex Ultima White 20L"
                className="w-full text-xs font-medium text-slate-800 p-3 rounded-2xl border border-slate-200 bg-white focus:outline-hidden focus:border-[#FF6500] focus:ring-1 focus:ring-[#FF6500] placeholder:text-slate-400 resize-none transition-all"
              />
            </div>

            <div className="p-3.5 rounded-2xl bg-slate-800/70 border border-slate-700 space-y-2">
              <div className="grid w-full min-w-0 grid-cols-1 gap-2 sm:grid-cols-[auto_minmax(0,1fr)] sm:items-center">
                <div className="flex items-center gap-2">
                  <FaPaperclip className="h-3.5 w-3.5 text-slate-500" />
                  <span className="text-xs font-medium text-slate-200">Attach a PDF schedule</span>
                </div>
                {attachment && (
                  <span className="min-w-0 break-all text-[11px] font-medium text-emerald-600 sm:text-right">
                    {attachment.name}
                  </span>
                )}
              </div>
              <label className="w-full py-2 px-3 rounded-xl border border-dashed border-slate-500 hover:border-[#FF6500] bg-slate-900 text-xs font-medium text-slate-100 flex items-center justify-center gap-2 cursor-pointer transition-colors">
                <FaFileArrowUp className="h-3.5 w-3.5 text-[#FF6500]" />
                <span>{attachment ? 'Change attached file' : 'Select a PDF, up to 10 MB'}</span>
                <input
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={handleFileUpload}
                  className="hidden"
                  disabled={submitting}
                />
              </label>
            </div>
            <fieldset className="max-h-36 space-y-1 overflow-auto rounded-xl border border-slate-700 p-3 text-xs">
              <legend className="px-1 font-medium text-slate-200">Invite up to five verified suppliers</legend>
              {suppliers.map(supplier => <label className="flex items-center gap-2" key={supplier.id}>
                <input type="checkbox" checked={merchantIds.includes(supplier.id)}
                  disabled={submitting || (merchantIds.length >= 5 && !merchantIds.includes(supplier.id))}
                  onChange={event => setMerchantIds(ids => event.target.checked ? [...ids, supplier.id] : ids.filter(id => id !== supplier.id))} />
                {supplier.name}
              </label>)}
              {!merchantIds.length && <p className="text-slate-500">This request will go to MaterialHub operations.</p>}
            </fieldset>
          </div>

          <div className="flex items-center justify-end gap-2.5 pt-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onClose}
              disabled={submitting}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={submitting || isSuccess}
            >
              {submitting ? 'Submitting...' : 'Submit Quote Request'}
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
};

