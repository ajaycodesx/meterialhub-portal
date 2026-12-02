'use client';

import React from 'react';
import {
  FaBars,
  FaArrowsRotate,
  FaShieldHalved
} from 'react-icons/fa6';
import { AdminTab } from './AdminSidebar';

interface AdminHeaderProps {
  activeTab: AdminTab;
  onOpenMobile: () => void;
  onRefresh: () => void;
  isRefreshing: boolean;
  adminName?: string;
  systemHealth?: {
    activeRadius?: string;
    uptime?: string;
  };
}

const TAB_TITLES: Record<AdminTab, { title: string; subtitle: string }> = {
  overview: {
    title: 'Overview',
    subtitle: 'Real-time telemetry, volume metrics, and high-level platform aggregates'
  },
  reports: {
    title: 'Reports',
    subtitle: 'Gross volume, platform commissions, net merchant settlements, and tonnage'
  },
  orders: {
    title: 'Orders',
    subtitle: 'Full order lifecycle, material line items, site delivery constraints, and driver assignment'
  },
  merchants: {
    title: 'Stores',
    subtitle: 'Store roster, GSTIN verification status, store inventory status, and compliance'
  },
  verifications: {
    title: 'Vendor & Driver Approvals',
    subtitle: 'Review applications, approve them, or reject them with a reason the applicant can see'
  },
  boq: {
    title: 'Material Quotes',
    subtitle: 'Contractor Bill of Quantities submissions, site specs, and material estimations'
  },
  finance: {
    title: 'Payments, Refunds & Settlements',
    subtitle: 'Transaction ledgers, Razorpay payment captures, fee calculations, and refunds'
  },
  disputes: {
    title: 'Contractor Disputes & Support',
    subtitle: 'Material damage claims, delivery delays, resolution tracking, and settlement adjustments'
  },
  categories: {
    title: 'Material Categories',
    subtitle: 'Catalog taxonomy, subcategories, featured brand associations, and category assets'
  },
  products: {
    title: 'Products & Stock',
    subtitle: 'Material specifications, stock levels, wholesale pricing, MOQ, and technical standards'
  },
  commodity_rates: {
    title: 'Material Rates',
    subtitle: 'Daily wholesale rates for cement, steel, sand, PVC, and live market trends'
  },
  deals: {
    title: 'Flash Deals & Promotions',
    subtitle: 'Time-limited promotional discounts, contractor volume deals, and campaign badges'
  },
  drivers: {
    title: 'Drivers & Vehicles',
    subtitle: 'Driver verification, vehicle capacity categories, driver licenses, and payouts'
  },
  dispatch: {
    title: 'Deliveries',
    subtitle: 'Live delivery runs, GPS tracking status, site unloading confirmations, and trip logs'
  },
  buyers: {
    title: 'Contractor & Buyer Accounts',
    subtitle: 'Registered builders, project delivery addresses, lifetime spend, and account status'
  },
  audit_logs: {
    title: 'Activity History',
    subtitle: 'Immutable record of administrative interventions, price changes, and state transitions'
  },
  notifications: {
    title: 'Messages',
    subtitle: 'Standard SMS, WhatsApp, and email copy for order tracking and OTP verification'
  },
  settings: {
    title: 'Settings',
    subtitle: 'Service cluster radius, platform take rate, GST defaults, and maintenance mode'
  }
};

export const AdminHeader: React.FC<AdminHeaderProps> = ({
  activeTab,
  onOpenMobile,
  onRefresh,
  isRefreshing,
  adminName = ''
}) => {
  const current = TAB_TITLES[activeTab] || {
    title: 'Platform Overview & Pulse',
    subtitle: 'Platform operations'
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
                Administration
              </span>
            </div>
          </div>
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-900 text-sm font-semibold text-white" aria-label={adminName || 'Admin account'}>{(adminName.trim().charAt(0) || 'A').toUpperCase()}</span>
        </div>
      </header>

      <header className="hidden lg:flex bg-white px-8 py-2 border-b border-slate-200/80 items-center justify-between sticky top-0 z-30">
        <div>
          <h1 className="text-lg font-semibold text-slate-900 tracking-tight">
            {current.title}
          </h1>
        </div>

        <div className="flex items-center gap-3">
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
          <div className="flex items-center gap-2.5 pl-3 border-l border-slate-200" aria-label="Admin account">
            <span className="flex h-9 w-9 items-center justify-center rounded-full bg-slate-900 text-sm font-semibold text-white" aria-hidden="true">{(adminName.trim().charAt(0) || 'A').toUpperCase()}</span>
            <span className="max-w-36 truncate text-xs font-medium text-slate-700">{adminName || 'Admin'}</span>
          </div>
        </div>
      </header>
    </>
  );
};
