'use client';

import React, { useState } from 'react';
import {
  FaFileContract,
  FaMagnifyingGlass,
  FaLocationDot,
  FaCalendarDays,
  FaPaperPlane,
  FaIndianRupeeSign,
  FaCheck,
  FaClock,
  FaBoxesStacked
} from 'react-icons/fa6';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { vendorApi, type QuoteDetailedTerms } from '../../lib/api';

type QuoteLineForm = { id: string; description: string; quantity: string; unit: string; amount: string; substituteFor: string };
const emptyLine = (): QuoteLineForm => ({ id: crypto.randomUUID(), description: '', quantity: '', unit: '', amount: '', substituteFor: '' });
function moneyPaise(value: string): number | null {
  const text = value.trim();
  if (!/^\d{1,13}(?:\.\d{1,2})?$/.test(text)) return null;
  const [whole, fraction = ''] = text.split('.');
  const amount = Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
  return Number.isSafeInteger(amount) && amount <= 100_000_000_000_000 ? amount : null;
}

interface VendorBoqSectionProps {
  quotes: any[];
  onSubmitQuote: (quoteId: string, estimatedTotal: number, notes?: string, validForDays?: number, detailedTerms?: QuoteDetailedTerms) => Promise<void>;
  onRefresh: () => void;
}

export const VendorBoqSection: React.FC<VendorBoqSectionProps> = ({
  quotes,
  onSubmitQuote,
  onRefresh
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedQuote, setSelectedQuote] = useState<any | null>(null);
  const [quoteAmount, setQuoteAmount] = useState<number>(0);
  const [quoteNotes, setQuoteNotes] = useState('');
  const [validForDays, setValidForDays] = useState(7);
  const [quoteError, setQuoteError] = useState('');
  const [includeDetails, setIncludeDetails] = useState(false);
  const [lines, setLines] = useState<QuoteLineForm[]>([]);
  const [deliveryCharge, setDeliveryCharge] = useState('0');
  const [taxAmount, setTaxAmount] = useState('0');
  const [deliveryDays, setDeliveryDays] = useState('3');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [documentError, setDocumentError] = useState('');

  const safeQuotes = Array.isArray(quotes) ? quotes : [];
  const filteredQuotes = safeQuotes.filter((q) => {
    const titleMatch = (q.projectName || '').toLowerCase().includes(searchTerm.toLowerCase());
    const siteMatch = (q.deliveryPincode || '').toLowerCase().includes(searchTerm.toLowerCase());
    return titleMatch || siteMatch;
  });

  async function handleSubmit() {
    if (!selectedQuote || quoteAmount <= 0) return;
    let details: QuoteDetailedTerms | undefined;
    if (includeDetails) {
      const items: QuoteDetailedTerms['items'] = [];
      for (const line of lines) {
        const amount = moneyPaise(line.amount);
        const quantity = line.quantity.trim();
        if (!line.description.trim() || !line.unit.trim() || !/^\d{1,7}(?:\.\d{1,3})?$/.test(quantity) || Number(quantity) <= 0 || Number(quantity) > 1_000_000 || amount === null || amount <= 0) {
          setQuoteError('Enter a material, valid quantity, unit and amount for each item.');
          return;
        }
        items.push({ description: line.description.trim(), quantity, unit: line.unit.trim(), lineAmountPaise: amount,
          ...(line.substituteFor.trim() ? { substituteFor: line.substituteFor.trim() } : {}) });
      }
      const delivery = moneyPaise(deliveryCharge);
      const tax = moneyPaise(taxAmount);
      const days = Number(deliveryDays);
      if (!items.length || delivery === null || tax === null || !/^\d+$/.test(deliveryDays) || !Number.isInteger(days) || days < 1 || days > 365) {
        setQuoteError('Enter valid delivery charges, tax and delivery time. Use 0 where no charge applies.');
        return;
      }
      const total = items.reduce((sum, item) => sum + item.lineAmountPaise, 0) + delivery + tax;
      if (!Number.isSafeInteger(total) || total !== moneyPaise(String(quoteAmount))) {
        setQuoteError('Material amounts, delivery charge and tax must add up to the quoted total.');
        return;
      }
      details = { items, deliveryChargePaise: delivery, taxPaise: tax, deliveryDays: days };
    }
    try {
      setIsSubmitting(true);
      setQuoteError('');
      await onSubmitQuote(selectedQuote.id, quoteAmount, quoteNotes.trim(), validForDays, details);
      setSelectedQuote(null);
      setQuoteAmount(0);
      setQuoteNotes('');
      setValidForDays(7);
    } catch (error) {
      setQuoteError(error instanceof Error ? error.message : 'Could not submit your quote. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      {documentError && <p role="alert" className="rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{documentError}</p>}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-xs flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-3 rounded-xl bg-[#FFF7F2] text-[#FF6500]">
            <FaFileContract className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-medium text-slate-900">
              Material Quote Requests
            </h2>
            <p className="text-xs text-slate-500 font-medium">
              Review builder structural requisitions and submit competitive wholesale bids for site supply
            </p>
          </div>
        </div>

        <div className="w-full sm:w-64">
          <Input
            placeholder="Search project BOQs..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            leftIcon={<FaMagnifyingGlass className="h-4 w-4 text-slate-400" />}
          />
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {filteredQuotes.length === 0 ? (
          <div className="col-span-full py-16 text-center text-slate-400 bg-white rounded-2xl border border-slate-200/80">
            <FaFileContract className="h-10 w-10 mx-auto mb-2 text-slate-300" />
            <p className="text-sm font-medium">No material quote requests yet</p>
          </div>
        ) : (
          filteredQuotes.map((q) => {
            const isQuoted = q.status === 'quoted' || (q.estimatedTotal && q.estimatedTotal > 0);

            return (
              <div
                key={q.id || q.quoteId}
                className="p-5 rounded-2xl bg-white border border-slate-200/80 shadow-xs flex flex-col justify-between space-y-4 hover:shadow-md transition-all"
              >
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-slate-900">
                      Ref: {(q.id || q.quoteId || '').slice(0, 8).toUpperCase()}
                    </span>
                    <span
                      className={`text-xs font-medium px-2.5 py-0.5 rounded-lg ${
                        isQuoted
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-amber-100 text-amber-800'
                      }`}
                    >
                      {q.accepted ? 'Bid accepted' : isQuoted ? 'Quote submitted' : q.openForBids ? 'Pending response' : 'Closed'}
                    </span>
                  </div>

                  <div>
                    <h3 className="text-sm font-medium text-slate-900">
                      {q.projectName}
                    </h3>
                    <p className="text-xs text-slate-500 font-medium flex items-center gap-1.5 mt-1">
                      <FaLocationDot className="h-3 w-3 text-slate-400 shrink-0" />
                      <span>{q.deliveryPincode}</span>
                    </p>
                  </div>

                  <div className="p-3 rounded-xl bg-slate-50 text-xs space-y-1.5 border border-slate-100">
                    <div className="flex justify-between text-slate-600">
                      <span>Target Supply Slot:</span>
                      <span className="font-medium text-slate-900">
                        {q.targetDate || 'Not specified'}
                      </span>
                    </div>
                    <div className="flex justify-between text-slate-600">
                      <span>Contractor Requisition:</span>
                      <span className="font-medium text-slate-900">
                        {q.rawMaterialsText || 'See attached schedule'}
                      </span>
                    </div>

                    {isQuoted && (
                      <div className="flex justify-between pt-1 border-t border-slate-200 text-slate-600">
                        <span>Your quoted price:</span>
                        <span className="font-medium text-emerald-600">
                          ₹{(q.estimatedTotal || 0).toLocaleString('en-IN')}
                        </span>
                      </div>
                    )}
                    {isQuoted && <p className="text-slate-600">{q.validityStatus === 'unspecified' ? 'No validity period; submit an updated quote.' : q.validityStatus === 'expired' ? 'This quote has expired.' : q.validUntil ? `Valid until ${new Date(q.validUntil).toLocaleString('en-IN')}` : 'Validity unavailable.'}</p>}
                  </div>
                  {q.hasAttachment && <Button size="sm" variant="outline" onClick={() => {
                    setDocumentError('');
                    void vendorApi.downloadBoqAttachment(q.id).catch(error => setDocumentError(error.message));
                  }}>Download Material List</Button>}
                </div>

                <div className="pt-2 border-t border-slate-100 flex items-center justify-between">
                  <div className="text-[11px] text-slate-500 font-medium">
                    {isQuoted ? 'Waiting for Customer' : 'Quote Requested'}
                  </div>

                  <Button
                    variant={isQuoted ? 'secondary' : 'primary'}
                    size="sm"
                    disabled={!q.openForBids}
                    icon={<FaPaperPlane className="h-3 w-3" />}
                    iconPosition="left"
                    onClick={() => {
                      setSelectedQuote(q);
                      setQuoteAmount(q.estimatedTotal || 0);
                      setQuoteNotes(q.notes || '');
                      setValidForDays(7);
                      setQuoteError('');
                      const terms = q.detailedTerms as QuoteDetailedTerms | null;
                      setIncludeDetails(Boolean(terms));
                      setLines(terms ? terms.items.map(item => ({ id: crypto.randomUUID(), description: item.description,
                        quantity: item.quantity, unit: item.unit, amount: (item.lineAmountPaise / 100).toFixed(2), substituteFor: item.substituteFor || '' })) : [emptyLine()]);
                      setDeliveryCharge(terms ? (terms.deliveryChargePaise / 100).toFixed(2) : '0');
                      setTaxAmount(terms ? (terms.taxPaise / 100).toFixed(2) : '0');
                      setDeliveryDays(terms ? String(terms.deliveryDays) : '3');
                    }}
                    className="shrink-0"
                  >
                    {isQuoted ? 'Revise Bid' : 'Submit Wholesale Bid'}
                  </Button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {selectedQuote && (
        <Modal
          isOpen={!!selectedQuote}
          onClose={() => setSelectedQuote(null)}
          title={`Quote for ${selectedQuote.projectName || 'Project'}`}
          subtitle="Enter your total estimate, quote validity and delivery details"
          maxWidth="lg"
          footer={
            <div className="flex items-center justify-end gap-2 w-full">
              <Button variant="secondary" size="sm" onClick={() => setSelectedQuote(null)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                size="sm"
                loading={isSubmitting}
                disabled={quoteAmount <= 0}
                onClick={handleSubmit}
              >
                Send Commercial Bid
              </Button>
            </div>
          }
        >
          <div className="space-y-4 text-xs">
            {quoteError && <p role="alert" className="rounded-xl bg-rose-50 p-3 text-rose-700">{quoteError}</p>}
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200/80 space-y-1">
              <span className="font-medium text-slate-900">Delivery PIN code: </span>
              <p className="text-slate-600">{selectedQuote.deliveryPincode || 'Not provided'}</p>
            </div>

            <Input
              label="Wholesale Bid Amount (₹ Total Inc. Taxes)"
              type="number"
              placeholder="e.g., 285000"
              value={quoteAmount}
              onChange={(e) => setQuoteAmount(Number(e.target.value))}
              required
            />

            <Select label="Quote valid for" value={validForDays} onChange={value => setValidForDays(Number(value))}
              options={[1, 3, 7, 14, 30].map(days => ({ value: days, label: `${days} ${days === 1 ? 'day' : 'days'}` }))} />

            <div className="space-y-3 rounded-2xl border border-slate-700 bg-slate-900/30 p-4">
              <button type="button" aria-expanded={includeDetails} onClick={() => { setIncludeDetails(!includeDetails); if (!lines.length) setLines([emptyLine()]); }}
                className="flex w-full items-center justify-between gap-3 text-left text-sm font-medium text-slate-100">
                <span>Itemised quote details</span><span className="text-xs text-orange-300">{includeDetails ? 'Remove details' : 'Add details'}</span>
              </button>
              {includeDetails && <div className="space-y-4">
                <p className="text-slate-300">Enter each material's total price, delivery charge and tax. Together they must match the quoted total.</p>
                {lines.map((line, index) => <div key={line.id} className="space-y-3 rounded-xl bg-slate-800/60 p-3">
                  <div className="flex items-center justify-between gap-2"><span className="font-medium text-slate-100">Material {index + 1}</span>
                    {lines.length > 1 && <button type="button" onClick={() => setLines(current => current.filter(item => item.id !== line.id))} className="text-xs font-medium text-rose-300 hover:underline">Remove</button>}</div>
                  <Input label="Material name" value={line.description} maxLength={200} onChange={event => setLines(current => current.map(item => item.id === line.id ? { ...item, description: event.target.value } : item))} />
                  <div className="grid w-full grid-cols-1 gap-3 sm:grid-cols-3">
                    <Input label="Quantity" inputMode="decimal" value={line.quantity} onChange={event => setLines(current => current.map(item => item.id === line.id ? { ...item, quantity: event.target.value } : item))} />
                    <Input label="Unit" placeholder="e.g., bags" maxLength={30} value={line.unit} onChange={event => setLines(current => current.map(item => item.id === line.id ? { ...item, unit: event.target.value } : item))} />
                    <Input label="Total price (₹)" inputMode="decimal" value={line.amount} onChange={event => setLines(current => current.map(item => item.id === line.id ? { ...item, amount: event.target.value } : item))} />
                  </div>
                  <Input label="Alternative for (optional)" maxLength={200} value={line.substituteFor} onChange={event => setLines(current => current.map(item => item.id === line.id ? { ...item, substituteFor: event.target.value } : item))} />
                </div>)}
                {lines.length < 30 && <button type="button" onClick={() => setLines(current => [...current, emptyLine()])} className="font-medium text-orange-300 hover:underline">+ Add another material</button>}
                <div className="grid w-full grid-cols-1 gap-3 sm:grid-cols-3">
                  <Input label="Delivery charge (₹)" inputMode="decimal" value={deliveryCharge} onChange={event => setDeliveryCharge(event.target.value)} />
                  <Input label="Tax amount (₹)" inputMode="decimal" value={taxAmount} onChange={event => setTaxAmount(event.target.value)} />
                  <Input label="Delivery in days" inputMode="numeric" value={deliveryDays} onChange={event => setDeliveryDays(event.target.value)} />
                </div>
              </div>}
            </div>

            <Input
              label="Commercial Terms & Supply Logistics Notes"
              placeholder="e.g., Delivery charges and unloading details"
              value={quoteNotes}
              onChange={(e) => setQuoteNotes(e.target.value)}
            />
          </div>
        </Modal>
      )}
    </div>
  );
};
