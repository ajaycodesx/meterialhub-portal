'use client';

import { createContext, useContext, useEffect, useRef, useState, ReactNode } from 'react';
import { authApi, apiClient, ApiError } from '../lib/api';
import { cartQuantityLimit } from '../lib/pricing';
import {
LocationState,
LanguageCode,
UserProfile,
HardwareMerchant,
CartItem,
Product,
} from '../types/buyer';

interface AppContextValue {
  location: LocationState;
  setLocation: (loc: LocationState) => void;
  currentLanguage: LanguageCode;
  setCurrentLanguage: (lang: LanguageCode) => void;
  user: UserProfile;
  authLoading: boolean;
  authError: string | null;
  retryAuth: () => void;
  setUser: (u: UserProfile) => void;
  handleLogout: () => void;
  selectedMerchant: HardwareMerchant | null;
  setSelectedMerchant: (m: HardwareMerchant | null) => void;
  currentCart: CartItem[];
  cartMerchant: HardwareMerchant | null;
  clearCart: () => void;
  addToCart: (product: Product, quantity: number, merchant?: HardwareMerchant | null) => boolean;
  handleUpdateCartQty: (productId: string, newQty: number, latestProduct?: Product) => void;
  handleRemoveCartItem: (productId: string) => void;
  placedOrderId: string;
  setPlacedOrderId: (id: string) => void;
  isLocationModalOpen: boolean;
  setIsLocationModalOpen: (v: boolean) => void;
  isLanguageModalOpen: boolean;
  setIsLanguageModalOpen: (v: boolean) => void;
  isAuthModalOpen: boolean;
  setIsAuthModalOpen: (v: boolean) => void;
  toastMessage: string | null;
  toastType: 'success' | 'warning' | 'info';
  showToast: (message: string, type?: 'success' | 'warning' | 'info') => void;
  hideToast: () => void;
  handleResetToHome: () => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [isLocationModalOpen, setIsLocationModalOpen] = useState(false);
  const [isLanguageModalOpen, setIsLanguageModalOpen] = useState(false);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [toastType, setToastType] = useState<'success' | 'warning' | 'info'>('success');
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => { if (toastTimer.current) clearTimeout(toastTimer.current); }, []);

  const showToast = (message: string, type: 'success' | 'warning' | 'info' = 'success') => {
    setToastMessage(message);
    setToastType(type);
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => {
      setToastMessage(null);
    }, 3500);
  };

  const hideToast = () => {
    if (toastTimer.current) clearTimeout(toastTimer.current);
    setToastMessage(null);
  };

  const [location, setLocation] = useState<LocationState>({
    address: '',
    pinCode: '',
    isServiceable: false,
    distanceKm: 0,
    siteConstraints: {
      roadWidth: '',
      heavyVehicleAccess: false,
      craneNeeded: false,
      unloadingTimeSlot: '',
    },
  });

  const [currentLanguage, setCurrentLanguage] = useState<LanguageCode>('en');

  const [user, setUser] = useState<UserProfile>({
    name: '',
    phone: '',
    email: '',
    isLoggedIn: false,
    savedAddresses: [],
  });
  const [authLoading, setAuthLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);
  const retryAuth = () => window.dispatchEvent(new Event('buyer-auth-change'));

  const [selectedMerchant, setSelectedMerchant] = useState<HardwareMerchant | null>(null);

  const [currentCart, setCurrentCart] = useState<CartItem[]>([]);
  const [cartMerchant, setCartMerchant] = useState<HardwareMerchant | null>(null);

  const [placedOrderId, setPlacedOrderId] = useState<string>('');
  const [draftRestored, setDraftRestored] = useState(false);

  useEffect(() => {
    let active = true;
    let generation = 0;
    let knownToken = apiClient.getToken();
    const syncAuth = async () => {
      const current = ++generation;
      const token = apiClient.getToken();
      knownToken = token;
      if (!token) {
        if (active) {
          setAuthError(null);
          setUser({ name: '', phone: '', email: '', isLoggedIn: false, savedAddresses: [] });
          setAuthLoading(false);
        }
        return;
      }
      setAuthLoading(true);
      setAuthError(null);
      try {
        const profile = await authApi.getProfile() as { role?: string; name?: string; phone?: string; email?: string; saved_addresses?: UserProfile['savedAddresses'] };
        if (!active || current !== generation || apiClient.getToken() !== token) return;
        if (profile.role !== 'buyer') {
          apiClient.setToken(null);
          return;
        }
        setUser({
          name: profile?.name || '',
          phone: profile?.phone || '',
          email: profile?.email || '',
          isLoggedIn: true,
          savedAddresses: profile?.saved_addresses || [],
        });
      } catch (error) {
        if (active && current === generation && apiClient.getToken() === token) {
          setUser({ name: '', phone: '', email: '', isLoggedIn: false, savedAddresses: [] });
          if (error instanceof ApiError && (error.status === 403 || error.status === 404)) {
            apiClient.setToken(null);
            showToast('This account is unavailable. Please sign in again or contact support.', 'warning');
          } else {
            setAuthError('We could not check your account. Check your connection and try again.');
          }
        }
      } finally {
        if (active && current === generation) setAuthLoading(false);
      }
    };
    void syncAuth();
    const onAuthChange = () => {
      if (knownToken && apiClient.getToken() !== knownToken) {
        setPlacedOrderId('');
        clearCart();
        setSelectedMerchant(null);
        setLocation({ address: '', pinCode: '', isServiceable: false, distanceKm: 0 });
        try {
          sessionStorage.removeItem('materialhub_checkout_attempt');
          sessionStorage.removeItem('materialhub_checkout_draft');
        } catch { /* Storage may be unavailable. */ }
      }
      void syncAuth();
    };
    const onStorage = (event: StorageEvent) => {
      if (!event.key || event.key === 'buyer_access_token' || event.key === 'access_token') {
        onAuthChange();
      }
    };
    window.addEventListener('buyer-auth-change', onAuthChange);
    window.addEventListener('storage', onStorage);
    window.addEventListener('online', onAuthChange);
    return () => {
      active = false;
      generation++;
      window.removeEventListener('buyer-auth-change', onAuthChange);
      window.removeEventListener('storage', onStorage);
      window.removeEventListener('online', onAuthChange);
    };
  }, []);

  useEffect(() => {
    try {
      const stored = sessionStorage.getItem('materialhub_checkout_draft');
      if (stored) {
        const draft = JSON.parse(stored);
        setCurrentCart(draft.items);
        setCartMerchant(draft.merchant);
        setLocation(draft.location);
      }
    } catch {
      // The cart still works in memory when browser storage is unavailable.
    }
    setDraftRestored(true);
  }, []);

  useEffect(() => {
    if (!draftRestored) return;
    try {
      if (cartMerchant && currentCart.length) {
        sessionStorage.setItem('materialhub_checkout_draft', JSON.stringify({
          items: currentCart, merchant: cartMerchant, location,
        }));
      } else {
        sessionStorage.removeItem('materialhub_checkout_draft');
      }
    } catch {
      // The cart still works in memory when browser storage is unavailable.
    }
  }, [draftRestored, cartMerchant, currentCart, location]);

  const handleLogout = () => {
    void apiClient.signOut();
    setPlacedOrderId('');
    clearCart();
    setSelectedMerchant(null);
    setLocation({ address: '', pinCode: '', isServiceable: false, distanceKm: 0 });
    try {
      sessionStorage.removeItem('materialhub_checkout_attempt');
      sessionStorage.removeItem('materialhub_checkout_draft');
    } catch { /* Storage may be unavailable. */ }
    setUser({ name: '', phone: '', email: '', isLoggedIn: false, savedAddresses: [] });
  };

  const addToCart = (product: Product, quantity: number, merchant?: HardwareMerchant | null): boolean => {
    const store = merchant ?? cartMerchant ?? selectedMerchant;
    if (!store?.verified || store.id !== product.merchantId) {
      showToast('This material is unavailable from a verified store.', 'warning');
      return false;
    }
    if (!store.isOnline) {
      showToast('This store is currently offline. Please choose an active store.', 'warning');
      return false;
    }
    const otherStoreInCart = currentCart.length > 0 && cartMerchant?.id !== store.id;
    if (otherStoreInCart) {
      showToast('Your cart has items from another store. Check out or remove them first, then add this item.', 'warning');
      return false;
    }

    const existing = currentCart.find((item) => item.product.id === product.id);
    const newQuantity = (existing?.quantity ?? 0) + quantity;
    const limit = cartQuantityLimit(product);
    if (!Number.isInteger(quantity) || quantity <= 0 || newQuantity < product.moq) {
      showToast(`Minimum order is ${product.moq} × ${product.unit}.`, 'warning');
      return false;
    }
    if (newQuantity > limit) {
      showToast(`You can order up to ${limit} × ${product.unit} from this SKU.`, 'warning');
      return false;
    }

    setCurrentCart(
      existing
        ? currentCart.map((item) => (item.product.id === product.id ? { product, quantity: newQuantity } : item))
        : [...currentCart, { product, quantity }]
    );

    setCartMerchant(store);

    showToast(`Added ${quantity} ${product.unit} of ${product.title} to your cart`);
    return true;
  };

  const handleUpdateCartQty = (productId: string, newQty: number, latestProduct?: Product) => {
    setCurrentCart(prev => prev.map(item => {
      if (item.product.id !== productId || !Number.isInteger(newQty)) return item;
      const product = latestProduct ?? item.product;
      const limit = cartQuantityLimit(product);
      return newQty >= product.moq && newQty <= limit ? { product, quantity: newQty } : item;
    }));
  };

  const handleRemoveCartItem = (productId: string) => {
    setCurrentCart((prev) => prev.filter((item) => item.product.id !== productId));
  };

  function clearCart() {
    setCurrentCart([]);
    setCartMerchant(null);
  }

  const handleResetToHome = () => {
    setSelectedMerchant(null);
    clearCart();
    setPlacedOrderId('');
  };

  return (
    <AppContext.Provider value={{
      location, setLocation, currentLanguage, setCurrentLanguage,
      user, setUser, authLoading, authError, retryAuth, handleLogout,
      selectedMerchant, setSelectedMerchant,
      currentCart, cartMerchant, clearCart, addToCart, handleUpdateCartQty, handleRemoveCartItem,
      placedOrderId, setPlacedOrderId,
      isLocationModalOpen, setIsLocationModalOpen,
      isLanguageModalOpen, setIsLanguageModalOpen,
      isAuthModalOpen, setIsAuthModalOpen,
      toastMessage, toastType, showToast, hideToast,
      handleResetToHome,
    }}>
      {children}
    </AppContext.Provider>
  );
}

export function useAppContext() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useAppContext must be used inside AppProvider');
  return ctx;
}
