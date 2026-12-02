'use client';

import { useRouter } from 'next/navigation';
import { useAppContext } from '../../context/AppContext';
import { CheckoutPage } from '../../components/buyer/CheckoutPage';
import { NoStoreSelected } from '../../components/buyer/NoStoreSelected';
import { RequireBuyer } from '../../components/buyer/RequireBuyer';

export default function CheckoutPageRoute() {
  const router = useRouter();
  const {
    cartMerchant,
    currentCart,
    location,
    setPlacedOrderId,
    clearCart,
  } = useAppContext();

  const merchant = cartMerchant;

  if (!merchant) return <NoStoreSelected message="Choose a store before checking out." />;

  const handleOrderSuccess = (orderId: string) => {
    try { sessionStorage.removeItem('materialhub_checkout_attempt'); } catch { /* Storage may be unavailable. */ }
    setPlacedOrderId(orderId);
    clearCart();
    router.push(`/order-success?orderId=${encodeURIComponent(orderId)}`);
  };

  return (
    <RequireBuyer description="Sign in or create an account to continue checkout. Your cart will be ready when you return.">
    <CheckoutPage
      merchant={merchant}
      cartItems={currentCart}
      location={location}
      onBackToCart={() => router.push('/cart')}
      onPlaceOrderSuccess={handleOrderSuccess}
    />
    </RequireBuyer>
  );
}
