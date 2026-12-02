'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  FaChevronLeft,
  FaLocationDot,
  FaTruckFast,
  FaCircleCheck,
  FaCreditCard,
  FaLock,
  FaArrowRight,
  FaShieldHalved,
  FaSpinner,
  FaXmark,
  FaBolt,
  FaCheck,
  FaChevronRight
} from 'react-icons/fa6';
import { HardwareMerchant, CartItem, LocationState, OrderCalculation } from '../../types/buyer';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { Modal } from '../ui/Modal';
import { buyerApi, paymentApi, apiClient, ApiError, type DevelopmentTaxScenario } from '../../lib/api';
import { useAppContext } from '../../context/AppContext';
import { PageBanner } from './PageBanner';

interface CheckoutPageProps {
  merchant: HardwareMerchant;
  cartItems: CartItem[];
  location: LocationState;
  onBackToCart: () => void;
  onPlaceOrderSuccess: (orderId: string) => void;
}

const PAYMENT_OPTIONS = {
  'Cash on Unloading': { icon: FaTruckFast, title: 'Cash on Unloading', description: 'Pay the driver after you inspect the materials at your site.' },
  'Online Payment (Razorpay)': { icon: FaCreditCard, title: 'Pay online with Razorpay', description: 'Choose an available payment option in Razorpay Checkout.' },
} as const;

type PaymentMethod = keyof typeof PAYMENT_OPTIONS;

function testRateBps(value: string): number | null {
  if (!/^\d{1,3}(?:\.\d{1,2})?$/.test(value)) return null;
  const [whole, fraction = ''] = value.split('.');
  const rate = Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
  return rate <= 10000 ? rate : null;
}

export const CheckoutPage: React.FC<CheckoutPageProps> = ({
  merchant,
  cartItems,
  location,
  onBackToCart,
  onPlaceOrderSuccess
}) => {
  const { user, authLoading, setIsAuthModalOpen, setLocation } = useAppContext();
  const [paymentOptions, setPaymentOptions] = useState<PaymentMethod[] | null>(null);
  const [selectedPaymentMethod, setSelectedPaymentMethod] = useState<PaymentMethod | null>(null);
  const [paymentOptionsError, setPaymentOptionsError] = useState('');
  const paymentMethod = selectedPaymentMethod ?? paymentOptions?.[0];
  const [isPlacingOrder, setIsPlacingOrder] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [quote, setQuote] = useState<OrderCalculation | null>(null);
  const [quoteError, setQuoteError] = useState('');
  const [isLoadingQuote, setIsLoadingQuote] = useState(false);
  const [quoteAttempt, setQuoteAttempt] = useState(0);
  const [testTaxEnabled, setTestTaxEnabled] = useState(false);
  const [testSupplyState, setTestSupplyState] = useState('');
  const [testTreatment, setTestTreatment] = useState<'' | DevelopmentTaxScenario['taxTreatment']>('');
  const [testFreightRate, setTestFreightRate] = useState('');
  const [recoverableOrder, setRecoverableOrder] = useState<{ orderId: string; status: string; key: string } | null>(null);
  const checkoutAttempts = useRef(new Map<string, string>());
  const submittingOrder = useRef(false);

  const [showRazorpayModal, setShowRazorpayModal] = useState(false);
  const [razorpayOrderData, setRazorpayOrderData] = useState<{
    orderId: string;
    razorpayOrderId: string;
    amount: number;
    keyId: string;
  } | null>(null);
  const [isVerifyingPayment, setIsVerifyingPayment] = useState(false);
  const [paymentVerifiedSuccess, setPaymentVerifiedSuccess] = useState(false);

  useEffect(() => {
    let active = true;
    buyerApi.getPaymentMethods().then((methods) => {
      if (active) setPaymentOptions(methods.filter((method): method is PaymentMethod => Object.hasOwn(PAYMENT_OPTIONS, method)));
    }).catch(() => {
      if (active) {
        setPaymentOptions([]);
        setPaymentOptionsError('Could not load payment methods. Reload this page to try again.');
      }
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!user.email || !apiClient.getToken()) return;
    let active = true;
    try {
      const saved = JSON.parse(sessionStorage.getItem('materialhub_checkout_attempt') || 'null');
      if (saved?.email === user.email && saved?.key) {
        buyerApi.recoverCheckout(saved.key).then(order => {
          if (active) setRecoverableOrder({ ...order, key: saved.key });
        }).catch(() => {});
      }
    } catch { /* Storage may be unavailable. */ }
    return () => { active = false; };
  }, [user.email]);

  const { coordinates } = location;
  const craneNeeded = location.siteConstraints?.craneNeeded ?? false;
  const hasDeliveryAddress = location.address.trim().length > 0 && /^[1-9]\d{5}$/.test(location.pinCode.trim());
  const testRate = testRateBps(testFreightRate);
  const testTaxValid = !testTaxEnabled || (/^\d{2}$/.test(testSupplyState) && !!testTreatment && testRate !== null);
  const makeTestScenario = useCallback((): DevelopmentTaxScenario | undefined => {
    if (!testTaxEnabled || !testTreatment || testRate === null || !/^\d{2}$/.test(testSupplyState)) return undefined;
    return { placeOfSupplyStateCode: testSupplyState, taxTreatment: testTreatment, freightTaxRateBps: testRate };
  }, [testTaxEnabled, testTreatment, testRate, testSupplyState]);
  const activeScenario = makeTestScenario();
  const savedScenario = quote?.taxDetails?.scenario;
  const quoteMatches = !!quote && (testTaxEnabled
    ? quote.taxCalculation === 'development_scenario' && !!quote.taxFingerprint && !!activeScenario &&
      savedScenario?.placeOfSupplyStateCode === activeScenario.placeOfSupplyStateCode &&
      savedScenario.taxTreatment === activeScenario.taxTreatment && savedScenario.freightTaxRateBps === activeScenario.freightTaxRateBps
    : quote.taxCalculation === 'legacy_estimate');
  const calculateQuote = useCallback(() => buyerApi.calculateOrder({
    merchantId: merchant.id,
    pincode: location.pinCode || undefined,
    deliveryAddress: location.address || undefined,
    items: cartItems.map(item => ({ productId: item.product.id, quantity: item.quantity })),
    craneNeeded,
    deliveryLatitude: coordinates?.lat,
    deliveryLongitude: coordinates?.lng,
    developmentTaxScenario: makeTestScenario(),
  }), [cartItems, coordinates?.lat, coordinates?.lng, craneNeeded, merchant.id, location.address, location.pinCode, makeTestScenario]);

  useEffect(() => {
    if (!cartItems.length || !hasDeliveryAddress || !testTaxValid) {
      setQuote(null);
      setQuoteError(testTaxEnabled && !testTaxValid ? 'Complete the test tax assumptions to calculate the quote.' : '');
      setIsLoadingQuote(false);
      return;
    }
    let current = true;
    setQuote(null);
    setQuoteError('');
    setIsLoadingQuote(true);
    calculateQuote()
      .then(value => { if (current) setQuote(value); })
      .catch((err: Error) => { if (current) setQuoteError(err.message); })
      .finally(() => { if (current) setIsLoadingQuote(false); });
    return () => { current = false; };
  }, [calculateQuote, cartItems.length, hasDeliveryAddress, quoteAttempt, testTaxEnabled, testTaxValid]);

  const totalWeightTons = (quote?.totalWeightKg ?? 0) / 1000;

  const loadRazorpayScript = (): Promise<boolean> => {
    return new Promise((resolve) => {
      if (typeof window === 'undefined') return resolve(false);
      if ((window as any).Razorpay) return resolve(true);
      const script = document.createElement('script');
      script.src = 'https://checkout.razorpay.com/v1/checkout.js';
      script.onload = () => resolve(true);
      script.onerror = () => resolve(false);
      document.body.appendChild(script);
    });
  };

  const handleConfirmOrder = async (resume?: { key: string }) => {
    if (submittingOrder.current) return;
    setError(null);
    if (!resume && (!paymentMethod || !quote?.isDeliverable || !quoteMatches || !cartItems.length || !hasDeliveryAddress)) return;

    if (authLoading) return;
    if (!user.isLoggedIn || !apiClient.getToken()) {
      setIsAuthModalOpen(true);
      setError('Sign in to place your order. Your cart is saved, so you can continue here.');
      return;
    }

    submittingOrder.current = true;
    setIsPlacingOrder(true);
    let gatewayOpened = false;

    try {

      const orderData = {
        merchantId: merchant.id,
        items: cartItems.map(item => ({
          productId: item.product.id,
          quantity: item.quantity
        })).sort((left, right) => left.productId.localeCompare(right.productId)),
        deliveryAddress: location.address,
        pincode: location.pinCode,
        deliveryLatitude: location.coordinates?.lat,
        deliveryLongitude: location.coordinates?.lng,
        expectedGrandTotal: quote?.grandTotal,
        ...(testTaxEnabled ? { developmentTaxScenario: makeTestScenario(), expectedTaxFingerprint: quote?.taxFingerprint ?? undefined } : {}),
        siteConstraints: {
          roadWidth: location.siteConstraints?.roadWidth || 'Standard',
          craneNeeded: location.siteConstraints?.craneNeeded || false,
          unloadingTimeSlot: location.siteConstraints?.unloadingTimeSlot || 'Flexible'
        },
        paymentMode: paymentMethod ?? 'Online Payment (Razorpay)'
      };

      const signature = JSON.stringify([user.email, orderData]);
      let checkoutKey = checkoutAttempts.current.get(signature);
      try {
        const saved = JSON.parse(sessionStorage.getItem('materialhub_checkout_attempt') || 'null');
        if (saved?.signature === signature) checkoutKey = saved.key;
      } catch { /* Storage may be unavailable. */ }
      if (!checkoutKey) {
        checkoutKey = crypto.randomUUID();
        checkoutAttempts.current.set(signature, checkoutKey);
      }
      if (!resume) {
        try { sessionStorage.setItem('materialhub_checkout_attempt', JSON.stringify({ signature, key: checkoutKey, email: user.email })); } catch { /* Storage may be unavailable. */ }
      }
      const { orderId: placedId, status } = resume
        ? await buyerApi.recoverCheckout(resume.key)
        : await buyerApi.createOrder(orderData, checkoutKey);
      setRecoverableOrder({ orderId: placedId, status, key: resume?.key ?? checkoutKey });
      if (status === 'cancelled' || status === 'refunded') {
        checkoutAttempts.current.delete(signature);
        try { sessionStorage.removeItem('materialhub_checkout_attempt'); } catch { /* Storage may be unavailable. */ }
        setRecoverableOrder(null);
        setQuoteAttempt(attempt => attempt + 1);
        setError('This order has closed. Review the updated quote before placing a new order.');
        return;
      }

      if (status !== 'pending') {
        onPlaceOrderSuccess(placedId);
        return;
      }

      const paymentOrder: any = await paymentApi.createOrder({
        order_id: placedId,
        currency: 'INR',
        receipt: placedId,
      });

      const keyId = paymentOrder.key_id || 'sim_key_id';

      if (keyId.startsWith('rzp_')) {
        const loaded = await loadRazorpayScript();
        if (loaded && (window as any).Razorpay) {
          const options = {
            key: keyId,
            amount: paymentOrder.amount,
            currency: paymentOrder.currency || 'INR',
            name: 'MaterialHub B2B',
            description: `Order ${placedId} - ${merchant.name}`,
            order_id: paymentOrder.id,
            handler: async (resp: any) => {
              try {
                await paymentApi.verifyPayment({
                  razorpay_order_id: resp.razorpay_order_id,
                  razorpay_payment_id: resp.razorpay_payment_id,
                  razorpay_signature: resp.razorpay_signature
                });
                onPlaceOrderSuccess(placedId);
              } catch (verifyErr: any) {
                setError(verifyErr.message || 'Payment verification failed');
              } finally {
                submittingOrder.current = false;
                setIsPlacingOrder(false);
              }
            },
            modal: {
              ondismiss: () => {
                submittingOrder.current = false;
                setIsPlacingOrder(false);
              },
            },
            prefill: {},
            theme: {
              color: '#FF6500'
            }
          };
          const rzp = new (window as any).Razorpay(options);
          rzp.open();
          gatewayOpened = true;
          return;
        }
        throw new Error('Razorpay Checkout could not load. Retry this order.');
      }

      setRazorpayOrderData({
        orderId: placedId,
        razorpayOrderId: paymentOrder.id,
        amount: paymentOrder.amount / 100,
        keyId
      });
      setShowRazorpayModal(true);

    } catch (err: any) {
      if (err instanceof ApiError && err.status === 409) {
        setQuoteAttempt(attempt => attempt + 1);
      }
      setError(err.message || 'Failed to place order. Please try again.');
      console.error('Order placement error:', err);
    } finally {
      if (!gatewayOpened) {
        submittingOrder.current = false;
        setIsPlacingOrder(false);
      }
    }
  };

  const handleVerifySimulatedPayment = async () => {
    if (!razorpayOrderData) return;
    setIsVerifyingPayment(true);
    try {
      const simPaymentId = `pay_sim_${Date.now()}`;
      await paymentApi.verifyPayment({
        razorpay_order_id: razorpayOrderData.razorpayOrderId,
        razorpay_payment_id: simPaymentId,
        razorpay_signature: 'sim_verified_signature'
      });
      setPaymentVerifiedSuccess(true);
      setTimeout(() => {
        setShowRazorpayModal(false);
        onPlaceOrderSuccess(razorpayOrderData.orderId);
      }, 1000);
    } catch (err: any) {
      setError(err.message || 'Payment verification failed. Please try again.');
      setShowRazorpayModal(false);
    } finally {
      setIsVerifyingPayment(false);
    }
  };

  return (
    <div className="flex-1 bg-transparent">
      <PageBanner
        onBack={onBackToCart}
        backTitle="Back to Cart"
        breadcrumbs={[
          { label: 'Store Cart', onClick: onBackToCart },
          { label: 'Checkout Confirmation' }
        ]}
        title="Checkout & Site Delivery Confirmation"
        subtitle="Verify your unloading site address, order total, and payment method"
        rightContent={(
          <div className="flex items-center gap-2 bg-white px-3.5 py-2 rounded-2xl shadow-xs text-xs font-medium text-emerald-600">
            <FaLock className="h-3.5 w-3.5 text-emerald-600" />
            <span className="text-slate-800">Review your order details</span>
          </div>
        )}
      />

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-3 sm:pt-4 gsap-reveal-section">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-10 items-start">

            <div className="lg:col-span-7 space-y-5 sm:space-y-6">

              <div className="bg-white p-5 sm:p-7 rounded-3xl shadow-sm space-y-4">
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <div className="flex items-center gap-3 min-w-0 flex-1">
                    <div className="h-10 w-10 rounded-2xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
                      <FaLocationDot className="h-4.5 w-4.5" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <h2 className="text-lg sm:text-2xl font-medium text-slate-900 tracking-tight leading-snug">Delivery Address &amp; Site Details</h2>
                      <p className="text-xs sm:text-sm text-slate-500 font-normal mt-0.5 leading-relaxed">Verified unloading site for heavy logistics</p>
                    </div>
                  </div>

                  {coordinates && <span className="flex items-center gap-1 text-xs font-medium text-emerald-600 shrink-0 ml-2">
                    <FaCircleCheck className="h-3 w-3" /> GPS Pinned
                  </span>}
                </div>

                <div className="p-4 rounded-2xl bg-slate-50/80 space-y-2">
                  <Input label="Delivery address" aria-label="Delivery address" autoComplete="street-address" required
                    value={location.address}
                    onChange={event => setLocation({ ...location, address: event.target.value, coordinates: undefined })} />
                  <Input label="Pincode" aria-label="Pincode" autoComplete="postal-code" inputMode="numeric" maxLength={6} required
                    value={location.pinCode}
                    onChange={event => setLocation({ ...location, pinCode: event.target.value, coordinates: undefined })} />
                  <div className="text-xs text-slate-600 font-normal space-y-1 pt-1.5">
                    <p>Site Access Width: <strong className="font-medium text-slate-800">{location.siteConstraints?.roadWidth || '12ft+ (Standard Truck Access)'}</strong></p>
                  </div>
                </div>
              </div>

              {process.env.NODE_ENV === 'development' && <section className="grid w-full gap-4 rounded-3xl border border-amber-200 bg-amber-50 p-5 sm:p-7">
                <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="text-sm font-medium text-amber-950">Development tax scenario</h3>
                  <p className="text-xs text-amber-900">Test configured SKU rates and explicit assumptions. This does not issue a tax invoice.</p></div>
                  <button type="button" aria-pressed={testTaxEnabled} disabled={isPlacingOrder} onClick={() => setTestTaxEnabled(value => !value)} className="rounded-xl bg-white px-4 py-2 text-xs font-medium text-amber-950 shadow-sm disabled:opacity-50">{testTaxEnabled ? 'Use standard estimate' : 'Test configured tax'}</button></div>
                {testTaxEnabled && <div className="grid w-full grid-cols-1 gap-3 sm:grid-cols-3">
                  <Input label="Place of supply state code" inputMode="numeric" maxLength={2} value={testSupplyState} disabled={isPlacingOrder} onChange={event => setTestSupplyState(event.target.value)} />
                  <Select label="Assumed treatment" value={testTreatment} disabled={isPlacingOrder} placeholder="Select treatment" options={[{ value: 'cgst_sgst', label: 'CGST + SGST' }, { value: 'cgst_utgst', label: 'CGST + UTGST' }, { value: 'igst', label: 'IGST' }]} onChange={value => setTestTreatment(value as DevelopmentTaxScenario['taxTreatment'])} />
                  <Input label="Freight tax rate (%)" inputMode="decimal" value={testFreightRate} disabled={isPlacingOrder} onChange={event => setTestFreightRate(event.target.value)} />
                </div>}
              </section>}

              <div className="bg-white p-5 sm:p-7 rounded-3xl shadow-sm space-y-4">
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <div className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-2xl bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
                      <FaTruckFast className="h-4.5 w-4.5" />
                    </div>
                    <div>
                      <h3 className="font-medium text-sm sm:text-base text-slate-900">Recommended Vehicle &amp; Payload</h3>
                      <p className="text-xs text-slate-500 font-normal">The delivery partner is assigned after your order is confirmed</p>
                    </div>
                  </div>
                </div>

                <div className="p-4 rounded-2xl bg-slate-50/80 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div className="flex items-center gap-3.5">
                    <div className="grid h-16 w-20 shrink-0 place-items-center rounded-xl bg-orange-50 text-[#FF6500]">
                      <FaTruckFast className="h-6 w-6" />
                    </div>
                    <div>
                      <h4 className="font-medium text-xs sm:text-sm text-slate-900">{quote?.recommendedVehicle ?? 'Available after delivery quote'}</h4>
                      <div className="flex items-center gap-2 text-[11px] text-slate-600 font-medium mt-1">
                        <span>Payload: <strong className="text-slate-900">{totalWeightTons.toFixed(2)} Tons</strong></span>
                      </div>
                    </div>
                  </div>

                  {quote && <span className="px-3 py-1.5 rounded-xl bg-white shadow-2xs text-slate-900 text-xs font-medium text-center shrink-0">
                    Freight ₹{quote.deliveryFee.toLocaleString('en-IN')}
                  </span>}
                </div>
              </div>

              <div className="bg-white p-5 sm:p-7 rounded-3xl shadow-sm space-y-4">
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <div className="flex items-center gap-3 min-w-0 flex-1">
                    <div className="h-10 w-10 rounded-2xl bg-orange-50 text-[#FF6500] flex items-center justify-center shrink-0">
                      <FaCreditCard className="h-4.5 w-4.5" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <h2 className="text-lg sm:text-2xl font-medium text-slate-900 tracking-tight leading-snug">Select Payment Method</h2>
                    </div>
                  </div>
                </div>

                {paymentOptions === null && <p role="status" className="text-xs text-slate-600">Loading payment methods…</p>}
                {paymentOptions?.length === 0 && (
                  <p role="alert" className="text-xs text-rose-700">{paymentOptionsError || 'Checkout is temporarily unavailable.'}</p>
                )}
                {paymentOptions && paymentOptions.length > 0 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 pt-1">
                    {paymentOptions.map((method) => {
                      const option = PAYMENT_OPTIONS[method];
                      const Icon = option.icon;
                      return (
                        <button key={method} type="button" aria-pressed={paymentMethod === method}
                          onClick={() => setSelectedPaymentMethod(method)}
                          className={`p-3.5 sm:p-4 rounded-2xl text-left transition-all cursor-pointer ${
                            paymentMethod === method
                              ? 'bg-orange-50/80 shadow-xs ring-1 ring-orange-200'
                              : 'bg-slate-50/60 hover:bg-slate-100/70 shadow-2xs hover:shadow-xs'
                          }`}>
                          <div className="flex items-center justify-between gap-2 mb-1.5">
                            <span className="text-xs font-medium text-slate-900 flex items-center gap-2">
                              <Icon className="h-4 w-4 text-[#FF6500]" />{option.title}
                            </span>
                            {paymentMethod === method && <FaCircleCheck className="h-4 w-4 text-[#FF6500]" />}
                          </div>
                          <p className="text-[11px] text-slate-500">{option.description}</p>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            <div className="lg:col-span-5 space-y-5 lg:sticky lg:top-24 self-start">
              
              <div className="bg-white p-5 sm:p-7 rounded-3xl shadow-sm space-y-5">
                
                <div className="border-b border-slate-100 pb-3.5 space-y-1">
                  <div className="text-[10px] font-medium text-slate-400 uppercase tracking-wider">
                    Fulfillment Depot
                  </div>
                  <h3 className="font-medium text-base text-slate-900">{merchant.name}</h3>
                  <p className="text-xs text-slate-500 font-normal">{merchant.address}</p>
                </div>

                {isLoadingQuote && <p role="status" className="text-xs text-slate-500">Calculating your order total…</p>}
                {cartItems.length > 0 && !hasDeliveryAddress && <p className="text-xs text-slate-500">Enter a delivery address and valid PIN code to calculate the order total.</p>}
                {quoteError && <div className="space-y-2">
                  <p role="alert" className="text-xs text-rose-700">{quoteError}</p>
                  <Button variant="outline" size="sm" onClick={() => setQuoteAttempt(attempt => attempt + 1)}>Recalculate total</Button>
                </div>}
                {quote && !quote.isDeliverable && <p role="alert" className="text-xs text-rose-700">This delivery site is outside the store’s service area.</p>}
                {!cartItems.length && <p className="text-xs text-slate-500">Your cart is empty.</p>}
                {quote && quoteMatches && cartItems.length > 0 && <div className="space-y-3 text-xs">
                  <div className="flex justify-between text-slate-600">
                    <span>Materials Subtotal ({cartItems.length} items)</span>
                    <span className="font-medium text-slate-900">₹{quote.itemsTotal.toLocaleString('en-IN')}</span>
                  </div>

                  <div className="flex justify-between text-slate-600">
                    <span>Freight</span>
                    <span className="font-medium text-slate-900">₹{quote.deliveryFee.toLocaleString('en-IN')}</span>
                  </div>

                  {quote.craneFee > 0 && <div className="flex justify-between text-slate-600">
                    <span>Site Unloading Support</span>
                    <span className="font-medium text-slate-900">₹{quote.craneFee.toLocaleString('en-IN')}</span>
                  </div>}

                  <div className="flex justify-between text-slate-600">
                    <span>Estimated GST</span>
                    <span className="font-medium text-slate-900">₹{quote.gstTotal.toLocaleString('en-IN')}</span>
                  </div>
                  {quote.taxCalculation === 'development_scenario' && <div className="text-xs text-amber-800">Test scenario: {Object.entries(quote.gstBreakdown).filter(([, value]) => value > 0).map(([name, value]) => `${name} ₹${value.toLocaleString('en-IN')}`).join(' · ') || 'No tax'}</div>}

                  <div className="pt-3 border-t border-slate-100 flex items-center justify-between text-sm">
                    <span className="font-medium text-slate-900">Grand Total</span>
                    <div className="text-right">
                      <div className="text-lg sm:text-xl font-medium text-[#FF6500]">
                        ₹{quote.grandTotal.toLocaleString('en-IN')}
                      </div>
                      <div className="text-[10px] text-slate-500 font-medium">Includes estimated tax</div>
                    </div>
                  </div>
                </div>}

                {error && (
                  <div className="mt-4 p-3 rounded-2xl bg-red-50 text-red-700 text-xs font-medium shadow-xs">
                    {error}
                  </div>
                )}

                {recoverableOrder && !['cancelled', 'refunded'].includes(recoverableOrder.status) && (
                  <Button variant="outline" disabled={isPlacingOrder} onClick={() => void handleConfirmOrder(recoverableOrder)}>
                    {recoverableOrder.status === 'pending' ? 'Resume online payment' : 'View submitted order'}
                  </Button>
                )}
                <Button
                  variant="primary"
                  size="md"
                  disabled={Boolean(recoverableOrder && !['cancelled', 'refunded'].includes(recoverableOrder.status)) || authLoading || !paymentMethod || isPlacingOrder || isLoadingQuote || !quote?.isDeliverable || !quoteMatches || !cartItems.length || !hasDeliveryAddress}
                  onClick={() => void handleConfirmOrder()}
                  icon={isPlacingOrder ? <FaSpinner className="h-3.5 w-3.5 animate-spin" /> : <FaArrowRight className="h-3.5 w-3.5" />}
                  className="w-full mt-4 py-3 sm:py-3.5"
                >
                  {isPlacingOrder
                    ? 'Processing Supply Order...'
                    : paymentMethod === 'Cash on Unloading'
                    ? 'Place Order (Cash on Unloading)'
                    : quote ? `Proceed to Pay ₹${quote.grandTotal.toLocaleString('en-IN')}` : 'Proceed to Pay'}
                </Button>

                <div className="text-center text-[11px] text-slate-400 font-normal pt-1">
                  By placing this order, you agree to MaterialHub&apos;s Wholesale B2B Terms &amp; Conditions.
                </div>

              </div>

            </div>

          </div>
        </div>

      {showRazorpayModal && razorpayOrderData && (
        <Modal
          isOpen={showRazorpayModal}
          onClose={() => {
            if (!isVerifyingPayment) setShowRazorpayModal(false);
          }}
          icon={<FaCreditCard className="h-5 w-5" />}
          iconBg="bg-orange-500/15 border border-orange-500/25"
          iconColor="text-[#FF6500]"
          title="Complete Online Payment"
          subtitle={`Merchant: ${merchant.name} Â· Razorpay Secure 256-Bit SSL`}
          maxWidth="md"
        >
          <div className="space-y-4">
            <div className="p-4 rounded-2xl bg-[#141d33] border border-slate-700/60 space-y-2">
              <div className="flex justify-between items-center text-xs text-slate-400">
                <span>Order Reference</span>
                <span className="font-medium text-slate-200">{razorpayOrderData.orderId}</span>
              </div>
              <div className="flex justify-between items-center text-xs text-slate-400">
                <span>Gateway Transaction Ref</span>
                <span className="font-mono text-[11px] text-slate-300">{razorpayOrderData.razorpayOrderId}</span>
              </div>
              <div className="pt-2 border-t border-slate-700/60 flex justify-between items-center">
                <span className="text-sm font-medium text-slate-200">Total Payable</span>
                <span className="text-xl font-medium text-[#FF6500]">
                  ₹{razorpayOrderData.amount.toLocaleString()}
                </span>
              </div>
            </div>

            <div className="p-3.5 rounded-2xl bg-blue-950/40 border border-blue-800/60 text-xs text-blue-200 space-y-1">
              <div className="flex items-center gap-2 font-medium">
                <FaBolt className="h-3.5 w-3.5 text-blue-400" />
                <span>Simulated online payment</span>
              </div>
              <p className="text-[11px] text-blue-300 font-normal leading-relaxed">
                Confirming submits a simulated payment to the development server.
              </p>
            </div>

            {paymentVerifiedSuccess ? (
              <div className="p-4 rounded-2xl bg-emerald-950/40 text-emerald-300 flex items-center justify-center gap-2 text-sm font-medium border border-emerald-800/60">
                <FaCircleCheck className="h-5 w-5 text-emerald-400" />
                <span>Payment Verified Successfully! Redirecting...</span>
              </div>
            ) : (
              <div className="flex items-center justify-end gap-3 pt-3">
                <button
                  type="button"
                  disabled={isVerifyingPayment}
                  onClick={() => setShowRazorpayModal(false)}
                  className="px-5 py-2.5 rounded-xl bg-[#1c2638] hover:bg-[#253248] border border-slate-700/70 text-slate-300 hover:text-white text-xs font-medium transition-all cursor-pointer"
                >
                  Cancel
                </button>

                <Button
                  variant="primary"
                  size="md"
                  disabled={isVerifyingPayment}
                  onClick={handleVerifySimulatedPayment}
                  icon={isVerifyingPayment ? <FaSpinner className="h-3.5 w-3.5 animate-spin" /> : <FaCheck className="h-3.5 w-3.5" />}
                  className="px-6 rounded-xl text-xs font-medium"
                >
                  {isVerifyingPayment ? 'Verifying...' : `Authorize ₹${razorpayOrderData.amount.toLocaleString()}`}
                </Button>
              </div>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
};
