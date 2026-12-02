'use client';

import React, { useState, useEffect } from 'react';
import {
  FaMagnifyingGlass,
  FaStore,
  FaCircleCheck,
  FaClock,
  FaTruckFast,
  FaBoxesStacked,
  FaIndianRupeeSign,
  FaEye,
  FaXmark,
  FaSpinner,
  FaRotate,
  FaFileLines,
  FaDownload,
  FaStar,
  FaLocationDot,
  FaPhone,
  FaEnvelope,
  FaBuildingColumns
} from 'react-icons/fa6';
import { adminApi, downloadOnboardingProof } from '../../lib/api';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select, SelectOption } from '../ui/Select';

const FILTER_OPTIONS: SelectOption[] = [
  { label: 'All Merchants', value: 'all' },
  { label: 'Verified & Approved Stores', value: 'verified' },
  { label: 'Pending KYC Review', value: 'pending' },
  { label: 'Online Stores', value: 'online' },
  { label: 'Offline Stores', value: 'offline' }
];

const DOCUMENT_LABELS: Record<string, string> = {
  storePhoto: 'Store / Yard Front Photo',
  gstCertificate: 'GST Registration Certificate',
  tradeLicense: 'Municipal Trade License',
  panCard: 'PAN Card Copy'
};

export const MerchantsSection: React.FC = () => {
  const [merchants, setMerchants] = useState<any[]>([]);
  const [totalCount, setTotalCount] = useState<number>(0);
  const [stats, setStats] = useState<{ total: number; verified: number; pending: number; online: number }>({
    total: 0,
    verified: 0,
    pending: 0,
    online: 0
  });
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [page, setPage] = useState<number>(1);
  const limit = 15;

  const [selectedMerchant, setSelectedMerchant] = useState<any | null>(null);
  const [detailModalOpen, setDetailModalOpen] = useState<boolean>(false);
  const [loadingDetail, setLoadingDetail] = useState<boolean>(false);
  const [downloadingProof, setDownloadingProof] = useState<string | null>(null);
  const [proofError, setProofError] = useState<string | null>(null);
  const [activeDossierTab, setActiveDossierTab] = useState<'profile' | 'catalog' | 'orders'>('profile');

  const [verifyModalOpen, setVerifyModalOpen] = useState<boolean>(false);
  const [merchantToVerify, setMerchantToVerify] = useState<any | null>(null);
  const [isVerifying, setIsVerifying] = useState<boolean>(true);
  const [verifyReason, setVerifyReason] = useState<string>('');
  const [submittingVerify, setSubmittingVerify] = useState<boolean>(false);

  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  async function fetchMerchants() {
    setLoading(true);
    setError(null);
    try {
      const res = await adminApi.getMerchants({
        status: statusFilter !== 'all' ? statusFilter : undefined,
        search: search.trim() || undefined,
        page,
        limit
      });
      setMerchants(res.merchants || []);
      setTotalCount(res.totalCount || 0);
      if (res.stats) {
        setStats(res.stats);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load merchants');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchMerchants();
  }, [statusFilter, page]);

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    setPage(1);
    fetchMerchants();
  }

  async function openDetail(merchantId: string) {
    setLoadingDetail(true);
    setProofError(null);
    setActiveDossierTab('profile');
    setDetailModalOpen(true);
    try {
      const detail = await adminApi.getMerchantDetail(merchantId);
      setSelectedMerchant(detail);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch merchant details');
      setDetailModalOpen(false);
    } finally {
      setLoadingDetail(false);
    }
  }

  async function downloadProof(merchantId: string, kind: string) {
    setDownloadingProof(kind);
    setProofError(null);
    try {
      await downloadOnboardingProof('merchants', merchantId, kind);
    } catch (err) {
      setProofError(err instanceof Error ? err.message : 'Could not download the document.');
    } finally {
      setDownloadingProof(null);
    }
  }

  function openVerifyModal(merchant: any, targetVerified: boolean) {
    setMerchantToVerify(merchant);
    setIsVerifying(targetVerified);
    setVerifyReason('');
    setVerifyModalOpen(true);
  }

  async function submitVerification() {
    if (!merchantToVerify) return;
    setSubmittingVerify(true);
    try {
      await adminApi.verifyMerchant(
        merchantToVerify.id,
        isVerifying,
        merchantToVerify.isOnline,
        verifyReason || (isVerifying ? 'GSTIN verification approved by admin' : 'Store suspended by operations')
      );
      setVerifyModalOpen(false);
      setActionSuccess(`Merchant ${merchantToVerify.name} ${isVerifying ? 'verified and approved' : 'suspended'}`);
      if (selectedMerchant && selectedMerchant.id === merchantToVerify.id) {
        setSelectedMerchant({ ...selectedMerchant, verified: isVerifying });
      }
      fetchMerchants();
      setTimeout(() => setActionSuccess(null), 4000);
    } catch (err: any) {
      setError(err.message || 'Failed to update merchant verification');
    } finally {
      setSubmittingVerify(false);
    }
  }

  async function toggleOnline(merchantId: string) {
    try {
      await adminApi.toggleMerchant({ merchantId, field: 'is_online' });
      if (selectedMerchant && selectedMerchant.id === merchantId) {
        setSelectedMerchant({ ...selectedMerchant, isOnline: !selectedMerchant.isOnline });
      }
      fetchMerchants();
    } catch (err: any) {
      setError(err.message || 'Failed to toggle merchant online status');
    }
  }

  const totalPages = Math.ceil(totalCount / limit) || 1;

  const proofKinds: string[] = selectedMerchant?.proofKinds || [];

  return (
    <div className="w-full space-y-4">
      {actionSuccess && (
        <div className="p-3.5 bg-emerald-50 border border-emerald-200 rounded-2xl flex items-center gap-2.5 text-xs font-medium text-emerald-800">
          <FaCircleCheck className="h-4 w-4 text-emerald-600 shrink-0" />
          <span>{actionSuccess}</span>
        </div>
      )}

      {error && (
        <div className="p-3.5 bg-rose-50 border border-rose-200 rounded-2xl flex items-center justify-between text-xs font-medium text-rose-800">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="text-rose-600 hover:text-rose-800">
            <FaXmark className="h-4 w-4" />
          </button>
        </div>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4">
        <div
          onClick={() => {
            setStatusFilter('all');
            setPage(1);
          }}
          className={`p-4 bg-white rounded-2xl border transition-all cursor-pointer ${
            statusFilter === 'all' ? 'border-[#FF6500] shadow-xs' : 'border-slate-200/80 hover:border-slate-300'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium text-slate-500 uppercase tracking-wider">All Merchants</span>
            <div className="h-8 w-8 rounded-xl bg-slate-100 flex items-center justify-center text-slate-700">
              <FaStore className="h-4 w-4" />
            </div>
          </div>
          <p className="text-2xl font-medium text-slate-900 mt-2">{stats.total}</p>
          <p className="text-[11px] font-medium text-slate-500 mt-0.5">Total registered stores</p>
        </div>

        <div
          onClick={() => {
            setStatusFilter('verified');
            setPage(1);
          }}
          className={`p-4 bg-white rounded-2xl border transition-all cursor-pointer ${
            statusFilter === 'verified' ? 'border-emerald-500 shadow-xs' : 'border-slate-200/80 hover:border-slate-300'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium text-emerald-700 uppercase tracking-wider">Approved Partners</span>
            <div className="h-8 w-8 rounded-xl bg-emerald-50 flex items-center justify-center text-emerald-600">
              <FaCircleCheck className="h-4 w-4" />
            </div>
          </div>
          <p className="text-2xl font-medium text-emerald-600 mt-2">{stats.verified}</p>
          <p className="text-[11px] font-medium text-slate-500 mt-0.5">Verified wholesale suppliers</p>
        </div>

        <div
          onClick={() => {
            setStatusFilter('pending');
            setPage(1);
          }}
          className={`p-4 bg-white rounded-2xl border transition-all cursor-pointer ${
            statusFilter === 'pending' ? 'border-amber-500 shadow-xs' : 'border-slate-200/80 hover:border-slate-300'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium text-amber-700 uppercase tracking-wider">Awaiting Review</span>
            <div className="h-8 w-8 rounded-xl bg-amber-50 flex items-center justify-center text-amber-600">
              <FaClock className="h-4 w-4" />
            </div>
          </div>
          <p className="text-2xl font-medium text-amber-600 mt-2">{stats.pending}</p>
          <p className="text-[11px] font-medium text-slate-500 mt-0.5">Pending KYC & GSTIN inspection</p>
        </div>

        <div
          onClick={() => {
            setStatusFilter('online');
            setPage(1);
          }}
          className={`p-4 bg-white rounded-2xl border transition-all cursor-pointer ${
            statusFilter === 'online' ? 'border-blue-500 shadow-xs' : 'border-slate-200/80 hover:border-slate-300'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium text-blue-700 uppercase tracking-wider">Online & Active</span>
            <div className="h-8 w-8 rounded-xl bg-blue-50 flex items-center justify-center text-blue-600">
              <FaTruckFast className="h-4 w-4" />
            </div>
          </div>
          <p className="text-2xl font-medium text-blue-600 mt-2">{stats.online}</p>
          <p className="text-[11px] font-medium text-slate-500 mt-0.5">Available for orders</p>
        </div>
      </div>

      <div className="p-4 bg-white rounded-2xl border border-slate-200/80 shadow-xs flex flex-col md:flex-row gap-3 items-center justify-between">
        <form onSubmit={handleSearch} className="w-full md:w-96 flex items-center gap-2">
          <Input
            placeholder="Search store, owner, GSTIN, PAN or phone..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            icon={<FaMagnifyingGlass />}
          />
          <Button type="submit" size="lg" variant="secondary">
            Search
          </Button>
        </form>

        <div className="flex items-center gap-2.5 w-full md:w-auto">
          <div className="w-full md:w-60">
            <Select
              options={FILTER_OPTIONS}
              value={statusFilter}
              onChange={(val) => {
                setStatusFilter(String(val));
                setPage(1);
              }}
              placeholder="Filter by status"
            />
          </div>
          <Button size="sm" variant="outline" onClick={fetchMerchants} icon={<FaRotate />}>
            Refresh
          </Button>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200/80 bg-slate-50/60 text-slate-500 font-medium uppercase tracking-wider text-[11px]">
                <th className="py-3.5 pl-4">Store & Proprietor</th>
                <th className="py-3.5">Specialization & Brands</th>
                <th className="py-3.5">Location & Contact</th>
                <th className="py-3.5">Tax & Legal Identifiers</th>
                <th className="py-3.5 text-right">Wallet Balance</th>
                <th className="py-3.5 text-center">Catalog SKUs</th>
                <th className="py-3.5 text-center">Status</th>
                <th className="py-3.5 text-center">Store Live</th>
                <th className="py-3.5 pr-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && merchants.length === 0 ? (
                <tr>
                  <td colSpan={9} className="py-12 text-center text-slate-400">
                    <FaSpinner className="h-5 w-5 animate-spin mx-auto mb-2 text-[#FF6500]" />
                    <p className="font-medium">Loading merchant directory...</p>
                  </td>
                </tr>
              ) : merchants.length === 0 ? (
                <tr>
                  <td colSpan={9} className="py-12 text-center text-slate-400">
                    No merchants found matching your filters.
                  </td>
                </tr>
              ) : (
                merchants.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-50/60 transition-colors">
                    <td className="py-3.5 pl-4">
                      <div className="flex items-center gap-2.5">
                        <div className="h-8 w-8 rounded-xl bg-orange-50 border border-orange-100 text-[#FF6500] flex items-center justify-center font-medium text-xs shrink-0">
                          {m.name.charAt(0).toUpperCase()}
                        </div>
                        <div>
                          <p className="font-medium text-slate-900">{m.name}</p>
                          <p className="text-[11px] text-slate-500">Proprietor: {m.ownerName}</p>
                        </div>
                      </div>
                    </td>
                    <td className="py-3.5">
                      <p className="font-medium text-slate-800">{m.mainCategory || 'Building Materials'}</p>
                      <p className="text-[11px] text-slate-500 truncate max-w-[150px]">
                        {Array.isArray(m.brands) && m.brands.length > 0 ? m.brands.join(', ') : 'All Major Brands'}
                      </p>
                    </td>
                    <td className="py-3.5">
                      <p className="font-medium text-slate-800">{m.phone}</p>
                      <p className="text-[11px] text-slate-500 truncate max-w-[160px]">
                        {m.address}{m.pincode ? `, ${m.pincode}` : ''}
                      </p>
                    </td>
                    <td className="py-3.5 font-mono text-[11px]">
                      <p className="font-medium text-slate-800">{m.gstin || 'No GSTIN'}</p>
                      <p className="text-slate-400">{m.panNumber ? `PAN: ${m.panNumber}` : 'PAN: Not submitted'}</p>
                    </td>
                    <td className="py-3.5 text-right font-medium text-slate-900">
                      INR {(m.walletBalance || 0).toLocaleString('en-IN')}
                    </td>
                    <td className="py-3.5 text-center font-medium text-slate-700">
                      {m.productsCount || 0}
                    </td>
                    <td className="py-3.5 text-center">
                      {m.verified ? (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600">
                          <FaCircleCheck className="h-3 w-3 text-emerald-600" />
                          <span>Approved</span>
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-600">
                          <FaClock className="h-3 w-3 text-amber-600" />
                          <span>Review Pending</span>
                        </span>
                      )}
                    </td>
                    <td className="py-3.5 text-center">
                      <button
                        onClick={() => toggleOnline(m.id)}
                        className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors cursor-pointer ${
                          m.isOnline
                            ? 'text-emerald-700 bg-white border-slate-200 hover:bg-slate-50'
                            : 'text-slate-600 bg-white border-slate-200 hover:bg-slate-50'
                        }`}
                      >
                        {m.isOnline ? 'Online' : 'Offline'}
                      </button>
                    </td>
                    <td className="py-3.5 pr-4 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => openDetail(m.id)}
                          icon={<FaEye />}
                        >
                          Dossier
                        </Button>
                        {m.verified ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            className="text-rose-600 hover:bg-rose-50"
                            onClick={() => openVerifyModal(m, false)}
                          >
                            Suspend
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            variant="primary"
                            onClick={() => openVerifyModal(m, true)}
                          >
                            Approve
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="p-3.5 border-t border-slate-200/80 bg-slate-50/40 flex items-center justify-between text-xs text-slate-500">
          <span>
            Showing {merchants.length} of {totalCount} merchants
          </span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              Previous
            </Button>
            <span className="font-medium text-slate-700">
              Page {page} of {totalPages}
            </span>
            <Button
              size="sm"
              variant="outline"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      </div>

      <Modal
        isOpen={detailModalOpen}
        onClose={() => setDetailModalOpen(false)}
        title={selectedMerchant ? selectedMerchant.name : 'Merchant Dossier'}
        subtitle="Complete verified partner profile, legal compliance credentials, and live store catalog"
        maxWidth="4xl"
      >
        {loadingDetail || !selectedMerchant ? (
          <div className="py-16 text-center text-slate-400">
            <FaSpinner className="h-6 w-6 animate-spin mx-auto mb-2 text-[#FF6500]" />
            <p className="font-medium">Loading merchant dossier...</p>
          </div>
        ) : (
          <div className="space-y-4 text-xs">
            <div className="p-4 bg-slate-900/90 rounded-2xl border border-slate-800 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="h-12 w-12 rounded-2xl bg-orange-500/20 border border-orange-500/30 text-[#FF6500] flex items-center justify-center font-medium text-lg">
                  {selectedMerchant.name.charAt(0).toUpperCase()}
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h4 className="text-base font-medium text-white">{selectedMerchant.name}</h4>
                    {selectedMerchant.verified ? (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 font-medium text-[11px]">
                        <FaCircleCheck className="h-3 w-3" /> Approved Partner
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg bg-amber-500/15 border border-amber-500/30 text-amber-400 font-medium text-[11px]">
                        <FaClock className="h-3 w-3" /> Awaiting Verification
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    Proprietor: <span className="text-slate-200 font-medium">{selectedMerchant.ownerName}</span> &middot; Specialization: <span className="text-[#FF6500] font-medium">{selectedMerchant.mainCategory || 'Building Materials'}</span>
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => toggleOnline(selectedMerchant.id)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition-colors cursor-pointer ${
                    selectedMerchant.isOnline
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40 hover:bg-emerald-500/25'
                      : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
                  }`}
                >
                  {selectedMerchant.isOnline ? 'Store Live: Online' : 'Store Offline'}
                </button>
                {selectedMerchant.verified ? (
                  <Button
                    size="sm"
                    variant="outline"
                    className="text-rose-400 border-rose-500/40 hover:bg-rose-500/10"
                    onClick={() => openVerifyModal(selectedMerchant, false)}
                  >
                    Suspend Store
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() => openVerifyModal(selectedMerchant, true)}
                  >
                    Approve Store
                  </Button>
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 bg-slate-900/60 rounded-xl border border-slate-800">
                <span className="text-[10px] font-medium text-[#e6f7ff] uppercase tracking-wider flex items-center gap-1.5">
                  <FaIndianRupeeSign className="h-3 w-3 text-emerald-400" /> Escrow Balance
                </span>
                <p className="text-base font-medium text-emerald-400 mt-1">
                  INR {(selectedMerchant.walletBalance || 0).toLocaleString('en-IN')}
                </p>
              </div>

              <div className="p-3 bg-slate-900/60 rounded-xl border border-slate-800">
                <span className="text-[10px] font-medium text-[#e6f7ff] uppercase tracking-wider flex items-center gap-1.5">
                  <FaBoxesStacked className="h-3 w-3 text-orange-400" /> Active Catalog
                </span>
                <p className="text-base font-medium text-white mt-1">
                  {selectedMerchant.products?.length || 0} Materials
                </p>
              </div>

              <div className="p-3 bg-slate-900/60 rounded-xl border border-slate-800">
                <span className="text-[10px] font-medium text-[#e6f7ff] uppercase tracking-wider flex items-center gap-1.5">
                  <FaTruckFast className="h-3 w-3 text-blue-400" /> Logistics Distance
                </span>
                <p className="text-base font-medium text-white mt-1">
                  {selectedMerchant.distanceKm ? `${selectedMerchant.distanceKm} KM` : 'Central Node'}
                </p>
              </div>

              <div className="p-3 bg-slate-900/60 rounded-xl border border-slate-800">
                <span className="text-[10px] font-medium text-[#e6f7ff] uppercase tracking-wider flex items-center gap-1.5">
                  <FaStar className="h-3 w-3 text-amber-400" /> Min Order Value
                </span>
                <p className="text-base font-medium text-white mt-1">
                  INR {(selectedMerchant.minOrderValue || 1000).toLocaleString('en-IN')}
                </p>
              </div>
            </div>

            <div className="flex border-b border-slate-800 gap-4">
              <button
                type="button"
                onClick={() => setActiveDossierTab('profile')}
                className={`pb-2 text-xs font-medium border-b-2 transition-colors cursor-pointer ${
                  activeDossierTab === 'profile'
                    ? 'border-[#FF6500] text-white'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                Business & Legal Dossier
              </button>
              <button
                type="button"
                onClick={() => setActiveDossierTab('catalog')}
                className={`pb-2 text-xs font-medium border-b-2 transition-colors cursor-pointer ${
                  activeDossierTab === 'catalog'
                    ? 'border-[#FF6500] text-white'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                Stock Catalog ({selectedMerchant.products?.length || 0})
              </button>
              <button
                type="button"
                onClick={() => setActiveDossierTab('orders')}
                className={`pb-2 text-xs font-medium border-b-2 transition-colors cursor-pointer ${
                  activeDossierTab === 'orders'
                    ? 'border-[#FF6500] text-white'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                Fulfillment History ({selectedMerchant.recentOrders?.length || 0})
              </button>
            </div>

            {activeDossierTab === 'profile' && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="p-4 bg-slate-900/60 rounded-2xl border border-slate-800 space-y-3">
                    <p className="text-[11px] font-medium text-[#e6f7ff] uppercase tracking-wider flex items-center gap-2">
                      <FaStore className="h-3.5 w-3.5 text-[#FF6500]" /> Yard Details & Contact
                    </p>
                    <div className="space-y-2 text-xs">
                      <div>
                        <span className="text-slate-400 block text-[11px]">Proprietor / Registered Representative</span>
                        <span className="text-white font-medium">{selectedMerchant.ownerName}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <div>
                          <span className="text-slate-400 block text-[11px]">Primary Phone</span>
                          <span className="text-white font-medium flex items-center gap-1.5 mt-0.5">
                            <FaPhone className="h-3 w-3 text-slate-400" /> {selectedMerchant.phone}
                          </span>
                        </div>
                        <div>
                          <span className="text-slate-400 block text-[11px]">Business Email</span>
                          <span className="text-white font-medium flex items-center gap-1.5 mt-0.5">
                            <FaEnvelope className="h-3 w-3 text-slate-400" /> {selectedMerchant.email || 'N/A'}
                          </span>
                        </div>
                      </div>
                      <div>
                        <span className="text-slate-400 block text-[11px]">Store Address</span>
                        <span className="text-white font-medium flex items-start gap-1.5 mt-0.5">
                          <FaLocationDot className="h-3.5 w-3.5 text-rose-400 shrink-0 mt-0.5" />
                          <span>{selectedMerchant.address}{selectedMerchant.pincode ? ` - Pincode ${selectedMerchant.pincode}` : ''}</span>
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400 block text-[11px]">Authorized Material Brands</span>
                        <span className="text-slate-300 font-medium">
                          {Array.isArray(selectedMerchant.brands) && selectedMerchant.brands.length > 0
                            ? selectedMerchant.brands.join(', ')
                            : 'All Leading Building Material Brands'}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="p-4 bg-slate-900/60 rounded-2xl border border-slate-800 space-y-3">
                    <p className="text-[11px] font-medium text-[#e6f7ff] uppercase tracking-wider flex items-center gap-2">
                      <FaBuildingColumns className="h-3.5 w-3.5 text-emerald-400" /> Tax & Banking Compliance
                    </p>
                    <div className="space-y-2 text-xs">
                      <div className="flex items-center justify-between">
                        <div>
                          <span className="text-slate-400 block text-[11px]">GSTIN Registration</span>
                          <span className="text-white font-mono font-medium">{selectedMerchant.gstin || 'Not Provided'}</span>
                        </div>
                        <div>
                          <span className="text-slate-400 block text-[11px]">Permanent Account Number (PAN)</span>
                          <span className="text-white font-mono font-medium">{selectedMerchant.panNumber || 'Not Provided'}</span>
                        </div>
                      </div>
                      <div>
                        <span className="text-slate-400 block text-[11px]">Municipal Trade License</span>
                        <span className="text-white font-medium">{selectedMerchant.tradeLicense || 'Not Provided'}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block text-[11px]">Bank Settlement Account</span>
                        <span className="text-white font-medium">{selectedMerchant.bankAccount || 'Bank details not linked'}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block text-[11px]">Onboarding Timestamp</span>
                        <span className="text-slate-300 font-medium">
                          {selectedMerchant.createdAt ? new Date(selectedMerchant.createdAt).toLocaleString('en-IN') : 'Standard Platform Partner'}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="p-4 bg-slate-900/60 rounded-2xl border border-slate-800 space-y-3">
                  <p className="text-[11px] font-medium text-[#e6f7ff] uppercase tracking-wider flex items-center gap-2">
                    <FaFileLines className="h-3.5 w-3.5 text-[#FF6500]" /> Verified Legal Proof Documents
                  </p>
                  {proofError && <p role="alert" className="text-xs text-rose-300">{proofError}</p>}
                  {proofKinds.length === 0 ? (
                    <p className="text-xs text-slate-400">No external verification documents uploaded for this store.</p>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
                      {proofKinds.map((kind) => (
                        <button
                          key={kind}
                          type="button"
                          disabled={downloadingProof !== null}
                          onClick={() => downloadProof(selectedMerchant.id, kind)}
                          className="p-3 rounded-xl bg-slate-800/80 hover:bg-slate-800 border border-slate-700 transition-colors flex items-center justify-between gap-2 group disabled:opacity-60"
                        >
                          <span className="flex items-center gap-2 min-w-0">
                            <FaFileLines className="h-4 w-4 text-[#FF6500] shrink-0" />
                            <span className="font-medium text-white truncate text-xs">{downloadingProof === kind ? 'Downloading…' : DOCUMENT_LABELS[kind] || kind}</span>
                          </span>
                          <FaDownload className="h-3 w-3 text-slate-400 group-hover:text-white shrink-0" />
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {activeDossierTab === 'catalog' && (
              <div className="border border-slate-800 rounded-2xl overflow-hidden">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-900 border-b border-slate-800 text-[#e6f7ff] text-[11px] uppercase tracking-wider">
                    <tr>
                      <th className="py-2.5 pl-3">Material Title</th>
                      <th className="py-2.5">Category</th>
                      <th className="py-2.5">Brand</th>
                      <th className="py-2.5 text-right">Wholesale Rate</th>
                      <th className="py-2.5 pr-3 text-right">In-Stock Qty</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {(!selectedMerchant.products || selectedMerchant.products.length === 0) ? (
                      <tr>
                        <td colSpan={5} className="py-8 text-center text-slate-400">
                          No material SKUs mapped to this store yet.
                        </td>
                      </tr>
                    ) : (
                      selectedMerchant.products.map((p: any) => (
                        <tr key={p.id} className="hover:bg-slate-850/50">
                          <td className="py-2.5 pl-3 font-medium text-white">{p.title}</td>
                          <td className="py-2.5 text-slate-300">{p.category}</td>
                          <td className="py-2.5 text-slate-300">{p.brand}</td>
                          <td className="py-2.5 text-right font-medium text-emerald-400">
                            INR {p.price} / {p.unit}
                          </td>
                          <td className="py-2.5 pr-3 text-right font-medium text-white">{p.stockQty}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {activeDossierTab === 'orders' && (
              <div className="border border-slate-800 rounded-2xl overflow-hidden">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-900 border-b border-slate-800 text-[#e6f7ff] text-[11px] uppercase tracking-wider">
                    <tr>
                      <th className="py-2.5 pl-3">Order Invoice</th>
                      <th className="py-2.5">Order Date</th>
                      <th className="py-2.5 text-center">Order Status</th>
                      <th className="py-2.5 pr-3 text-right">Invoice Value</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {(!selectedMerchant.recentOrders || selectedMerchant.recentOrders.length === 0) ? (
                      <tr>
                        <td colSpan={4} className="py-8 text-center text-slate-400">
                          No order fulfillment history recorded yet.
                        </td>
                      </tr>
                    ) : (
                      selectedMerchant.recentOrders.map((o: any) => (
                        <tr key={o.id} className="hover:bg-slate-850/50">
                          <td className="py-2.5 pl-3 font-mono font-medium text-white">{o.invoiceNumber || o.id}</td>
                          <td className="py-2.5 text-slate-300">
                            {o.createdAt ? new Date(o.createdAt).toLocaleDateString('en-IN') : 'Recent'}
                          </td>
                          <td className="py-2.5 text-center">
                            <span className="font-medium text-emerald-400 uppercase text-[10px] tracking-wider">
                              {o.status}
                            </span>
                          </td>
                          <td className="py-2.5 pr-3 text-right font-medium text-white">
                            INR {(o.grandTotal || 0).toLocaleString('en-IN')}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Modal>

      <Modal
        isOpen={verifyModalOpen}
        onClose={() => setVerifyModalOpen(false)}
        title={isVerifying ? 'Approve Merchant Store' : 'Suspend Merchant Account'}
        subtitle={`Administrative review for ${merchantToVerify?.name}`}
        maxWidth="md"
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button variant="outline" size="sm" onClick={() => setVerifyModalOpen(false)}>
              Cancel
            </Button>
            <Button
              variant={isVerifying ? 'primary' : 'danger'}
              size="sm"
              isLoading={submittingVerify}
              onClick={submitVerification}
            >
              {isVerifying ? 'Approve Store' : 'Suspend Store'}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <p className="text-xs text-slate-300">
            {isVerifying
              ? 'Approving this merchant grants access to direct fulfillment dispatch and wholesale order broadcasts.'
              : 'Suspending this store removes their materials from the active buyer catalog and pauses driver dispatch.'}
          </p>
          <Input
            label="Administrative Reason (Required for Audit Trail)"
            placeholder="e.g. GSTIN and physical yard inspected and verified"
            value={verifyReason}
            onChange={(e) => setVerifyReason(e.target.value)}
          />
        </div>
      </Modal>
    </div>
  );
};
