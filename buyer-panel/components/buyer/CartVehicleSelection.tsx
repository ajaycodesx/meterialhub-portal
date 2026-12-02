'use client';

import React, { useMemo } from 'react';
import {
  FaChevronLeft,
  FaTrashCan,
  FaMinus,
  FaPlus,
  FaTruckFast,
  FaShieldHalved,
  FaBuilding,
  FaLocationDot,
  FaArrowRight,
  FaWeightHanging,
  FaCartShopping,
  FaChevronRight,
  FaReceipt,
  FaStore,
  FaPhone
} from 'react-icons/fa6';
import { HardwareMerchant, CartItem } from '../../types/buyer';
import { getMediaUrl } from '../../lib/api';
import { cartQuantityLimit, unitPrice } from '../../lib/pricing';
import { Button } from '../ui/Button';
import { PageBanner } from './PageBanner';

interface CartVehicleSelectionProps {
  merchant: HardwareMerchant;
  cartItems: CartItem[];
  onUpdateQuantity: (productId: string, newQty: number) => void;
  onRemoveItem: (productId: string) => void;
  onBackToCatalog: () => void;
  onProceedToCheckout: () => void;
}

export const CartVehicleSelection: React.FC<CartVehicleSelectionProps> = ({
  merchant,
  cartItems,
  onUpdateQuantity,
  onRemoveItem,
  onBackToCatalog,
  onProceedToCheckout
}) => {
  const totalWeightKg = useMemo(() => {
    return cartItems.reduce((acc, item) => acc + (item.product.weightKg * item.quantity), 0);
  }, [cartItems]);

  const totalWeightTons = totalWeightKg / 1000;

  const subtotalPrice = cartItems.reduce((acc, item) => acc + unitPrice(item.product, item.quantity) * item.quantity, 0);

  const isOverload = totalWeightTons > 25;

  return (
    <div className="flex-1 bg-transparent">
      <PageBanner
        onBack={onBackToCatalog}
        backTitle="Back to Store Catalog"
        breadcrumbs={[
          { label: 'Store Catalog', onClick: onBackToCatalog },
          { label: 'Cart & Delivery' }
        ]}
        title="Store Cart & Delivery"
        subtitle="Review your materials and payload before the delivery quote"
        rightContent={(
          <div className="flex items-center gap-3 bg-white px-4 py-2.5 rounded-2xl shadow-xs">
            <div className="h-9 w-9 rounded-xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
              <FaWeightHanging className="h-4 w-4" />
            </div>
            <div>
              <div className="text-[10px] text-slate-400 font-medium uppercase tracking-wider leading-none mb-0.5">Total Cart Weight</div>
              <div className="text-xs sm:text-sm font-medium text-slate-900 leading-tight">
                {totalWeightTons.toFixed(2)} Tons <span className="text-[10px] text-slate-400 font-normal">({totalWeightKg.toLocaleString()} kg)</span>
              </div>
            </div>
          </div>
        )}
      />

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-3 sm:pt-4 gsap-reveal-section">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 xl:gap-8 items-stretch">
            
            <div className="contents">
              
              <div className="order-1 lg:col-span-7 xl:col-span-8 flex min-w-0 flex-col gap-4 rounded-3xl bg-white p-5 shadow-sm sm:p-7">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
                  <div className="flex items-center gap-3.5">
                    <div className="h-12 w-12 rounded-2xl bg-slate-900 text-white font-medium flex items-center justify-center text-xl shrink-0 shadow-xs">
                      {merchant.name.charAt(0)}
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="font-medium text-sm sm:text-base text-slate-900">{merchant.name}</h3>
                        {merchant.verified && (
                          <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600">
                            <FaShieldHalved className="h-3 w-3 text-emerald-600" />
                            <span>Verified</span>
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-slate-500 font-normal flex items-center gap-1.5 mt-0.5">
                        <FaBuilding className="h-3.5 w-3.5 text-orange-500 shrink-0" />
                        <span>{merchant.address}</span>
                      </p>
                    </div>
                  </div>

                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 shrink-0">
                    <FaLocationDot className="h-3 w-3 text-[#FF6500]" />
                    {merchant.distanceKm} KM Away
                  </span>
                </div>

                {cartItems.length === 0 ? (
                  <div className="text-center py-16 px-4 bg-slate-50/70 rounded-3xl space-y-4">
                    <div className="h-16 w-16 rounded-3xl bg-orange-100 text-[#FF6500] flex items-center justify-center mx-auto shadow-xs">
                      <FaCartShopping className="h-7 w-7" />
                    </div>
                    <div>
                      <h3 className="text-base font-medium text-slate-900">Your wholesale cart is empty</h3>
                      <p className="text-xs text-slate-500 max-w-sm mx-auto mt-1 font-normal leading-relaxed">
                        You haven&apos;t added any construction supplies yet. Browse materials from available stores.
                      </p>
                    </div>
                    <Button
                      onClick={onBackToCatalog}
                      variant="primary"
                      size="md"
                      icon={<FaArrowRight className="h-3.5 w-3.5" />}
                      className="mx-auto"
                    >
                      Browse Store Catalog &amp; Materials
                    </Button>
                  </div>
                ) : (
                  <div className="flex flex-1 flex-col gap-3.5 pt-1">
                    <div className="flex items-center justify-between text-[10px] font-medium text-slate-400 uppercase tracking-wider px-1">
                      <span>Order Items ({cartItems.length})</span>
                      <span>Subtotal Price</span>
                    </div>

                    {cartItems.map((item) => {
                      const product = item.product;
                      const rate = unitPrice(product, item.quantity);
                      const itemTotal = rate * item.quantity;
                      const itemWeightTons = ((product.weightKg || 50) * item.quantity) / 1000;

                      return (
                        <div
                          key={product.id}
                          className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-4 rounded-2xl bg-slate-50/70 hover:bg-slate-50 shadow-2xs transition-all"
                        >
                          <div className="flex items-center gap-3.5 min-w-0">
                            <div className="h-16 w-16 rounded-2xl bg-white p-1 shrink-0 overflow-hidden shadow-2xs border border-slate-100">
                              <img
                                src={getMediaUrl(product.image || '/images/products/cement_bag.jpg')}
                                alt={product.title}
                                className="w-full h-full object-cover rounded-xl"
                              />
                            </div>
                            <div className="min-w-0">
                              <h4 className="font-medium text-xs sm:text-sm text-slate-900 truncate">{product.title}</h4>
                              <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500 mt-0.5">
                                <span className="text-[#FF6500] font-medium">{product.brand}</span>
                                {product.grade && (
                                  <>
                                    <span className="h-2.5 w-px bg-slate-300 inline-block" />
                                    <span>{product.grade}</span>
                                  </>
                                )}
                                <span className="h-2.5 w-px bg-slate-300 inline-block" />
                                <span>{product.unit} ({itemWeightTons.toFixed(2)} Tons)</span>
                              </div>
                              <div className="text-xs font-medium text-slate-900 mt-1">
                                ₹{rate.toLocaleString('en-IN')} <span className="text-[10px] font-normal text-slate-400">/ {product.unit}</span>
                                {rate < product.price && <span className="ml-2 text-emerald-700">Promotional price</span>}
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center justify-between sm:justify-end gap-5 shrink-0 pt-2 sm:pt-0 border-t sm:border-t-0 border-slate-200/60">
                            <div className="flex items-center bg-white rounded-xl shadow-2xs p-1">
                              <button
                                onClick={() => onUpdateQuantity(product.id, item.quantity - 1)}
                                disabled={item.quantity <= product.moq}
                                className="h-7 w-7 rounded-lg flex items-center justify-center text-slate-600 hover:text-[#FF6500] hover:bg-slate-50 transition-colors cursor-pointer"
                                title="Decrease quantity"
                              >
                                <FaMinus className="h-2.5 w-2.5" />
                              </button>
                              <span className="w-9 text-center text-xs font-medium text-slate-900">{item.quantity}</span>
                              <button
                                onClick={() => onUpdateQuantity(product.id, item.quantity + 1)}
                                disabled={item.quantity >= cartQuantityLimit(product)}
                                className="h-7 w-7 rounded-lg flex items-center justify-center text-slate-600 hover:text-[#FF6500] hover:bg-slate-50 transition-colors cursor-pointer"
                                title="Increase quantity"
                              >
                                <FaPlus className="h-2.5 w-2.5" />
                              </button>
                            </div>

                            <div className="text-right min-w-[75px]">
                              <div className="text-sm font-medium text-slate-900">₹{itemTotal.toLocaleString()}</div>
                            </div>

                            <button
                              onClick={() => onRemoveItem(product.id)}
                              className="p-1.5 text-slate-400 hover:text-red-600 transition-colors cursor-pointer rounded-lg hover:bg-red-50"
                              title="Remove item"
                            >
                              <FaTrashCan className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                      );
                    })}
                    <div className="mt-auto flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-slate-100 pt-3 text-xs text-slate-500">
                      <span>Materials: <strong className="font-medium text-slate-900">{cartItems.length}</strong></span>
                      <span>Total weight: <strong className="font-medium text-slate-900">{totalWeightKg.toLocaleString('en-IN')} kg</strong></span>
                    </div>
                  </div>
                )}
              </div>

              <div className="order-2 lg:order-3 lg:col-span-7 xl:col-span-8 self-start rounded-3xl bg-white p-5 shadow-sm sm:p-7">
                <div className="flex items-start gap-3">
                  <div className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-orange-50 text-[#FF6500]"><FaTruckFast className="h-4 w-4" /></div>
                  <div className="space-y-1">
                    <h2 className="text-base font-medium text-slate-900">Delivery vehicle</h2>
                    <p className="text-xs leading-relaxed text-slate-600">A suitable vehicle is recommended using your order weight. Delivery charges and serviceability are calculated after you provide the site address.</p>
                  </div>
                </div>
              </div>

            </div>

            <div className="order-3 lg:order-2 lg:col-span-5 xl:col-span-4 min-w-0">
              
              <div className="h-full bg-white p-5 sm:p-7 rounded-3xl shadow-sm space-y-5">
                <div className="flex items-center justify-between border-b border-slate-100 pb-4">
                  <div className="min-w-0 flex-1 pr-2">
                    <h3 className="font-medium text-base sm:text-lg text-slate-900 tracking-tight">Order Cost Summary</h3>
                    <p className="text-xs text-slate-500 font-normal mt-0.5">Material prices are confirmed at checkout</p>
                  </div>
                  <div className="h-10 w-10 rounded-2xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
                    <FaReceipt className="h-4.5 w-4.5" />
                  </div>
                </div>

                <div className="space-y-3.5">
                  <div className="flex justify-between text-xs text-slate-600">
                    <span>Estimated materials subtotal ({cartItems.length} items)</span>
                    <span className="font-medium text-slate-900">₹{subtotalPrice.toLocaleString()}</span>
                  </div>
                  <p className="text-xs leading-relaxed text-slate-500">Delivery charges and the tax estimate are calculated at checkout after the delivery site is entered.</p>
                </div>

                {isOverload && (
                  <div className="p-3 rounded-2xl bg-red-50 text-red-700 text-xs font-medium">
                    This order exceeds the current 25-tonne delivery limit. Please reduce the quantity.
                  </div>
                )}

                <Button
                  variant="primary"
                  size="md"
                  disabled={cartItems.length === 0 || isOverload}
                  onClick={onProceedToCheckout}
                  icon={<FaArrowRight className="h-3.5 w-3.5" />}
                  className="w-full py-3 sm:py-3.5"
                >
                  Proceed to Checkout &amp; Address
                </Button>

                <div className="text-center text-[11px] text-slate-400 font-normal pt-1">
                  Delivery and payment details are confirmed at the next step.
                </div>
              </div>

            </div>

          </div>
        </div>
      </div>
  );
};
