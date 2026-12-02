'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  FaHelmetSafety,
  FaPhone,
  FaEnvelope,
  FaLocationDot,
  FaPenToSquare,
  FaBuilding,
  FaFileInvoiceDollar,
  FaLandmark,
  FaHeart,
  FaGear,
  FaTruckFast,
  FaShieldHalved,
  FaCircleCheck,
  FaHeadset,
  FaCheck,
  FaChevronRight,
  FaPlus,
  FaFileLines,
  FaBolt,
  FaCompass,
  FaCalculator,
  FaFileArrowUp,
  FaChartColumn,
  FaCartShopping,
  FaIndianRupeeSign,
  FaWhatsapp,
  FaArrowRight,
  FaUser,
  FaClock,
  FaStore,
  FaRightFromBracket,
  FaGlobe,
  FaStar,
  FaXmark,
  FaBoxesStacked,
  FaRotateLeft
} from 'react-icons/fa6';
import { UserProfile, LocationState, HardwareMerchant, SavedSite } from '../../types/buyer';
import { buyerApi, authApi, apiClient } from '../../lib/api';
import { Button } from '../ui/Button';
import { NoData } from '../common/NoData';
import { Input } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { PageBanner } from './PageBanner';
import { BoqQuoteModal } from './BoqQuoteModal';
import { OrderRatingModal } from './OrderRatingModal';
import { OrderDisputeModal } from './OrderDisputeModal';
import { BuyerBillingSettings } from './BuyerBillingSettings';

interface ProfileSitesPageProps {
  user: UserProfile;
  location: LocationState;
  onUserChange: (user: UserProfile) => void;
  onSelectSite: (site: SavedSite) => void;
  onOpenLanguageModal: () => void;
  onLogout: () => void;
  onOpenStore: (merchant: HardwareMerchant) => void;
}

export const ProfileSitesPage: React.FC<ProfileSitesPageProps> = ({
  user,
  location,
  onUserChange,
  onSelectSite,
  onOpenLanguageModal,
  onLogout,
  onOpenStore
}) => {
  const router = useRouter();
  const [suppliers, setSuppliers] = useState<HardwareMerchant[]>([]);

  useEffect(() => {
    buyerApi
      .getHome()
      .then((data: any) => setSuppliers((data?.nearbyMerchants ?? []).slice(0, 3)))
      .catch(() => setSuppliers([]));
  }, []);

  const [isEditingUser, setIsEditingUser] = useState(false);
  const [userName, setUserName] = useState(user.name || '');
  const [profileError, setProfileError] = useState('');
  const [savingProfile, setSavingProfile] = useState(false);
  const [siteDraft, setSiteDraft] = useState<SavedSite | null>(null);
  const [removingSite, setRemovingSite] = useState<SavedSite | null>(null);
  const [siteError, setSiteError] = useState('');
  const [savingSite, setSavingSite] = useState(false);
  const [activeTab, setActiveTab] = useState<'sites' | 'orders' | 'boq' | 'payments' | 'wishlist' | 'settings'>('sites');
  const [isBoqModalOpen, setIsBoqModalOpen] = useState(false);
  const [ratingOrderId, setRatingOrderId] = useState<string | null>(null);
  const [disputeOrderId, setDisputeOrderId] = useState<string | null>(null);
  const [cancellingOrderId, setCancellingOrderId] = useState<string | null>(null);
  const [boqQuotes, setBoqQuotes] = useState<any[]>([]);
  const [boqError, setBoqError] = useState('');
  const [acceptingBid, setAcceptingBid] = useState<string | null>(null);

  async function handleSaveUser() {
    setSavingProfile(true);
    setProfileError('');
    try {
      const profile = await authApi.updateName(userName);
      onUserChange({ ...user, name: profile.name });
      setIsEditingUser(false);
    } catch (error) {
      setProfileError(error instanceof Error ? error.message : 'Could not save your profile.');
    } finally {
      setSavingProfile(false);
    }
  }

  async function saveSite() {
    if (!siteDraft || savingSite) return;
    const { id, ...details } = siteDraft;
    setSavingSite(true);
    setSiteError('');
    try {
      const profile = await authApi.saveSite(details, id || undefined);
      onUserChange({ ...user, savedAddresses: profile.saved_addresses });
      setSiteDraft(null);
    } catch (error) {
      setSiteError(error instanceof Error ? error.message : 'Could not save this site.');
    } finally {
      setSavingSite(false);
    }
  }

  async function deleteSite() {
    if (!removingSite || savingSite) return;
    setSavingSite(true);
    setSiteError('');
    try {
      const profile = await authApi.deleteSite(removingSite.id);
      onUserChange({ ...user, savedAddresses: profile.saved_addresses });
      setRemovingSite(null);
    } catch (error) {
      setSiteError(error instanceof Error ? error.message : 'Could not delete this site.');
    } finally {
      setSavingSite(false);
    }
  }

  const STATUS_COLORS: Record<string, string> = {
    delivered: 'text-emerald-600 font-medium',
    out_for_delivery: 'text-blue-600 font-medium',
    packing: 'text-[#FF6500] font-medium',
    confirmed: 'text-slate-700 font-medium',
    pending: 'text-slate-700 font-medium',
    cancelled: 'text-rose-600 font-medium',
    refunded: 'text-rose-600 font-medium',
  };
  const [recentOrders, setRecentOrders] = useState<any[]>([]);

  const totalProcurement = recentOrders.reduce((sum, ord) => {
    const raw = typeof ord.amount === 'string' ? ord.amount.replace(/[^0-9.]/g, '') : ord.amount;
    return sum + (parseFloat(raw) || 0);
  }, 0);

  const loadOrders = () => {
    if (!apiClient.getToken()) return;
    buyerApi
      .getOrders()
      .then((data: any) =>
        setRecentOrders(
          (data?.orders ?? []).map((o: any) => ({
            id: o.invoiceNumber || o.orderId,
            rawId: o.orderId,
            rawStatus: o.status,
            date: o.createdAt ? new Date(o.createdAt).toLocaleDateString('en-IN') : 'No data',
            items: o.totalWeightKg ? `${o.totalWeightKg} kg` : 'No data',
            amount: o.grandTotal != null ? `₹${Number(o.grandTotal).toLocaleString('en-IN')}` : 'No data',
            status: String(o.status).replace(/_/g, ' '),
            statusColor: STATUS_COLORS[o.status] ?? 'text-slate-600 font-medium',
          }))
        )
      )
      .catch(() => setRecentOrders([]));
  };

  const loadBoqQuotes = async () => {
    if (!apiClient.getToken()) return;
    await buyerApi
      .getBoqQuotes()
      .then((data: any) => setBoqQuotes(data?.quotes ?? []))
      .catch(() => setBoqQuotes([]));
  };

  async function acceptBid(quoteId: string, bidId: string) {
    if (acceptingBid) return;
    setAcceptingBid(bidId);
    setBoqError('');
    try {
      await buyerApi.acceptBoqBid(quoteId, bidId);
      await loadBoqQuotes();
    } catch (error) {
      setBoqError(error instanceof Error ? error.message : 'Could not accept this bid.');
    } finally {
      setAcceptingBid(null);
    }
  }

  useEffect(() => {
    loadOrders();
    loadBoqQuotes();
  }, [user.isLoggedIn]);

  const handleCancelOrder = async (orderId: string) => {
    if (!confirm('Are you sure you want to cancel this order? Inventory will be released back to the store.')) {
      return;
    }
    try {
      setCancellingOrderId(orderId);
      await buyerApi.cancelOrder(orderId, 'Contractor cancelled through portal');
      loadOrders();
    } catch (err: any) {
      alert(err?.message || 'Failed to cancel order.');
    } finally {
      setCancellingOrderId(null);
    }
  };

  return (
    <div className="flex-1 bg-transparent">
      <PageBanner
        backHref="/"
        backTitle="Back to Dashboard"
        breadcrumbs={[
          { label: 'Buyer Account', href: '/' },
          { label: 'Profile & Sites Management' }
        ]}
        badge={
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-600">
            <FaShieldHalved className="h-3.5 w-3.5 text-emerald-600" />
            <span>Buyer account</span>
          </span>
        }
        icon={
          <div className="relative shrink-0">
            <div className="h-11 w-11 sm:h-12 sm:w-12 rounded-2xl bg-[#FF6500] text-white font-medium text-lg sm:text-xl flex items-center justify-center shadow-xs">
              {user.name.charAt(0)}
            </div>
            <div className="absolute -bottom-1 -right-1 h-4 w-4 rounded-md bg-emerald-500 text-white flex items-center justify-center shadow-2xs">
              <FaCheck className="h-2 w-2 stroke-[2]" />
            </div>
          </div>
        }
        title={user.name}
        subtitle={
          <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2">
            <span>Civil Contractor</span>
            <span className="h-2.5 w-px bg-slate-300 inline-block" />
            <span>GSTIN: <strong className="font-mono text-slate-800 font-medium">{user.gstin || 'Not provided'}</strong></span>
            <span className="h-2.5 w-px bg-slate-300 inline-block" />
            <span className="flex items-center gap-1">
              <FaPhone className="h-3 w-3 text-[#FF6500]" />
              {user.phone}
            </span>
            <span className="h-2.5 w-px bg-slate-300 inline-block" />
            <span className="flex items-center gap-1">
              <FaEnvelope className="h-3 w-3 text-slate-400" />
              {user.email}
            </span>
            <span className="h-2.5 w-px bg-slate-300 inline-block" />
            <span className="flex items-center gap-1">
              <FaLocationDot className="h-3 w-3 text-[#FF6500]" />
              Primary Zone: <strong className="text-slate-800 font-medium">No data</strong>
            </span>
          </div>
        }
        rightContent={
          <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2.5">
            <div className="flex items-center gap-2 bg-white px-3.5 py-2 rounded-2xl shadow-xs text-xs font-medium text-slate-700">
              <FaIndianRupeeSign className="h-3.5 w-3.5 text-amber-500" />
              <span>Total spent: <strong className="text-slate-900 font-medium">₹{totalProcurement > 0 ? totalProcurement.toLocaleString('en-IN') : '0'}</strong></span>
            </div>
            <div className="flex items-center gap-2 bg-white px-3.5 py-2 rounded-2xl shadow-xs text-xs font-medium text-slate-700">
              <FaBuilding className="h-3.5 w-3.5 text-[#FF6500]" />
              <span>Active Sites: <strong className="text-emerald-600 font-medium">{user.savedAddresses?.length || 0} Pinned</strong></span>
            </div>
            <div className="flex items-center gap-2 bg-white px-3.5 py-2 rounded-2xl shadow-xs text-xs font-medium text-slate-700">
              <FaCartShopping className="h-3.5 w-3.5 text-blue-500" />
              <span>Orders: <strong className="text-slate-900 font-medium">{recentOrders.length} Placed</strong></span>
            </div>
            <button
              onClick={() => { setUserName(user.name); setProfileError(''); setIsEditingUser(!isEditingUser); }}
              className="px-3.5 py-2 rounded-xl bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 hover:text-[#FF6500] shadow-xs flex items-center gap-1.5 transition-all cursor-pointer"
            >
              <FaPenToSquare className="h-3 w-3 text-[#FF6500]" />
              <span>Edit Profile</span>
            </button>
          </div>
        }
      />

      <section className="pt-4 sm:pt-6 pb-12 sm:pb-16 gsap-reveal-section">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-3 sm:space-y-4">

            {isEditingUser && (
              <div className="mt-4 p-5 sm:p-6 rounded-2xl bg-white shadow-xs border border-slate-100 space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-medium text-slate-900">Update Contractor Account Details</h3>
                  <button onClick={() => setIsEditingUser(false)} className="text-slate-400 hover:text-slate-700 cursor-pointer">
                    <FaXmark className="h-4 w-4" />
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <Input
                    label="Full Name"
                    value={userName}
                    onChange={(e) => setUserName(e.target.value)}
                  />
                  <Input
                    label="Phone Number"
                    value={user.phone}
                    readOnly
                  />
                  <Input
                    label="Email Address"
                    value={user.email}
                    readOnly
                  />
                </div>
                {profileError && <p role="alert" className="text-sm text-rose-700">{profileError}</p>}
                <div className="flex justify-end gap-2 pt-1">
                  <Button variant="primary" size="sm" onClick={handleSaveUser} isLoading={savingProfile} disabled={!userName.trim()}>
                    Save Changes
                  </Button>
                </div>
              </div>
            )}

          <div className="bg-white rounded-2xl p-1.5 shadow-xs flex items-center gap-1.5 w-full overflow-x-auto no-scrollbar scrollbar-none">
            <button
              onClick={() => setActiveTab('sites')}
              className={`flex-1 min-w-[160px] md:min-w-0 justify-center px-3 sm:px-4 py-2.5 rounded-xl text-xs sm:text-sm font-medium flex items-center gap-2 whitespace-nowrap transition-all cursor-pointer text-center ${
                activeTab === 'sites'
                  ? 'bg-[#0F172A] text-white shadow-xs'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
              }`}
            >
              <FaBuilding className={`h-3.5 w-3.5 ${activeTab === 'sites' ? 'text-[#FF6500]' : 'text-slate-500'}`} />
              <span>Construction Sites</span>
            </button>

            <button
              onClick={() => setActiveTab('orders')}
              className={`flex-1 min-w-[160px] md:min-w-0 justify-center px-3 sm:px-4 py-2.5 rounded-xl text-xs sm:text-sm font-medium flex items-center gap-2 whitespace-nowrap transition-all cursor-pointer text-center ${
                activeTab === 'orders'
                  ? 'bg-[#0F172A] text-white shadow-xs'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
              }`}
            >
              <FaFileLines className={`h-3.5 w-3.5 ${activeTab === 'orders' ? 'text-[#FF6500]' : 'text-slate-500'}`} />
              <span>Order History</span>
            </button>

            <button
              onClick={() => setActiveTab('boq')}
              className={`flex-1 min-w-[160px] md:min-w-0 justify-center px-3 sm:px-4 py-2.5 rounded-xl text-xs sm:text-sm font-medium flex items-center gap-2 whitespace-nowrap transition-all cursor-pointer text-center ${
                activeTab === 'boq'
                  ? 'bg-[#0F172A] text-white shadow-xs'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
              }`}
            >
              <FaFileArrowUp className={`h-3.5 w-3.5 ${activeTab === 'boq' ? 'text-[#FF6500]' : 'text-slate-500'}`} />
              <span>Material Quotes ({boqQuotes.length})</span>
            </button>

            <button
              onClick={() => setActiveTab('payments')}
              className={`flex-1 min-w-[160px] md:min-w-0 justify-center px-3 sm:px-4 py-2.5 rounded-xl text-xs sm:text-sm font-medium flex items-center gap-2 whitespace-nowrap transition-all cursor-pointer text-center ${
                activeTab === 'payments'
                  ? 'bg-[#0F172A] text-white shadow-xs'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
              }`}
            >
              <FaLandmark className={`h-3.5 w-3.5 ${activeTab === 'payments' ? 'text-[#FF6500]' : 'text-slate-500'}`} />
              <span>B2B Banking &amp; Refunds</span>
            </button>

            <button
              onClick={() => setActiveTab('wishlist')}
              className={`flex-1 min-w-[160px] md:min-w-0 justify-center px-3 sm:px-4 py-2.5 rounded-xl text-xs sm:text-sm font-medium flex items-center gap-2 whitespace-nowrap transition-all cursor-pointer text-center ${
                activeTab === 'wishlist'
                  ? 'bg-[#0F172A] text-white shadow-xs'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
              }`}
            >
              <FaHeart className={`h-3.5 w-3.5 ${activeTab === 'wishlist' ? 'text-red-500' : 'text-slate-500'}`} />
              <span>Favorite Merchants</span>
            </button>

            <button
              onClick={() => setActiveTab('settings')}
              className={`flex-1 min-w-[160px] md:min-w-0 justify-center px-3 sm:px-4 py-2.5 rounded-xl text-xs sm:text-sm font-medium flex items-center gap-2 whitespace-nowrap transition-all cursor-pointer text-center ${
                activeTab === 'settings'
                  ? 'bg-[#0F172A] text-white shadow-xs'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
              }`}
            >
              <FaGear className={`h-3.5 w-3.5 ${activeTab === 'settings' ? 'text-slate-200' : 'text-slate-500'}`} />
              <span>Security &amp; Preferences</span>
            </button>
          </div>

          {activeTab === 'sites' && (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
              
              <div className="lg:col-span-8 space-y-3 sm:space-y-4">
                
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-2xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
                      <FaHelmetSafety className="h-5 w-5" />
                    </div>
                    <div>
                      <h2 className="text-lg sm:text-xl font-medium text-slate-900 tracking-tight leading-snug">
                        My Construction Sites
                      </h2>
                      <p className="text-xs text-slate-500 font-normal mt-0.5">
                        Manage your saved sites, deliveries and orders.
                      </p>
                    </div>
                  </div>

                    <button
                      type="button"
                      onClick={() => { setSiteError(''); setSiteDraft({ id: '', label: '', address: '', pincode: '' }); }}
                      className="px-4 py-2 rounded-2xl bg-[#FF6500] hover:bg-[#E05800] text-white font-medium text-xs flex items-center gap-1.5 transition-all cursor-pointer shadow-xs shrink-0"
                    >
                      <FaPlus className="h-3 w-3" />
                      <span>Add New Construction Site</span>
                    </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {user.savedAddresses && user.savedAddresses.length > 0 ? (
                    user.savedAddresses.map((site) => (
                      <div key={site.id} className="bg-white p-5 rounded-3xl shadow-xs space-y-2">
                        <h3 className="font-medium text-sm sm:text-base text-slate-900">{site.label || 'Delivery site'}</h3>
                        <p className="text-xs text-slate-600">{site.address || 'No data'}</p>
                        <p className="text-[11px] text-slate-500">Pincode {site.pincode || 'No data'}</p>
                        <div className="flex flex-wrap gap-2 pt-2">
                          <Button size="sm" onClick={() => onSelectSite(site)}>Use for delivery</Button>
                          <Button size="sm" variant="outline" onClick={() => { setSiteError(''); setSiteDraft(site); }}>Edit</Button>
                          <Button size="sm" variant="outline" onClick={() => { setSiteError(''); setRemovingSite(site); }}>Remove</Button>
                        </div>
                      </div>
                    ))
                  ) : (
                    <div className="md:col-span-2 bg-white rounded-3xl shadow-xs">
                      <NoData title="No sites saved" description="Your delivery sites appear here once they are added to your account." />
                    </div>
                  )}
                </div>

                <div className="bg-white p-4 sm:p-5 rounded-3xl shadow-xs grid grid-cols-2 lg:grid-cols-4 gap-4 items-center">
                  <div className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-2xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
                      <FaTruckFast className="h-5 w-5" />
                    </div>
                    <div>
                      <h4 className="text-xs font-medium text-slate-900 leading-tight">Site Delivery</h4>
                      <p className="text-[11px] text-slate-500 font-normal">Availability confirmed at checkout</p>
                    </div>
                  </div>

                  <div className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-2xl bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
                      <FaShieldHalved className="h-5 w-5" />
                    </div>
                    <div>
                      <h4 className="text-xs font-medium text-slate-900 leading-tight">Order Receipts</h4>
                      <p className="text-[11px] text-slate-500 font-normal">Download from order history</p>
                    </div>
                  </div>

                  <div className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-2xl bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
                      <FaCircleCheck className="h-5 w-5" />
                    </div>
                    <div>
                      <h4 className="text-xs font-medium text-slate-900 leading-tight">Verified Stores</h4>
                      <p className="text-[11px] text-slate-500 font-normal">Direct Wholesale Stock</p>
                    </div>
                  </div>

                  <div className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-2xl bg-slate-100 text-slate-700 flex items-center justify-center shrink-0">
                      <FaHeadset className="h-5 w-5" />
                    </div>
                    <div>
                      <h4 className="text-xs font-medium text-slate-900 leading-tight">24x7 Site Support</h4>
                      <p className="text-[11px] text-slate-500 font-normal">Call 1800-425-9999</p>
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-stretch">
                  
                  <div className="bg-white p-5 rounded-3xl shadow-xs space-y-4 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center justify-between pb-3 border-b border-slate-100">
                        <div className="flex items-center gap-2.5">
                          <div className="h-8 w-8 rounded-xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
                            <FaFileLines className="h-4 w-4" />
                          </div>
                          <div>
                            <h3 className="font-medium text-sm text-slate-900">Recent Orders</h3>
                            <p className="text-[10px] text-slate-500">Track your latest material orders and delivery status.</p>
                          </div>
                        </div>
                        <button
                          onClick={() => setActiveTab('orders')}
                          className="text-[11px] font-medium text-slate-600 hover:text-[#FF6500] transition-colors cursor-pointer shrink-0 inline-flex items-center gap-1"
                        >
                          <span>View All</span>
                          <FaChevronRight className="h-2.5 w-2.5" />
                        </button>
                      </div>

                      <div className="divide-y divide-slate-100 pt-1 text-[11px]">
                        {recentOrders.map((ord) => (
                          <div
                            key={ord.id}
                            onClick={() => router.push(`/tracking?orderId=${encodeURIComponent(ord.rawId || ord.id)}`)}
                            className="py-2.5 flex items-center justify-between gap-2 hover:bg-slate-50/80 px-1 rounded-xl transition-colors cursor-pointer group"
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="font-medium text-slate-900 group-hover:text-[#FF6500] transition-colors">{ord.id}</span>
                                <span className="text-[10px] text-slate-400">{ord.date}</span>
                              </div>
                              <p className="text-[10px] text-slate-500 truncate mt-0.5">{ord.items}</p>
                            </div>
                            <div className="flex items-center gap-2 shrink-0 text-right">
                              <span className="font-medium text-slate-900">{ord.amount}</span>
                              <span className={`px-2 py-0.5 rounded-lg text-[9px] font-medium ${ord.statusColor}`}>
                                {ord.status}
                              </span>
                              <FaChevronRight className="h-2.5 w-2.5 text-slate-400 group-hover:translate-x-0.5 transition-transform" />
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>

                  <div className="bg-white p-5 rounded-3xl shadow-xs space-y-3 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center gap-2.5 pb-3 border-b border-slate-100">
                        <div className="h-8 w-8 rounded-xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
                          <FaBolt className="h-4 w-4" />
                        </div>
                        <div>
                          <h3 className="font-medium text-sm text-slate-900">Quick Actions</h3>
                        </div>
                      </div>

                      <div className="divide-y divide-slate-100 pt-1">
                        <Link
                          href="/catalog"
                          className="py-2.5 px-1 flex items-center justify-between hover:bg-slate-50/80 rounded-xl transition-colors cursor-pointer group"
                        >
                          <div className="flex items-center gap-3">
                            <div className="h-8 w-8 rounded-xl bg-slate-100 text-slate-600 flex items-center justify-center shrink-0 group-hover:bg-orange-50 group-hover:text-[#FF6500] transition-colors">
                              <FaCompass className="h-4 w-4" />
                            </div>
                            <div>
                              <p className="text-xs font-medium text-slate-900 group-hover:text-[#FF6500] transition-colors">Browse Full Catalog</p>
                              <p className="text-[10px] text-slate-400">Explore construction materials</p>
                            </div>
                          </div>
                          <FaChevronRight className="h-3 w-3 text-slate-400 group-hover:translate-x-0.5 transition-transform" />
                        </Link>

                        <div
                          onClick={() => router.push('/catalog')}
                          className="py-2.5 px-1 flex items-center justify-between hover:bg-slate-50/80 rounded-xl transition-colors cursor-pointer group"
                        >
                          <div className="flex items-center gap-3">
                            <div className="h-8 w-8 rounded-xl bg-slate-100 text-slate-600 flex items-center justify-center shrink-0 group-hover:bg-orange-50 group-hover:text-[#FF6500] transition-colors">
                              <FaCalculator className="h-4 w-4" />
                            </div>
                            <div>
                              <p className="text-xs font-medium text-slate-900 group-hover:text-[#FF6500] transition-colors">Calculate Order</p>
                              <p className="text-[10px] text-slate-400">Get instant cost estimate</p>
                            </div>
                          </div>
                          <FaChevronRight className="h-3 w-3 text-slate-400 group-hover:translate-x-0.5 transition-transform" />
                        </div>

                        <Link
                          href="/tracking"
                          className="py-2.5 px-1 flex items-center justify-between hover:bg-slate-50/80 rounded-xl transition-colors cursor-pointer group"
                        >
                          <div className="flex items-center gap-3">
                            <div className="h-8 w-8 rounded-xl bg-slate-100 text-slate-600 flex items-center justify-center shrink-0 group-hover:bg-orange-50 group-hover:text-[#FF6500] transition-colors">
                              <FaTruckFast className="h-4 w-4" />
                            </div>
                            <div>
                              <p className="text-xs font-medium text-slate-900 group-hover:text-[#FF6500] transition-colors">Track Delivery</p>
                              <p className="text-[10px] text-slate-400">Live shipment tracking</p>
                            </div>
                          </div>
                          <FaChevronRight className="h-3 w-3 text-slate-400 group-hover:translate-x-0.5 transition-transform" />
                        </Link>

                        <div
                          onClick={() => setIsBoqModalOpen(true)}
                          className="py-2.5 px-1 flex items-center justify-between hover:bg-slate-50/80 rounded-xl transition-colors cursor-pointer group"
                        >
                          <div className="flex items-center gap-3">
                            <div className="h-8 w-8 rounded-xl bg-slate-100 text-slate-600 flex items-center justify-center shrink-0 group-hover:bg-orange-50 group-hover:text-[#FF6500] transition-colors">
                              <FaFileArrowUp className="h-4 w-4" />
                            </div>
                            <div>
                              <p className="text-xs font-medium text-slate-900 group-hover:text-[#FF6500] transition-colors">Request a Material Quote</p>
                              <p className="text-[10px] text-slate-400">Upload &amp; get quotation</p>
                            </div>
                          </div>
                          <FaChevronRight className="h-3 w-3 text-slate-400 group-hover:translate-x-0.5 transition-transform" />
                        </div>
                      </div>
                    </div>
                  </div>

                </div>

              </div>

              <div className="lg:col-span-4 space-y-3 sm:space-y-4">
                
                <div className="bg-white p-5 rounded-3xl shadow-xs space-y-4">
                  <div className="flex items-center gap-2">
                    <FaChartColumn className="h-4 w-4 text-[#FF6500]" />
                    <h3 className="text-sm font-medium text-slate-900">Quick Stats</h3>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    
                    <div className="p-3.5 rounded-2xl bg-slate-50/80 space-y-2">
                      <div className="h-8 w-8 rounded-xl bg-emerald-500 text-white flex items-center justify-center shrink-0 shadow-2xs">
                        <FaCartShopping className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-lg font-medium text-slate-900 leading-none">{recentOrders.length}</p>
                        <p className="text-[10px] text-slate-400 font-medium mt-0.5">Total Orders</p>
                        <button onClick={() => setActiveTab('orders')} className="text-[10px] text-slate-600 hover:text-[#FF6500] transition-colors font-medium mt-1 inline-flex items-center gap-0.5 cursor-pointer">
                          <span>View Details</span>
                          <FaChevronRight className="h-2 w-2" />
                        </button>
                      </div>
                    </div>

                    <div className="p-3.5 rounded-2xl bg-slate-50/80 space-y-2">
                      <div className="h-8 w-8 rounded-xl bg-orange-500 text-white flex items-center justify-center shrink-0 shadow-2xs">
                        <FaIndianRupeeSign className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-lg font-medium text-slate-900 leading-none">₹{totalProcurement > 0 ? totalProcurement.toLocaleString('en-IN') : '0'}</p>
                        <p className="text-[10px] text-slate-400 font-medium mt-0.5">Total Spent</p>
                        <button onClick={() => setActiveTab('payments')} className="text-[10px] text-slate-600 hover:text-[#FF6500] transition-colors font-medium mt-1 inline-flex items-center gap-0.5 cursor-pointer">
                          <span>View Details</span>
                          <FaChevronRight className="h-2 w-2" />
                        </button>
                      </div>
                    </div>

                    <div className="p-3.5 rounded-2xl bg-slate-50/80 space-y-2">
                      <div className="h-8 w-8 rounded-xl bg-blue-500 text-white flex items-center justify-center shrink-0 shadow-2xs">
                        <FaBuilding className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-lg font-medium text-slate-900 leading-none">{user.savedAddresses?.length || 0}</p>
                        <p className="text-[10px] text-slate-400 font-medium mt-0.5">Active Sites</p>
                        <button onClick={() => setActiveTab('sites')} className="text-[10px] text-slate-600 hover:text-[#FF6500] transition-colors font-medium mt-1 inline-flex items-center gap-0.5 cursor-pointer">
                          <span>Manage Sites</span>
                          <FaChevronRight className="h-2 w-2" />
                        </button>
                      </div>
                    </div>

                    <div className="p-3.5 rounded-2xl bg-slate-50/80 space-y-2">
                      <div className="h-8 w-8 rounded-xl bg-purple-500 text-white flex items-center justify-center shrink-0 shadow-2xs">
                        <FaHeart className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-lg font-medium text-slate-900 leading-none">{suppliers.length}</p>
                        <p className="text-[10px] text-slate-400 font-medium mt-0.5">Favorite Merchants</p>
                        <button onClick={() => setActiveTab('wishlist')} className="text-[10px] text-slate-600 hover:text-[#FF6500] transition-colors font-medium mt-1 inline-flex items-center gap-0.5 cursor-pointer">
                          <span>View Merchants</span>
                          <FaChevronRight className="h-2 w-2" />
                        </button>
                      </div>
                    </div>

                  </div>
                </div>

                <div className="relative overflow-hidden rounded-3xl bg-[#0B1528] text-white p-5 shadow-md space-y-3">
                  <img
                    src="/images/hero_banner.png"
                    alt="Watermark"
                    className="absolute inset-0 w-full h-full object-cover opacity-10 pointer-events-none"
                  />
                  <div className="relative z-10 space-y-2">
                    <div className="h-9 w-9 rounded-2xl bg-white/10 text-[#FF6500] flex items-center justify-center">
                      <FaHelmetSafety className="h-5 w-5" />
                    </div>
                    <div>
                      <h4 className="text-sm font-medium text-white">Need Help with Bulk Orders?</h4>
                      <p className="text-[11px] text-slate-400 leading-relaxed mt-0.5">
                        Our team is here to support you with better rates and faster delivery.
                      </p>
                    </div>
                    <div className="pt-1">
                      <button
                        onClick={() => router.push('/catalog')}
                        className="w-full py-2 px-3 rounded-xl border border-slate-700 bg-white/5 hover:bg-white/10 text-xs font-medium text-white flex items-center justify-center gap-1.5 transition-all cursor-pointer shadow-xs"
                      >
                        <span>Contact Support</span>
                        <FaArrowRight className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                </div>

                <div className="bg-white p-5 rounded-3xl shadow-xs space-y-4">
                  <div className="flex items-center gap-2.5">
                    <div className="h-9 w-9 rounded-2xl bg-slate-100 text-slate-700 flex items-center justify-center shrink-0">
                      <FaHeadset className="h-4.5 w-4.5" />
                    </div>
                    <div>
                      <h3 className="text-sm font-medium text-slate-900">Need Assistance?</h3>
                      <p className="text-[10px] text-slate-400">Our support team is available 24/7 for all your queries.</p>
                    </div>
                  </div>

                  <div className="space-y-2.5 text-xs">
                    
                    <a
                      href="tel:18004259999"
                      className="p-3 rounded-2xl bg-slate-50/80 hover:bg-slate-100 flex items-center gap-3 transition-colors group cursor-pointer"
                    >
                      <div className="h-8 w-8 rounded-2xl bg-[#0B1528] text-white flex items-center justify-center shrink-0 shadow-2xs">
                        <FaPhone className="h-3.5 w-3.5" />
                      </div>
                      <div>
                        <p className="text-[10px] text-slate-400 uppercase font-medium">Call Us</p>
                        <p className="font-medium text-slate-900">1800-425-9999</p>
                      </div>
                    </a>

                    <a
                      href="#"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="p-3 rounded-2xl bg-slate-50/80 hover:bg-slate-100 flex items-center gap-3 transition-colors group cursor-pointer"
                    >
                      <div className="h-8 w-8 rounded-2xl bg-emerald-600 text-white flex items-center justify-center shrink-0 shadow-2xs">
                        <FaWhatsapp className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-[10px] text-slate-400 uppercase font-medium">WhatsApp</p>
                        <p className="font-medium text-slate-900">No data</p>
                      </div>
                    </a>

                    <a
                      href="mailto:support@materialhub.in"
                      className="p-3 rounded-2xl bg-slate-50/80 hover:bg-slate-100 flex items-center gap-3 transition-colors group cursor-pointer"
                    >
                      <div className="h-8 w-8 rounded-2xl bg-[#0B1528] text-white flex items-center justify-center shrink-0 shadow-2xs">
                        <FaEnvelope className="h-3.5 w-3.5" />
                      </div>
                      <div>
                        <p className="text-[10px] text-slate-400 uppercase font-medium">Email Us</p>
                        <p className="font-medium text-slate-900 truncate">support@materialhub.in</p>
                      </div>
                    </a>

                  </div>
                </div>

              </div>

            </div>
          )}

          {activeTab === 'orders' && (
            <div className="bg-white p-6 sm:p-8 rounded-3xl shadow-xs space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-xl font-medium text-slate-900">Your Material Orders</h2>
                  <p className="text-xs text-slate-500 mt-0.5">Review your orders, receipts, and delivery status</p>
                </div>
                <Button variant="outline" size="sm" onClick={() => router.push('/catalog')}>
                  New Material Order
                </Button>
              </div>

              <div className="divide-y divide-slate-100">
                {recentOrders.map((ord) => (
                  <div key={ord.id} className="py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-slate-50/60 p-2 rounded-2xl transition-colors">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2.5">
                        <span className="font-medium text-slate-900 text-sm">{ord.id}</span>
                        <span className={`text-xs ${ord.statusColor}`}>{ord.status}</span>
                      </div>
                      <p className="text-xs text-slate-600 font-medium">{ord.items}</p>
                      <p className="text-[11px] text-slate-400">Placed on {ord.date} <span className="h-2 w-px bg-slate-300 inline-block mx-1.5" /></p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5 self-end sm:self-center">
                      <span className="text-sm font-medium text-slate-900">{ord.amount}</span>
                      {(ord.rawStatus === 'pending' || ord.rawStatus === 'confirmed') && (
                        <button
                          type="button"
                          onClick={() => handleCancelOrder(ord.rawId || ord.id)}
                          disabled={cancellingOrderId === (ord.rawId || ord.id)}
                          className="px-3 py-1.5 rounded-xl text-xs font-medium text-rose-600 hover:bg-rose-50 transition-colors cursor-pointer"
                        >
                          {cancellingOrderId === (ord.rawId || ord.id) ? 'Cancelling...' : 'Cancel'}
                        </button>
                      )}
                      {ord.rawStatus === 'delivered' && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setRatingOrderId(ord.rawId || ord.id)}
                        >
                          Rate Store
                        </Button>
                      )}
                      {['confirmed', 'packing', 'out_for_delivery', 'delivered'].includes(ord.rawStatus) && (
                        <button
                          type="button"
                          onClick={() => setDisputeOrderId(ord.rawId || ord.id)}
                          className="px-3 py-1.5 rounded-xl text-xs font-medium text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer"
                        >
                          Report a problem
                        </button>
                      )}
                      <Button variant="primary" size="sm" onClick={() => router.push(`/tracking?orderId=${encodeURIComponent(ord.rawId || ord.id)}`)}>
                        Track Delivery
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

                    {activeTab === 'boq' && (
            <div className="bg-white p-6 sm:p-8 rounded-3xl shadow-xs space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-xl font-medium text-slate-900">Your Material Quotes</h2>
                  <p className="text-xs text-slate-500 mt-0.5">Review the material lists you submitted for a quote.</p>
                </div>
                <Button variant="primary" size="sm" onClick={() => setIsBoqModalOpen(true)}>
                  Request a New Quote
                </Button>
              </div>

              {boqQuotes.length === 0 ? (
                <div className="py-12 text-center space-y-3">
                  <div className="h-12 w-12 rounded-2xl bg-slate-100 text-slate-500 flex items-center justify-center mx-auto">
                    <FaFileArrowUp className="h-6 w-6" />
                  </div>
                  <h3 className="text-sm font-medium text-slate-900">No quote requests yet</h3>
                  <p className="text-xs text-slate-500 max-w-sm mx-auto">
                    Enter your material list or attach a PDF to request prices from stores.
                  </p>
                  <Button variant="outline" size="sm" onClick={() => setIsBoqModalOpen(true)}>
                    Request a Quote
                  </Button>
                </div>
              ) : (
                <div className="divide-y divide-slate-100">
                  {boqQuotes.map((q: any) => (
                    <div key={q.id} className="py-4.5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-slate-50/60 p-3 rounded-2xl transition-colors">
                      <div className="space-y-1.5 flex-1">
                        <div className="flex items-center gap-2.5">
                          <span className="font-medium text-slate-900 text-sm">{q.projectName || q.project_name}</span>
                          <span className={`text-xs font-medium ${
                            q.status === 'quoted'
                              ? 'text-emerald-600'
                              : q.status === 'approved'
                              ? 'text-blue-600'
                              : 'text-amber-600'
                          }`}>
                            {q.status === 'under_review' ? 'Under Review' : q.status === 'quoted' ? 'Bids Received' : q.status}
                          </span>
                        </div>
                        <p className="text-xs text-slate-600 font-medium line-clamp-2">
                          {q.rawMaterialsText || q.raw_materials_text || 'Materials schedule attached via document upload'}
                        </p>
                        <p className="text-[11px] text-slate-400 flex items-center gap-2">
                          <span>Site: {q.siteAddress || q.site_address || q.deliveryPincode || q.delivery_pincode}</span>
                          <span className="h-2 w-px bg-slate-300 inline-block" />
                          <span>Submitted: {q.createdAt ? new Date(q.createdAt).toLocaleDateString('en-IN') : 'Recent'}</span>
                        </p>
                      </div>

                      <div className="flex flex-col sm:items-end gap-1.5 shrink-0">
                        <span className="text-xs text-slate-400 font-medium">Wholesale Estimate</span>
                        <span className="text-base font-medium text-slate-900">
                          {Number(q.estimatedTotal || q.estimated_total || 0) > 0
                            ? `₹${Number(q.estimatedTotal || q.estimated_total).toLocaleString('en-IN')}`
                            : Array.isArray(q.bids) && q.bids.length > 0 ? 'Quotes received' : 'Awaiting quotes'}
                        </span>
                        {q.hasAttachment && (
                          <button type="button" onClick={() => {
                            setBoqError('');
                            void buyerApi.downloadBoqAttachment(q.id).catch(error => setBoqError(error.message));
                          }}
                            className="text-[11px] font-medium text-[#FF6500] hover:underline"
                          >
                            Download PDF
                          </button>
                        )}
                        {Array.isArray(q.bids) && q.bids.map((bid: { id: string; merchantId: string; merchantName: string; estimatedTotal: number; notes?: string; createdAt: string; validUntil?: string | null; validityStatus?: string; detailedTerms?: { items: { description: string; quantity: string; unit: string; lineAmountPaise: number; substituteFor?: string | null }[]; deliveryChargePaise: number; taxPaise: number; deliveryDays: number } | null }, index: number) => (
                          <div key={bid.id} className="rounded-lg border border-slate-200 p-2 text-xs">
                            <p className="font-medium">{bid.merchantName} · ₹{bid.estimatedTotal.toLocaleString('en-IN')}</p>
                            <p className="text-slate-500">{new Date(bid.createdAt).toLocaleString('en-IN')}</p>
                            <p className="text-slate-500">{bid.validityStatus === 'unspecified' ? 'Validity not specified; ask the store for an updated quote.' : bid.validityStatus === 'expired' ? 'Quote expired; ask the store for an updated quote.' : bid.validUntil ? `Valid until ${new Date(bid.validUntil).toLocaleString('en-IN')}` : 'Validity unavailable.'}</p>
                            {bid.detailedTerms && <div className="mt-2 space-y-1 border-t border-slate-100 pt-2 text-slate-700">
                              <p className="font-medium">Materials</p>
                              <ul className="space-y-1">{bid.detailedTerms.items.map((item, itemIndex) => <li key={itemIndex} className="break-words">
                                {item.description}: {item.quantity} {item.unit} · ₹{(item.lineAmountPaise / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                                {item.substituteFor && <span className="block text-slate-500">Alternative for {item.substituteFor}</span>}
                              </li>)}</ul>
                              <p>Delivery: ₹{(bid.detailedTerms.deliveryChargePaise / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</p>
                              <p>Tax: ₹{(bid.detailedTerms.taxPaise / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</p>
                              <p>Estimated delivery: {bid.detailedTerms.deliveryDays} {bid.detailedTerms.deliveryDays === 1 ? 'day' : 'days'}</p>
                            </div>}
                            {bid.notes && <p>{bid.notes}</p>}
                            {q.acceptedBidId === bid.id ? <p className="font-medium text-emerald-700">Accepted</p> :
                              q.status === 'quoted' && bid.validityStatus === 'valid' && !q.bids.slice(0, index).some((prior: { merchantId: string }) => prior.merchantId === bid.merchantId) && (
                                <Button size="sm" variant="outline" isLoading={acceptingBid === bid.id} disabled={acceptingBid !== null}
                                  onClick={() => void acceptBid(q.id, bid.id)}>Accept bid</Button>
                              )}
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activeTab === 'boq' && boqError && <p role="alert" className="text-sm text-rose-700">{boqError}</p>}
          {activeTab === 'payments' && (
            <div className="bg-white p-6 sm:p-8 rounded-3xl shadow-xs space-y-6">
              <div>
                <h2 className="text-xl font-medium text-slate-900">B2B Banking &amp; Procurement Credit</h2>
                <p className="text-xs text-slate-500 mt-0.5">Approved contractor credit terms, payment receipts, and settlement bank accounts</p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                <div className="p-5 rounded-2xl bg-slate-50/80 space-y-3">
                  <div className="flex items-center gap-2.5">
                    <div className="h-9 w-9 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center">
                      <FaLandmark className="h-4.5 w-4.5" />
                    </div>
                    <div>
                      <h4 className="font-medium text-sm text-slate-900">Bank account</h4>
                      <p className="text-xs text-slate-400">Account details are not available here</p>
                    </div>
                  </div>
                  <p className="text-sm font-medium text-slate-800">Contact support for payment and refund assistance.</p>
                </div>

                <div className="p-5 rounded-2xl bg-slate-50/80 space-y-3">
                  <div className="flex items-center gap-2.5">
                    <div className="h-9 w-9 rounded-xl bg-orange-50 text-[#FF6500] flex items-center justify-center">
                      <FaFileInvoiceDollar className="h-4.5 w-4.5" />
                    </div>
                    <div>
                      <h4 className="font-medium text-sm text-slate-900">B2B Wholesale Credit Limit</h4>
                      <p className="text-xs text-slate-400">Credit is not currently available at checkout</p>
                    </div>
                  </div>
                  <p className="text-sm font-medium text-slate-600">No active credit facility shown.</p>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'wishlist' && (
            <div className="bg-white p-6 sm:p-8 rounded-3xl shadow-xs space-y-6">
              <div>
                <h2 className="text-xl font-medium text-slate-900">Verified Hardware Merchants</h2>
                <p className="text-xs text-slate-500 mt-0.5">Your pinned suppliers with pre-negotiated wholesale pricing</p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {suppliers.map((m) => (
                  <div key={m.id} className="p-4 rounded-2xl bg-slate-50/80 space-y-3 flex flex-col justify-between">
                    <div className="space-y-1">
                      <div className="flex items-center justify-between">
                        <h4 className="font-medium text-slate-900 text-sm">{m.name}</h4>
                        <span className="text-xs font-medium text-amber-500 flex items-center gap-1"><FaStar className="h-3 w-3" /> {m.rating}</span>
                      </div>
                      <p className="text-xs text-slate-500">{m.address}</p>
                      <p className="text-[11px] text-slate-400">{m.distanceKm} KM Away <span className="h-2 w-px bg-slate-300 inline-block mx-1.5" /> {m.deliveryEtaMinutes} Mins Dispatch</p>
                    </div>
                    <Button variant="outline" size="sm" onClick={() => onOpenStore(m)} className="w-full justify-center">
                      View Store Catalog
                    </Button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {activeTab === 'settings' && (
            <div className="bg-white p-6 sm:p-8 rounded-3xl shadow-xs space-y-6 max-w-2xl">
              <div>
                <h2 className="text-xl font-medium text-slate-900">Security &amp; Language Settings</h2>
                <p className="text-xs text-slate-500 mt-0.5">Manage portal credentials and app preferences</p>
              </div>

              <BuyerBillingSettings />

              <div className="space-y-4">
                <div className="p-4 rounded-2xl bg-slate-50/80 flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <FaGlobe className="h-5 w-5 text-slate-600" />
                    <div>
                      <p className="text-xs font-medium text-slate-900">Regional Language</p>
                      <p className="text-[11px] text-slate-400">English / Malayalam / Hindi</p>
                    </div>
                  </div>
                  <Button variant="outline" size="sm" onClick={onOpenLanguageModal}>
                    Change Language
                  </Button>
                </div>

                <div className="p-4 rounded-2xl bg-slate-50/80 flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <FaRightFromBracket className="h-5 w-5 text-red-500" />
                    <div>
                      <p className="text-xs font-medium text-slate-900">End Active Session</p>
                      <p className="text-[11px] text-slate-400">Sign out of this contractor workstation</p>
                    </div>
                  </div>
                  <button
                    onClick={onLogout}
                    className="px-3.5 py-1.5 rounded-xl bg-red-50 hover:bg-red-100 text-red-600 text-xs font-medium transition-all cursor-pointer"
                  >
                    Logout Session
                  </button>
                </div>
              </div>
            </div>
          )}

        </div>
      </section>
      <Modal title={siteDraft?.id ? 'Edit delivery site' : 'Add delivery site'} isOpen={siteDraft !== null} onClose={() => { if (!savingSite) setSiteDraft(null); }}>
        {siteDraft && <div className="space-y-3">
          <Input label="Site name" maxLength={60} value={siteDraft.label} onChange={event => setSiteDraft({ ...siteDraft, label: event.target.value })} />
          <Input label="Delivery address" maxLength={255} value={siteDraft.address} onChange={event => setSiteDraft({ ...siteDraft, address: event.target.value })} />
          <Input label="Pincode" inputMode="numeric" maxLength={6} value={siteDraft.pincode} onChange={event => setSiteDraft({ ...siteDraft, pincode: event.target.value })} />
          {siteError && <p role="alert" className="text-sm text-rose-700">{siteError}</p>}
          <Button onClick={saveSite} isLoading={savingSite} disabled={!siteDraft.label.trim() || !siteDraft.address.trim() || !/^[1-9]\d{5}$/.test(siteDraft.pincode)}>Save site</Button>
        </div>}
      </Modal>
      <Modal title="Remove delivery site" isOpen={removingSite !== null} onClose={() => { if (!savingSite) setRemovingSite(null); }}>
        <div className="space-y-3">
          <p className="text-sm text-slate-700">Remove {removingSite?.label} from your saved sites?</p>
          {siteError && <p role="alert" className="text-sm text-rose-700">{siteError}</p>}
          <Button onClick={deleteSite} isLoading={savingSite}>Remove site</Button>
        </div>
      </Modal>
      <BoqQuoteModal
        isOpen={isBoqModalOpen}
        onClose={() => setIsBoqModalOpen(false)}
        onSuccess={loadBoqQuotes}
      />

      <OrderRatingModal
        isOpen={Boolean(ratingOrderId)}
        onClose={() => setRatingOrderId(null)}
        orderId={ratingOrderId || ''}
        onSuccess={loadOrders}
      />

      <OrderDisputeModal
        isOpen={Boolean(disputeOrderId)}
        onClose={() => setDisputeOrderId(null)}
        orderId={disputeOrderId || ''}
      />
    </div>
  );
};
