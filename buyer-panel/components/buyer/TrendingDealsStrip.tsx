'use client';

import { useState, useEffect } from 'react';
import Link from 'next/link';
import { getMediaUrl } from '../../lib/api';
import {
  FaClock,
  FaChevronRight,
  FaBolt
} from 'react-icons/fa6';

export interface Deal {
  id: string;
  productId: string;
  material: string;
  brand: string;
  image: string;
  originalRate: number;
  dealRate: number;
  unit: string;
  discountPct: number;
  minOrder: string;
  badge: string;
  expiresAt: string;
}

function DealCard({ deal, secs }: { deal: Deal; secs: number }) {
  const h = String(Math.floor(secs / 3600)).padStart(2, '0');
  const m = String(Math.floor((secs % 3600) / 60)).padStart(2, '0');
  const s = String(secs % 60).padStart(2, '0');

  return (
    <Link
      href={`/product/${encodeURIComponent(deal.productId)}?promotion=${encodeURIComponent(deal.id)}`}
      className="group bg-white rounded-3xl shadow-xs hover:shadow-md transition-all duration-300 flex flex-col justify-between overflow-hidden cursor-pointer gsap-card"
    >
      <div className="relative h-44 w-full bg-slate-100 overflow-hidden">
        <img
          src={getMediaUrl(deal.image)}
          alt={deal.material}
          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
        />
      </div>

      <div className="p-4 flex-1 flex flex-col justify-between space-y-3">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2 text-xs font-medium">
            <span className="flex items-center gap-1 uppercase tracking-wider text-slate-500">
              <FaBolt className="h-3 w-3 text-[#FF6500]" />
              {deal.badge}
            </span>
            <span className="text-emerald-600">-{deal.discountPct}%</span>
          </div>

          <h3 className="font-medium text-sm text-slate-900 line-clamp-2 leading-snug group-hover:text-[#FF6500] transition-colors">
            {deal.material}
          </h3>

          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 font-medium pt-1">
            <span>{deal.brand}</span>
            <span className="h-2.5 w-px bg-slate-300 inline-block" />
            <span>Min {deal.minOrder}</span>
          </div>

          <div className="flex items-center gap-1 text-xs font-medium text-slate-600 pt-1 tabular-nums">
            <FaClock className="h-3 w-3 text-[#FF6500]" />
            <span>Ends in {h}:{m}:{s}</span>
          </div>
        </div>

        <div className="pt-2 flex items-end justify-between gap-2">
          <div>
            <div className="text-[11px] font-normal text-slate-400 line-through">
              ₹{deal.originalRate.toLocaleString('en-IN')}
            </div>
            <div className="flex items-baseline gap-1">
              <span className="text-lg font-medium text-slate-900">
                ₹{deal.dealRate.toLocaleString('en-IN')}
              </span>
              <span className="text-xs font-normal text-slate-500">/ {deal.unit}</span>
            </div>
          </div>

          <span
            className="h-8 px-3 rounded-xl bg-[#FF6500] hover:bg-[#e05900] text-white text-xs font-medium flex items-center gap-1.5 transition-colors cursor-pointer shadow-xs shrink-0"
          >
            <span>View Deal</span>
            <FaChevronRight className="h-2.5 w-2.5" />
          </span>
        </div>
      </div>
    </Link>
  );
}

export function TrendingDealsStrip({ deals = [] }: { deals?: Deal[] }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (deals.length === 0) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [deals.length]);
  const liveDeals = deals
    .map(deal => ({ deal, seconds: Math.ceil((Date.parse(deal.expiresAt) - now) / 1000) }))
    .filter(({ seconds }) => seconds > 0);

  if (liveDeals.length === 0) return null;

  return (
    <section className="w-full bg-transparent">
      <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 sm:gap-3.5 mb-3 sm:mb-4 text-center sm:text-left items-center sm:items-start">
          <div className="w-full sm:w-auto">
            <h2 className="text-xl sm:text-2xl font-medium text-slate-900 tracking-tight leading-snug">
              Trending Wholesale Deals
            </h2>
            <p className="text-xs sm:text-sm text-slate-500 font-normal mt-1 leading-relaxed">
              Limited-time prices on materials from verified stores.
            </p>
          </div>

          <Link
            href="/catalog"
            className="self-center sm:self-auto text-xs sm:text-sm font-medium text-slate-700 hover:text-[#FF6500] transition-colors cursor-pointer flex items-center gap-1 shrink-0"
          >
            <span>Browse Catalog</span>
            <FaChevronRight className="h-3 w-3" />
          </Link>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5 sm:gap-4 gsap-stagger-group">
          {liveDeals.map(({ deal, seconds }) => (
            <DealCard
              key={deal.id}
              deal={deal}
              secs={seconds}
            />
          ))}
        </div>

      </div>
    </section>
  );
}
