'use client';

import React, { useState } from 'react';
import {
FaDownload,
FaShieldHalved, FaStore,
FaTruck,
FaGlobe,
FaHeadset,
FaChevronRight,
FaTruckFast, FaCircleCheck, FaCheck
} from 'react-icons/fa6';

import Link from 'next/link';
import { MaterialCategory } from '../../types/buyer';

interface FooterProps {
  onOpenLanguageModal: () => void;
  currentLanguage: string;
  categories?: MaterialCategory[];
}

export const Footer: React.FC<FooterProps> = ({ onOpenLanguageModal, currentLanguage, categories = [] }) => {
  const [appNotice, setAppNotice] = useState<string | null>(null);

  const handleAppDownloadClick = (storeName: string) => {
    setAppNotice(`MaterialHub mobile app will be launching soon on ${storeName}!`);
    setTimeout(() => setAppNotice(null), 4000);
  };
  return (
    <footer className="w-full bg-transparent pt-3 sm:pt-4 lg:pt-20 pb-[72px] md:pb-10 text-slate-700">
      <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-3 sm:space-y-4">
        
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 sm:gap-4">
          <div className="bg-white p-3.5 sm:p-4 rounded-2xl shadow-xs flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
              <FaTruckFast className="h-4 w-4" />
            </div>
            <div>
              <h4 className="text-xs font-medium text-slate-900 leading-tight">Site Delivery</h4>
              <p className="text-xs text-slate-500 font-normal">Availability confirmed at checkout</p>
            </div>
          </div>

          <div className="bg-white p-3.5 sm:p-4 rounded-2xl shadow-xs flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center shrink-0">
              <FaShieldHalved className="h-4 w-4" />
            </div>
            <div>
              <h4 className="text-xs font-medium text-slate-900 leading-tight">Order Receipts</h4>
              <p className="text-xs text-slate-500 font-normal">Download from order history</p>
            </div>
          </div>

          <div className="bg-white p-3.5 sm:p-4 rounded-2xl shadow-xs flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-blue-50/10 text-orange-500 flex items-center justify-center shrink-0">
              <FaCircleCheck className="h-4 w-4 text-emerald-600" />
            </div>
            <div>
              <h4 className="text-xs font-medium text-slate-900 leading-tight">Verified Stores</h4>
              <p className="text-xs text-slate-500 font-normal">Direct Wholesale Stock</p>
            </div>
          </div>

          <a 
            id="support" 
            href={process.env.NEXT_PUBLIC_SUPPORT_PHONE ? `tel:${process.env.NEXT_PUBLIC_SUPPORT_PHONE}` : undefined} 
            className="bg-white p-3.5 sm:p-4 rounded-2xl shadow-xs flex items-center gap-2.5 hover:bg-slate-50 transition-colors"
          >
            <div className="h-9 w-9 rounded-xl bg-slate-100 text-slate-700 flex items-center justify-center shrink-0">
              <FaHeadset className="h-4 w-4 text-slate-800" />
            </div>
            <div>
              <h4 className="text-xs font-medium text-slate-900 leading-tight">Site Support</h4>
              <p className="text-xs text-slate-500 font-normal">{process.env.NEXT_PUBLIC_SUPPORT_PHONE || 'No support number configured'}</p>
            </div>
          </a>
        </div>

        <div className="bg-white p-5 sm:p-8 rounded-3xl shadow-xs grid grid-cols-1 md:grid-cols-2 lg:grid-cols-12 gap-6 lg:gap-8">
          
          <div className="lg:col-span-5 space-y-4 flex flex-col items-center sm:items-start text-center sm:text-left">
            <div className="flex items-center gap-2.5">
              <div className="relative h-10 w-10 flex items-center justify-center shrink-0">
                <img
                  src="/images/logo_dark.png"
                  alt="MaterialHub Circular Brand Logo"
                  className="h-full w-full object-contain"
                />
              </div>
              <div className="text-left">
                <span className="font-medium text-lg sm:text-xl tracking-tight text-slate-900 leading-tight">
                  Material<span className="text-[#FF6500]">Hub</span>
                </span>
                <p className="text-xs text-slate-500 font-normal leading-none mt-0.5">
                  Wholesale Construction Supply Platform
                </p>
              </div>
            </div>

            <p className="text-xs text-slate-600 font-normal leading-relaxed">
              MaterialHub helps builders find cement, TMT steel, PVC pipes, paint and electrical supplies from local stores.
            </p>

            <div className="pt-1 space-y-2 w-full flex flex-col items-center sm:items-start">
              <span className="text-xs font-medium text-slate-500 uppercase tracking-wider block text-center sm:text-left">
                Get MaterialHub Mobile App
              </span>
              <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2 w-full">
                <button 
                  type="button"
                  onClick={() => handleAppDownloadClick('Google Play Store')}
                  className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium flex items-center gap-2 transition-colors cursor-pointer"
                >
                  <FaDownload className="h-3 w-3 text-[#FF6500]" />
                  <div className="text-left">
                    <div className="text-[10px] text-slate-400 uppercase font-normal leading-none">Get it on</div>
                    <div className="font-medium text-xs leading-tight">Google Play</div>
                  </div>
                </button>

                <button 
                  type="button"
                  onClick={() => handleAppDownloadClick('Apple App Store')}
                  className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium flex items-center gap-2 transition-colors cursor-pointer"
                >
                  <FaDownload className="h-3 w-3 text-slate-300" />
                  <div className="text-left">
                    <div className="text-[10px] text-slate-400 uppercase font-normal leading-none">Download on</div>
                    <div className="font-medium text-xs leading-tight">App Store</div>
                  </div>
                </button>
              </div>
              {appNotice && (
                <div className="p-2 px-3 rounded-xl bg-emerald-50 text-emerald-800 text-xs font-medium flex items-center gap-1.5 shadow-2xs">
                  <FaCheck className="h-3 w-3 text-emerald-600 shrink-0" />
                  <span>{appNotice}</span>
                </div>
              )}
            </div>
          </div>

          <div className="lg:col-span-3 space-y-3">
            <h4 className="text-xs font-medium text-slate-900 uppercase tracking-wider">
              Wholesale Materials
            </h4>
            {categories && categories.length > 0 ? (
              <div className="grid grid-cols-2 lg:grid-cols-1 gap-1.5 text-xs font-normal">
                {categories.map((item) => (
                  <Link
                    key={item.id}
                    href={`/catalog?category=${encodeURIComponent(item.title)}`}
                    className="text-slate-600 hover:text-[#FF6500] transition-colors flex items-center gap-1.5 py-0.5 group"
                  >
                    <FaChevronRight className="h-2 w-2 text-slate-400 group-hover:text-[#FF6500] group-hover:translate-x-0.5 transition-all" />
                    <span>{item.title}</span>
                  </Link>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-400 font-normal leading-relaxed">
                Categories are published by MaterialHub operations.
              </p>
            )}
          </div>

          <div className="lg:col-span-4 space-y-3">
            <h4 className="text-xs font-medium text-slate-900 uppercase tracking-wider">
              Ecosystem Portals
            </h4>
            <div className="space-y-2">
              <a
                href={process.env.NEXT_PUBLIC_VENDOR_URL || 'http://localhost:3001'}
                target="_blank"
                rel="noopener noreferrer"
                className="p-2.5 rounded-xl bg-orange-50/80 hover:bg-orange-100/70 border border-orange-200/60 flex items-center justify-between transition-colors cursor-pointer"
              >
                <div className="flex items-center gap-2.5">
                  <div className="h-7 w-7 rounded-xl bg-[#FF6500] text-white flex items-center justify-center shrink-0">
                    <FaStore className="h-3.5 w-3.5" />
                  </div>
                  <div>
                    <div className="text-xs font-medium text-slate-900">Become a Vendor</div>
                    <div className="text-xs text-slate-500 font-normal">Register your store</div>
                  </div>
                </div>
                <FaChevronRight className="h-3 w-3 text-[#FF6500]" />
              </a>

              <a
                href={process.env.NEXT_PUBLIC_DRIVER_URL || 'http://localhost:3002'}
                target="_blank"
                rel="noopener noreferrer"
                className="p-2.5 rounded-xl bg-emerald-50/80 hover:bg-emerald-100/70 border border-emerald-200/60 flex items-center justify-between transition-colors cursor-pointer"
              >
                <div className="flex items-center gap-2.5">
                  <div className="h-7 w-7 rounded-xl bg-emerald-600 text-white flex items-center justify-center shrink-0">
                    <FaTruck className="h-3.5 w-3.5" />
                  </div>
                  <div>
                    <div className="text-xs font-medium text-slate-900">Logistics Partner</div>
                    <div className="text-xs text-slate-500 font-normal">Join as a driver</div>
                  </div>
                </div>
                <FaChevronRight className="h-3 w-3 text-emerald-600" />
              </a>
            </div>
          </div>

        </div>

        <div className="bg-white px-4 py-3 rounded-2xl shadow-2xs flex flex-col sm:flex-row items-center justify-between gap-3 text-xs">
          <p className="text-xs text-slate-500 font-normal text-center sm:text-left">
            © 2026 MaterialHub. All rights reserved.
          </p>

          <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 text-xs font-normal text-slate-500">
            <Link href="/business-information" className="hover:text-[#FF6500]">Business details &amp; policies</Link>
            <button
              onClick={onOpenLanguageModal}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 hover:text-[#FF6500] transition-colors cursor-pointer shrink-0"
            >
              <FaGlobe className="h-3 w-3 text-[#FF6500]" />
              <span className="uppercase">{currentLanguage}</span>
            </button>
            <span className="h-3 w-px bg-slate-300 inline-block" />
            <span>UPI / BHIM</span>
            <span className="h-3 w-px bg-slate-300 inline-block" />
            <span>NetBanking</span>
            <span className="h-3 w-px bg-slate-300 inline-block" />
            <span>Payment options at checkout</span>
          </div>
        </div>

      </div>
    </footer>
  );
};
