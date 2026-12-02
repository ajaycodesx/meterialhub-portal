'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Header } from './Header';
import { Footer } from './Footer';
import { MobileBottomNav } from './MobileBottomNav';
import { CommodityTicker } from '../buyer/CommodityTicker';
import { LocationServiceModal } from '../buyer/LocationServiceModal';
import { LanguageModal } from '../buyer/LanguageModal';
import { AuthModal } from '../buyer/AuthModal';
import { ScrollToTopButton } from '../common/ScrollToTopButton';
import { useAppContext } from '../../context/AppContext';
import { buyerApi } from '../../lib/api';
import { CommodityRate, MaterialCategory } from '../../types/buyer';

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [rates, setRates] = useState<CommodityRate[]>([]);
  const [categories, setCategories] = useState<MaterialCategory[]>([]);

  useEffect(() => {
    buyerApi
      .getHome()
      .then((data: any) => {
        setRates(data?.rateTicker ?? []);
        setCategories(data?.categories ?? []);
      })
      .catch(() => {
        setRates([]);
        setCategories([]);
      });
  }, []);
  const {
    location,
    setLocation,
    currentLanguage,
    setCurrentLanguage,
    user,
    setUser,
    retryAuth,
    handleLogout,
    currentCart,
    isLocationModalOpen,
    setIsLocationModalOpen,
    isLanguageModalOpen,
    setIsLanguageModalOpen,
    isAuthModalOpen,
    setIsAuthModalOpen,
    toastMessage,
    toastType,
    hideToast,
  } = useAppContext();

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-slate-900 font-sans antialiased flex flex-col justify-between">
      <div className="flex-1 flex flex-col">
        <div className="fixed top-0 left-0 right-0 z-50 w-full shadow-md bg-[#0d1527]">
          <Header
            location={location}
            onOpenLocationModal={() => setIsLocationModalOpen(true)}
            onOpenAuthModal={() => setIsAuthModalOpen(true)}
            onOpenLanguageModal={() => setIsLanguageModalOpen(true)}
            user={user}
            onLogout={() => { handleLogout(); router.push('/'); }}
            currentLanguage={currentLanguage}
            onOpenProfileSites={() => router.push('/profile')}
            onNavigate={(v) => {
              const routeMap: Record<string, string> = {
                home: '/',
                catalog: '/catalog',
                cart_vehicle: '/cart',
                checkout: '/checkout',
                success: '/order-success',
                tracking: '/tracking',
                profile_sites: '/profile',
                site_delivery_page: '/site-delivery',
              };
              router.push(routeMap[v] || '/');
            }}
            cartCount={currentCart.length}
          />
          <CommodityTicker rates={rates} />
          {toastMessage && (
            <div role={toastType === 'warning' ? 'alert' : 'status'} aria-live="polite"
              className="absolute top-full right-4 left-4 z-10 mt-3 sm:left-auto sm:w-full sm:max-w-md">
              <div className={`flex items-start justify-between gap-4 rounded-2xl border p-4 text-sm shadow-xl ${
                toastType === 'warning' ? 'border-amber-300 bg-amber-50 text-amber-950' :
                toastType === 'info' ? 'border-slate-200 bg-white text-slate-900' : 'border-emerald-300 bg-emerald-50 text-emerald-950'
              }`}>
                <span>{toastMessage}</span>
                <button type="button" onClick={hideToast} aria-label="Dismiss message" className="shrink-0 rounded-lg px-2 py-1 hover:bg-black/5">✕</button>
              </div>
            </div>
          )}
        </div>

        <main className={`flex-1 ${rates && rates.length > 0 ? 'pt-[130px] sm:pt-[152px] lg:pt-[104px]' : 'pt-[76px] sm:pt-[88px] lg:pt-[76px]'}`}>
          {children}
        </main>
      </div>

      <Footer
        onOpenLanguageModal={() => setIsLanguageModalOpen(true)}
        currentLanguage={currentLanguage}
        categories={categories}
      />

      <MobileBottomNav
        onOpenAuthModal={() => setIsAuthModalOpen(true)}
        isLoggedIn={user.isLoggedIn}
        cartCount={currentCart.length}
      />

      <LocationServiceModal
        isOpen={isLocationModalOpen}
        onClose={() => setIsLocationModalOpen(false)}
        locationState={location}
        onUpdateLocation={(newLoc) => setLocation(newLoc)}
        onProceedNext={() => {
          setIsLocationModalOpen(false);
          router.push('/site-delivery');
        }}
      />

      <LanguageModal
        isOpen={isLanguageModalOpen}
        onClose={() => setIsLanguageModalOpen(false)}
        selectedLanguage={currentLanguage}
        onSelectLanguage={(lang) => setCurrentLanguage(lang)}
      />

      <AuthModal
        isOpen={isAuthModalOpen}
        onClose={() => setIsAuthModalOpen(false)}
        onLoginSuccess={(u) => { setUser(u); retryAuth(); }}
      />


      <ScrollToTopButton />
    </div>
  );
}
