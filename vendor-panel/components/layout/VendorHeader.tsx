'use client';

import React from 'react';
import {
  FaBars,
  FaArrowsRotate,
  FaStore
} from 'react-icons/fa6';
import { VendorTab } from './VendorSidebar';

interface VendorHeaderProps {
  activeTab: VendorTab;
  onOpenMobile: () => void;
  onRefresh: () => void;
  isRefreshing: boolean;
  storeName?: string;
  isOnline?: boolean;
  onToggleOnline?: () => void;
}

const TAB_TITLES: Record<VendorTab, { title: string; subtitle: string }> = {
  overview: {
    title: 'Overview',
    subtitle: 'Live orders awaiting preparation, low-stock alerts, and daily sales metrics'
  },
  profile: {
    title: 'Store Profile',
    subtitle: 'Depot address, GSTIN registration, contact credentials, and KYC status'
  },
  orders: {
    title: 'Orders',
    subtitle: 'Incoming contractor requests, pick lists, material packing, and driver readiness'
  },
  handover: {
    title: 'Ready for Delivery',
    subtitle: 'Commercial truck pickups and physical cargo handovers'
  },
  products: {
    title: 'Products',
    subtitle: 'Manage wholesale prices, technical specifications, MOQ, and material units'
  },
  stock: {
    title: 'Stock',
    subtitle: 'Record physical yard material arrivals, damaged bag reconciliation, and thresholds'
  },
  boq: {
    title: 'Material Quotes',
    subtitle: 'High-tonnage project bids submitted by builders seeking depot wholesale rates'
  },
  pricing: {
    title: 'Rates & Deals',
    subtitle: 'Regional commodity market rates benchmark and merchant promotional discounts'
  },
  finance: {
    title: 'Payments',
    subtitle: 'Delivered order balances, 5% platform fee breakdown, and bank payout records'
  }
};

export const VendorHeader: React.FC<VendorHeaderProps> = ({
  activeTab,
  onOpenMobile,
  onRefresh,
  isRefreshing,
  storeName,
  isOnline = true,
  onToggleOnline
}) => {
  const current = TAB_TITLES[activeTab] || {
    title: 'Depot Operations Overview',
    subtitle: 'Merchant operations'
  };

  return (
    <>
      <header className="lg:hidden fixed top-0 left-0 right-0 z-40 bg-white/95 backdrop-blur-md border-b border-slate-200/70 shadow-xs">
        <div className="w-full px-4 py-1.5 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <button
              onClick={onOpenMobile}
              className="p-1.5 rounded-xl text-slate-700 hover:bg-slate-100 cursor-pointer"
            >
              <FaBars className="h-5 w-5" />
            </button>
            <div className="relative h-8 w-8 flex items-center justify-center shrink-0">
              <img
                src="/images/logo_dark.png"
                alt="MaterialHub Logo"
                className="h-full w-full object-contain"
              />
            </div>
            <div>
              <div className="text-sm font-medium tracking-tight text-slate-900 leading-tight">
                Material<span className="text-[#FF6500]">Hub</span>
              </div>
              <span className="text-[9px] font-medium text-slate-400 uppercase tracking-widest block">
                Store
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {onToggleOnline && (
              <button
                type="button"
                onClick={onToggleOnline}
                aria-pressed={isOnline}
                aria-label={isOnline ? 'Switch to Inactive' : 'Switch to Active'}
                className="flex items-center gap-2 py-1 px-2.5 rounded-xl hover:bg-slate-100 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-500 cursor-pointer"
              >
                <span
                  className={`text-xs font-medium ${
                    isOnline ? 'text-emerald-700' : 'text-slate-500'
                  }`}
                >
                  {isOnline ? 'Active' : 'Inactive'}
                </span>
                <span
                  className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-lg p-0.5 transition-colors duration-200 ${
                    isOnline ? 'bg-emerald-600' : 'bg-slate-300'
                  }`}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-md bg-white shadow-xs transition duration-200 ${
                      isOnline ? 'translate-x-4' : 'translate-x-0'
                    }`}
                  />
                </span>
              </button>
            )}
            <a href="/profile" aria-label="View store profile" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-900 text-sm font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-500">{(storeName?.trim().charAt(0) || 'S').toUpperCase()}</a>
          </div>
        </div>
      </header>

      <header className="hidden lg:flex bg-white px-8 py-2 border-b border-slate-200/80 items-center justify-between sticky top-0 z-30">
        <div>
          <h1 className="text-lg font-semibold text-slate-900 tracking-tight">
            {current.title}
          </h1>
        </div>

        <div className="flex items-center gap-3">
          {onToggleOnline && (
            <button
              type="button"
              onClick={onToggleOnline}
              aria-pressed={isOnline}
              className="flex items-center gap-2.5 py-1.5 px-3 rounded-xl hover:bg-slate-100 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-500 cursor-pointer"
            >
              <span className={`text-xs font-medium ${isOnline ? 'text-emerald-700' : 'text-slate-500'}`}>
                {isOnline ? 'Online' : 'Offline'}
              </span>
              <span className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-lg p-0.5 transition-colors duration-200 ${isOnline ? 'bg-emerald-600' : 'bg-slate-300'}`}>
                <span className={`inline-block h-4 w-4 transform rounded-md bg-white shadow-xs transition duration-200 ${isOnline ? 'translate-x-4' : 'translate-x-0'}`} />
              </span>
            </button>
          )}

          <button
            onClick={onRefresh}
            disabled={isRefreshing}
            className="flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100 rounded-xl transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-500 disabled:opacity-50 cursor-pointer"
          >
            <FaArrowsRotate
              className={`h-3 w-3 ${isRefreshing ? 'animate-spin text-[#FF6500]' : 'text-slate-500'}`}
            />
            <span>Refresh</span>
          </button>
          <a href="/profile" className="flex max-w-48 items-center gap-2.5 pl-3 border-l border-slate-200 rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-500" aria-label="View store profile">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-900 text-sm font-semibold text-white" aria-hidden="true">{(storeName?.trim().charAt(0) || 'S').toUpperCase()}</span>
            <span className="truncate text-xs font-medium text-slate-700">{storeName || 'My store'}</span>
          </a>
        </div>
      </header>
    </>
  );
};
