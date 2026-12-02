'use client';

import { Suspense, useState, useEffect } from 'react';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import {
  FaBoxesStacked,
  FaChevronRight,
  FaCircleCheck,
  FaShieldHalved,
  FaArrowLeft,
  FaMinus,
  FaPlus,
  FaCartPlus,
  FaBagShopping,
  FaStar,
  FaLocationDot,
  FaClock,
  FaBuilding,
  FaPhone,
  FaFileLines,
  FaEye
} from 'react-icons/fa6';
import { ApiError, buyerApi, getMediaUrl } from '../../../lib/api';
import { availablePromotions, cartQuantityLimit, unitPrice } from '../../../lib/pricing';
import { BoqQuoteModal } from '../../../components/buyer/BoqQuoteModal';
import { QuantityInput } from '../../../components/buyer/QuantityInput';
import { useAppContext } from '../../../context/AppContext';
import type { ProductDetailResponse } from '../../../types/buyer';

export default function ProductDetailPage() {
  return <Suspense fallback={<p className="p-6 text-sm text-slate-500">Loading material…</p>}><ProductDetail /></Suspense>;
}

function ProductDetail() {
  const params = useParams();
  const router = useRouter();
  const promotionId = useSearchParams().get('promotion');
  const productId = params?.id as string;

  const { addToCart, showToast, currentCart, user, authLoading, isAuthModalOpen, setIsAuthModalOpen } = useAppContext();

  const [loading, setLoading] = useState(true);
  const [productData, setProductData] = useState<ProductDetailResponse | null>(null);
  const [quantity, setQuantity] = useState<number>(1);
  const [quoteOpen, setQuoteOpen] = useState(false);
  const [quoteAfterSignIn, setQuoteAfterSignIn] = useState(false);

  useEffect(() => {
    if (!quoteAfterSignIn || isAuthModalOpen || authLoading) return;
    if (user.isLoggedIn) setQuoteOpen(true);
    setQuoteAfterSignIn(false);
  }, [quoteAfterSignIn, isAuthModalOpen, authLoading, user.isLoggedIn]);

  useEffect(() => {
    if (!productId) return;

    let isMounted = true;
    let fetching = false;
    let firstLoad = true;
    setLoading(true);

    async function loadProduct() {
      if (fetching || (!firstLoad && document.hidden)) return;
      fetching = true;
      try {
        const detail = await buyerApi.getProduct(productId);
        if (isMounted) {
          const promotion = availablePromotions(detail.product).find(deal => deal.id === promotionId);
          setProductData(detail);
          if (firstLoad) setQuantity(promotion?.minQuantity ?? detail.product.moq);
        }
      } catch (error) {
        if (isMounted && (firstLoad || (error instanceof ApiError && error.status === 404))) setProductData(null);
      } finally {
        fetching = false;
        firstLoad = false;
        if (isMounted) setLoading(false);
      }
    }

    loadProduct();
    const interval = window.setInterval(loadProduct, 30000);
    const onVisibilityChange = () => { if (!document.hidden) void loadProduct(); };
    document.addEventListener('visibilitychange', onVisibilityChange);

    return () => {
      isMounted = false;
      window.clearInterval(interval);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [productId, promotionId]);

  const [promotionClock, setPromotionClock] = useState(Date.now);
  const nextExpiry = productData?.product.promotions?.map(deal => Date.parse(deal.expiresAt))
    .filter(expiry => expiry > promotionClock).sort((a, b) => a - b)[0];

  useEffect(() => {
    if (!nextExpiry) return;
    const timer = setTimeout(() => setPromotionClock(Date.now()), Math.min(nextExpiry - Date.now() + 1, 2147483647));
    return () => clearTimeout(timer);
  }, [nextExpiry, promotionClock]);

  const product = productData?.product;
  const merchant = productData?.merchant;
  const category = productData?.category;
  const relatedProducts = productData?.relatedProducts || [];
  const cartQuantity = currentCart.find(item => item.product.id === product?.id)?.quantity ?? 0;
  const orderableQuantity = product ? Math.max(0, cartQuantityLimit(product) - cartQuantity) : 0;
  const minimumToAdd = cartQuantity > 0 ? 1 : (product?.moq || 1);

  useEffect(() => {
    if (!product || orderableQuantity < minimumToAdd) return;
    setQuantity(previous => Math.min(orderableQuantity, Math.max(minimumToAdd, previous)));
  }, [product, orderableQuantity, minimumToAdd]);

  const handleQuantityChange = (delta: number) => {
    if (!product) return;
    setQuantity((prev) => Math.min(orderableQuantity, Math.max(minimumToAdd, prev + delta)));
  };

  const handleAddToCart = (): boolean => {
    if (!product) return false;
    return addToCart(product, quantity, merchant);
  };

  const handleBuyNow = () => {
    if (handleAddToCart()) {
      router.push('/checkout');
    }
  };

  const handleDirectQuote = () => {
    if (authLoading) return;
    if (!user.isLoggedIn) {
      setQuoteAfterSignIn(true);
      setIsAuthModalOpen(true);
      return;
    }
    setQuoteOpen(true);
  };

  if (loading) {
    return (
      <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
        <div className="h-6 w-64 bg-slate-200 rounded-xl animate-pulse" />
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 sm:gap-8">
          <div className="lg:col-span-6 space-y-4">
            <div className="h-80 sm:h-96 w-full bg-slate-200 rounded-3xl animate-pulse" />
            <div className="h-40 bg-white rounded-3xl p-6 shadow-xs animate-pulse" />
          </div>
          <div className="lg:col-span-6 space-y-4">
            <div className="h-8 w-3/4 bg-slate-200 rounded-xl animate-pulse" />
            <div className="h-10 w-1/2 bg-slate-200 rounded-xl animate-pulse" />
            <div className="h-48 bg-white rounded-3xl p-6 shadow-xs animate-pulse" />
            <div className="h-32 bg-white rounded-3xl p-6 shadow-xs animate-pulse" />
          </div>
        </div>
      </div>
    );
  }

  if (!product) {
    return (
      <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 text-center space-y-4">
        <FaBoxesStacked className="h-12 w-12 text-slate-300 mx-auto" />
        <h2 className="text-xl font-medium text-slate-900">Material Not Found</h2>
        <p className="text-sm text-slate-500">We couldn't find this material. Browse our products to find what you need.</p>
        <button
          onClick={() => router.push('/')}
          className="px-5 py-2.5 rounded-xl bg-[#FF6500] text-white text-sm font-medium shadow-xs hover:bg-[#e05900] transition-colors cursor-pointer"
        >
          Return to Marketplace Home
        </button>
      </div>
    );
  }

  const price = unitPrice(product, cartQuantity + quantity);
  const promotions = availablePromotions(product);
  const canAdd = Boolean(merchant?.verified && quantity >= minimumToAdd && quantity <= orderableQuantity);
  const basePriceTotal = price * quantity;
  const gstAmount = Math.round(basePriceTotal * 18) / 100;
  const grandTotal = basePriceTotal + gstAmount;

  return (
    <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4 sm:py-6 space-y-6 sm:space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs sm:text-sm font-medium text-slate-500">
        <div className="flex items-center gap-1.5 flex-wrap">
          <Link href="/" className="hover:text-[#FF6500] transition-colors">
            Home
          </Link>
          <FaChevronRight className="h-2.5 w-2.5 text-slate-400" />
          <Link href="/catalog" className="hover:text-[#FF6500] transition-colors">
            Wholesale Materials
          </Link>
          <FaChevronRight className="h-2.5 w-2.5 text-slate-400" />
          <span className="text-[#FF6500] uppercase tracking-wider">{product.category}</span>
          <FaChevronRight className="h-2.5 w-2.5 text-slate-400" />
          <span className="text-slate-900 font-medium truncate max-w-[200px] sm:max-w-[300px]">
            {product.title}
          </span>
        </div>

        <button
          onClick={() => router.back()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium shadow-xs cursor-pointer transition-colors"
        >
          <FaArrowLeft className="h-3 w-3 text-slate-400" />
          <span>Back to Materials</span>
        </button>
      </div>

      <div className="grid w-full grid-cols-1 gap-4 lg:grid-cols-2 lg:gap-x-8 lg:gap-y-4 lg:items-stretch">
        <div className="space-y-4 lg:contents">
          <div className="flex h-full min-w-0 flex-col gap-4 rounded-3xl bg-white p-4 shadow-xs sm:p-6 lg:order-1">
            <div className="relative h-72 min-h-72 w-full flex-1 overflow-hidden rounded-2xl bg-slate-50 sm:min-h-96">
              <img
                src={getMediaUrl(product.image)}
                alt={product.title}
                className="absolute inset-0 h-full w-full object-cover"
              />
              <div className="absolute top-3 left-3 flex items-center gap-2">
                <span className="px-3 py-1 rounded-xl bg-white/95 text-slate-900 text-xs font-medium shadow-xs backdrop-blur-xs">
                  {product.brand}
                </span>
                <span className="px-3 py-1 rounded-xl bg-emerald-600 text-white text-xs font-medium shadow-xs flex items-center gap-1">
                  <FaCircleCheck className="h-3 w-3 text-white" />
                  <span>Stock listed</span>
                </span>
              </div>

            </div>

            <div className="grid grid-cols-3 gap-2 pt-1 text-center">
              <div className="bg-slate-50 rounded-2xl p-2.5">
                <div className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">Unit Weight</div>
                <div className="text-xs sm:text-sm font-medium text-slate-900 mt-0.5">{product.weightKg} KG</div>
              </div>
              <div className="bg-slate-50 rounded-2xl p-2.5">
                <div className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">Min. Order</div>
                <div className="text-xs sm:text-sm font-medium text-slate-900 mt-0.5">{product.moq} {product.unit}</div>
              </div>
              <div className="bg-slate-50 rounded-2xl p-2.5">
                <div className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">Tax estimate</div>
                <div className="text-xs sm:text-sm font-medium text-slate-700 mt-0.5">18% estimate</div>
              </div>
            </div>
          </div>

          <div className="bg-white rounded-3xl shadow-xs p-5 sm:p-6 space-y-3.5 lg:order-3 lg:self-start">
            <h3 className="text-sm sm:text-base font-medium text-slate-900 flex items-center gap-2">
              <FaFileLines className="h-4 w-4 text-[#FF6500]" />
              <span>Technical Specifications &amp; Quality Parameters</span>
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
              <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50">
                <span className="text-slate-500 font-normal">Material Category</span>
                <span className="font-medium text-slate-900 capitalize">{product.category}</span>
              </div>
              <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50">
                <span className="text-slate-500 font-normal">Manufacturer Brand</span>
                <span className="font-medium text-slate-900">{product.brand}</span>
              </div>
              {product.grade && (
                <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50">
                  <span className="text-slate-500 font-normal">Grade Specification</span>
                  <span className="font-medium text-slate-900">{product.grade}</span>
                </div>
              )}
              {product.gauge && (
                <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50">
                  <span className="text-slate-500 font-normal">Gauge / Dimension</span>
                  <span className="font-medium text-slate-900">{product.gauge}</span>
                </div>
              )}
              <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50">
                <span className="text-slate-500 font-normal">Packaging Unit</span>
                <span className="font-medium text-slate-900">{product.weightSpec}</span>
              </div>
              <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50">
                <span className="text-slate-500 font-normal">Delivery Lead Time</span>
                <span className="font-medium text-slate-900">Subject to availability</span>
              </div>
            </div>
          </div>
        </div>

        <div className="space-y-4 lg:contents">
          <div className="flex h-full min-w-0 flex-col justify-between gap-4 px-1 py-4 sm:px-2 sm:py-6 lg:order-2 lg:px-0">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <span className="text-xs font-medium text-[#FF6500] uppercase tracking-wider">
                  {product.category}
                </span>
                <span className="h-2.5 w-px bg-slate-300 inline-block" />
                <span className="text-xs font-medium text-slate-500">
                  Product #{product.id}
                </span>
              </div>

              <h1 className="text-xl sm:text-2xl lg:text-3xl font-medium text-slate-900 tracking-tight leading-snug">
                {product.title}
              </h1>

              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 font-medium pt-1">
                <span className="text-slate-700">{product.brand}</span>
                <span className="h-2.5 w-px bg-slate-300 inline-block" />
                <span>{product.weightSpec}</span>
                <span className="h-2.5 w-px bg-slate-300 inline-block" />
                {product.stockQty != null && <span className="font-medium">
                  {product.stockQty > 0 ? `${product.stockQty.toLocaleString('en-IN')} units in stock` : 'Out of stock'}
                </span>}
              </div>
            </div>

            <div className="bg-slate-50/80 rounded-2xl p-4 sm:p-5 space-y-2">
              <div className="flex items-baseline justify-between gap-2">
                <div>
                  <div className="text-xs font-medium text-slate-500">{price < product.price ? 'Promotional Price' : 'Wholesale Price'}</div>
                  <div className="flex items-baseline gap-1.5 mt-0.5">
                    <span className="text-2xl sm:text-3xl font-medium text-slate-900">
                      ₹{price.toLocaleString('en-IN')}
                    </span>
                    <span className="text-sm font-normal text-slate-500">
                      / {product.unit}
                    </span>
                  </div>
                  {price < product.price && <span className="text-xs text-slate-500 line-through">₹{product.price.toLocaleString('en-IN')}</span>}
                </div>

                <div className="text-right">
                  <div className="text-xs font-medium text-slate-400">Estimated with 18% tax</div>
                  <div className="text-sm sm:text-base font-medium text-slate-800">
                    ₹{(Math.round(price * 118) / 100).toLocaleString('en-IN')} / {product.unit}
                  </div>
                </div>
              </div>
              {promotions.map(deal => (
                <p key={deal.id} className="text-xs font-medium text-emerald-700">
                  ₹{deal.dealRate.toLocaleString('en-IN')} / {product.unit} for {deal.minQuantity}+ units. Ends {new Date(deal.expiresAt).toLocaleString('en-IN')}.
                </p>
              ))}
              {promotionId && !promotions.some(deal => deal.id === promotionId) && (
                <p className="text-xs text-slate-600">This promotion is no longer available.</p>
              )}

              <div className="pt-2 border-t border-slate-200/80 flex items-center justify-between text-xs text-slate-500">
                <span>Minimum Order Quantity (MOQ):</span>
                <span className="font-medium text-slate-900">{product.moq} {product.unit}</span>
              </div>
            </div>

            <div className="space-y-3 pt-2">
              <div className="flex items-center justify-between">
                <label className="text-xs sm:text-sm font-medium text-slate-900">
                  Select Order Quantity ({product.unit}s)
                </label>
                <span className="text-xs text-slate-500">
                  Total Weight: <span className="font-medium text-slate-800">{(product.weightKg * quantity).toLocaleString()} KG</span>
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-[minmax(10rem,12rem)_minmax(0,1fr)] items-center gap-3">
                <div className="grid grid-cols-[2.75rem_minmax(0,1fr)_2.75rem] items-center gap-1">
                  <button
                    onClick={() => handleQuantityChange(-1)}
                    type="button"
                    aria-label="Decrease order quantity"
                    disabled={quantity <= minimumToAdd || orderableQuantity < minimumToAdd}
                    className="h-11 w-11 rounded-xl bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed text-slate-700 flex items-center justify-center transition-all cursor-pointer shadow-xs"
                  >
                    <FaMinus className="h-3 w-3" />
                  </button>
                  <QuantityInput
                    aria-label="Order quantity"
                    min={minimumToAdd}
                    max={Math.max(minimumToAdd, orderableQuantity)}
                    value={quantity}
                    onCommit={setQuantity}
                  />
                  <button
                    onClick={() => handleQuantityChange(1)}
                    type="button"
                    aria-label="Increase order quantity"
                    disabled={quantity >= orderableQuantity}
                    className="h-11 w-11 rounded-xl bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed text-slate-700 flex items-center justify-center transition-all cursor-pointer shadow-xs"
                  >
                    <FaPlus className="h-3 w-3" />
                  </button>
                </div>

                <div className="flex-1 bg-slate-50 rounded-2xl px-4 py-2 flex items-center justify-between text-xs">
                  <div>
                    <div className="text-[11px] font-medium text-slate-500 uppercase tracking-wider">Estimated Total</div>
                    <div className="text-base sm:text-lg font-medium text-[#FF6500]">₹{grandTotal.toLocaleString()}</div>
                  </div>
                  <div className="text-right text-[11px] text-slate-500">
                    <div>Base: ₹{basePriceTotal.toLocaleString()}</div>
                    <div>Estimated tax: ₹{gstAmount.toLocaleString()}</div>
                  </div>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2">
              <button
                onClick={handleAddToCart}
                disabled={!canAdd}
                className="w-full py-3 px-4 rounded-2xl bg-slate-100 hover:bg-slate-200 text-slate-900 font-medium text-xs sm:text-sm flex items-center justify-center gap-2 shadow-xs transition-all cursor-pointer disabled:opacity-40"
              >
                <FaCartPlus className="h-4 w-4 text-[#FF6500]" />
                <span>Add to Cart</span>
              </button>

              <button
                onClick={handleBuyNow}
                disabled={!canAdd}
                className="w-full py-3 px-4 rounded-2xl bg-[#FF6500] hover:bg-[#e05900] text-white font-medium text-xs sm:text-sm flex items-center justify-center gap-2 shadow-md shadow-orange-500/20 transition-all cursor-pointer disabled:opacity-40"
              >
                <FaBagShopping className="h-4 w-4" />
                <span>Buy Now</span>
              </button>
            </div>
            {cartQuantity > 0 && <p className="text-xs text-slate-600">{cartQuantity} already in your cart. {orderableQuantity > 0 ? `${orderableQuantity} more available to add.` : 'No more stock is available.'}</p>}
            {orderableQuantity < minimumToAdd && cartQuantity === 0 && <p className="text-xs text-rose-700">Not enough stock to meet the minimum order of {minimumToAdd}.</p>}
            {!merchant?.verified && <p className="text-xs text-rose-700">This material is unavailable from a verified store.</p>}
          </div>

          {merchant && (
            <div className="bg-white rounded-3xl shadow-xs p-5 sm:p-6 space-y-3.5 lg:order-4 lg:self-start">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="relative shrink-0">
                    <div className="h-12 w-12 rounded-2xl bg-slate-900 text-white font-medium text-base flex items-center justify-center shadow-xs">
                      {merchant.name.charAt(0)}
                    </div>
                    {merchant.verified && (
                      <span className="absolute -bottom-1 -right-1 h-5 w-5 rounded-lg bg-emerald-500 flex items-center justify-center shadow-xs">
                        <FaShieldHalved className="h-3 w-3 text-white" />
                      </span>
                    )}
                  </div>

                  <div>
                    <div className="flex items-center gap-1.5">
                      <h3 className="font-medium text-sm sm:text-base text-slate-900">
                        {merchant.name}
                      </h3>
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5 font-normal flex items-center gap-1">
                      <FaBuilding className="h-3 w-3 text-slate-400 shrink-0" />
                      <span className="truncate max-w-[200px] sm:max-w-[260px]">{merchant.address}</span>
                    </p>
                  </div>
                </div>

                <span className="flex items-center gap-1 px-2.5 py-1 rounded-xl bg-slate-50 text-slate-800 text-xs font-medium shrink-0">
                  <FaStar className="h-3 w-3 text-amber-400" />
                  {merchant.rating}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="bg-slate-50 rounded-xl p-2.5 flex items-center gap-2">
                  <FaLocationDot className="h-3.5 w-3.5 text-[#FF6500] shrink-0" />
                  <div>
                    <div className="text-[11px] font-medium text-slate-400">Cluster Distance</div>
                    <div className="font-medium text-slate-800">{merchant.distanceKm} KM Away</div>
                  </div>
                </div>

                <div className="bg-slate-50 rounded-xl p-2.5 flex items-center gap-2">
                  <FaClock className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                  <div>
                    <div className="text-[11px] font-medium text-slate-400">Estimated Delivery</div>
                    <div className="font-medium text-slate-800">{merchant.deliveryEtaMinutes} Minutes</div>
                  </div>
                </div>
              </div>

                <button
                  onClick={handleDirectQuote}
                  className="w-full py-2.5 rounded-xl bg-slate-50 hover:bg-slate-100 text-slate-800 text-xs font-medium flex items-center justify-center gap-2 transition-colors cursor-pointer"
                >
                  <FaPhone className="h-3 w-3 text-[#FF6500]" />
                  <span>Request Custom Bulk Quote from Merchant</span>
                </button>
            </div>
          )}
        </div>
      </div>

      {relatedProducts.length > 0 && (
        <section className="space-y-3 sm:space-y-4 pt-4 sm:pt-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-[#FF6500]">
                Related Materials
              </p>
              <h2 className="text-lg sm:text-xl font-medium text-slate-900 tracking-tight">
                Alternative Brands &amp; Materials in {category?.title || product.category}
              </h2>
            </div>

            <Link
              href="/catalog"
              className="text-xs sm:text-sm font-medium text-slate-700 hover:text-[#FF6500] transition-colors flex items-center gap-1"
            >
              <span>View All</span>
              <FaChevronRight className="h-3 w-3" />
            </Link>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 sm:gap-4">
            {relatedProducts.map((rel) => (
              <div
                key={rel.id}
                onClick={() => router.push(`/product/${rel.id}`)}
                className="group bg-white rounded-3xl shadow-xs hover:shadow-md transition-all duration-300 flex flex-col justify-between overflow-hidden cursor-pointer"
              >
                <div className="relative h-40 w-full bg-slate-100 overflow-hidden">
                  <img
                    src={getMediaUrl(rel.image)}
                    alt={rel.title}
                    className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                  />
                  <div className="absolute top-2.5 left-2.5">
                    <span className="text-[11px] font-medium px-2 py-0.5 rounded-lg bg-white/95 text-slate-800 shadow-xs">
                      {rel.brand}
                    </span>
                  </div>
                </div>

                <div className="p-3.5 flex-1 flex flex-col justify-between space-y-2">
                  <div>
                    <h3 className="font-medium text-xs sm:text-sm text-slate-900 line-clamp-2 group-hover:text-[#FF6500] transition-colors">
                      {rel.title}
                    </h3>
                    <p className="text-[11px] text-slate-400 mt-0.5">{rel.weightSpec}</p>
                  </div>

                  <div className="pt-2 border-t border-slate-100 flex items-center justify-between">
                    <div>
                      <span className="text-sm sm:text-base font-medium text-slate-900">
                        ₹{rel.price.toLocaleString()}
                      </span>
                      <span className="text-xs text-slate-400 font-normal"> / {rel.unit}</span>
                    </div>

                    <span className="h-7 w-7 rounded-xl bg-slate-100 text-slate-700 flex items-center justify-center group-hover:bg-[#FF6500] group-hover:text-white transition-colors">
                      <FaEye className="h-3 w-3" />
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
      <BoqQuoteModal isOpen={quoteOpen} onClose={() => setQuoteOpen(false)} onSuccess={() => showToast('Quote request submitted')}
        initialMerchantId={merchant?.id} initialMaterials={`${product.title} — ${quantity} × ${product.unit}`} />
    </div>
  );
}
