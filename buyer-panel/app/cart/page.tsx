'use client';

import { useRouter } from 'next/navigation';
import { useAppContext } from '../../context/AppContext';
import { CartVehicleSelection } from '../../components/buyer/CartVehicleSelection';
import { NoStoreSelected } from '../../components/buyer/NoStoreSelected';

export default function CartPage() {
  const router = useRouter();
  const {
    cartMerchant,
    currentCart,
    handleUpdateCartQty,
    handleRemoveCartItem,
  } = useAppContext();

  const merchant = cartMerchant;

  if (!merchant) return <NoStoreSelected message="Choose a store to see your cart." />;

  const handleProceedToCheckout = () => router.push('/checkout');

  return (
    <CartVehicleSelection
      merchant={merchant}
      cartItems={currentCart}
      onUpdateQuantity={handleUpdateCartQty}
      onRemoveItem={handleRemoveCartItem}
      onBackToCatalog={() => router.push('/catalog')}
      onProceedToCheckout={handleProceedToCheckout}
    />
  );
}
