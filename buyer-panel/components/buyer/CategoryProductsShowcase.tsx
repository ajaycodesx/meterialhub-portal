'use client';

import React, { useMemo } from 'react';
import { useRouter } from 'next/navigation';
import {
  FaBoxesStacked,
  FaChevronRight,
  FaCircleCheck,
  FaCartPlus,
  FaEye,
  FaTruckFast
} from 'react-icons/fa6';
import { Product, MaterialCategory, HardwareMerchant } from '../../types/buyer';
import { getMediaUrl } from '../../lib/api';
import { useAppContext } from '../../context/AppContext';
import { PromotionPrice } from './PromotionPrice';

interface CategoryProductsShowcaseProps {
  products: Product[];
  merchants?: HardwareMerchant[];
  categories?: MaterialCategory[];
  selectedCategory?: string | null;
  onSelectCategory?: (categoryId: string) => void;
}

export const CategoryProductsShowcase: React.FC<CategoryProductsShowcaseProps> = ({
  products,
  merchants,
  categories = [],
  selectedCategory,
  onSelectCategory
}) => {
  const router = useRouter();
  const { addToCart, currentCart } = useAppContext();

  const activeCategory = selectedCategory || 'all';
  const filters = [{ id: 'all', title: 'All Materials' }, ...categories];
  const categoryCounts = new Map<string, number>();
  for (const product of products) categoryCounts.set(product.category, (categoryCounts.get(product.category) ?? 0) + 1);

  const handleSelectTab = (catId: string) => {
    if (onSelectCategory) {
      onSelectCategory(catId);
    }
  };

  const filteredProducts = useMemo(() => {
    return products.filter(product => activeCategory === 'all' || product.category === activeCategory);
  }, [products, activeCategory]);

  const handleCardClick = (productId: string) => {
    router.push(`/product/${productId}`);
  };

  const handleAddToCart = (e: React.MouseEvent, product: Product) => {
    e.stopPropagation();
    const addQuantity = product.moq > 0 ? product.moq : 1;
    addToCart(product, addQuantity, merchants?.find((m) => m.id === product.merchantId));
  };

  return (
    <section className="w-full bg-transparent">
      <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-3 sm:space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 text-center sm:text-left items-center sm:items-start">
          <div className="w-full sm:w-auto">
            <p className="text-xs sm:text-sm font-medium uppercase tracking-wider text-[#FF6500] mb-1 sm:mb-1.5 flex items-center justify-center sm:justify-start gap-1.5">
              <FaBoxesStacked className="h-3.5 w-3.5" />
              Direct Wholesale Materials
            </p>
            <h2 className="text-xl sm:text-2xl font-medium text-slate-900 tracking-tight leading-snug">
              Wholesale Materials &amp; Supplies By Category
            </h2>
            <p className="text-xs sm:text-sm text-slate-500 font-normal mt-1 leading-relaxed">
              Choose a category to explore building materials, prices and delivery options.
            </p>
          </div>

          <button
            onClick={() => router.push('/catalog')}
            className="text-xs sm:text-sm font-medium text-slate-700 hover:text-[#FF6500] transition-colors cursor-pointer flex items-center gap-1 shrink-0"
          >
            <span>Explore Full Catalog</span>
            <FaChevronRight className="h-3 w-3" />
          </button>
        </div>

        <div className="flex items-center gap-2 overflow-x-auto pb-1 scrollbar-none pt-1">
          {filters.map((cat) => {
            const isSelected = cat.id === activeCategory;
            const count = cat.id === 'all' ? products.length : categoryCounts.get(cat.id) ?? 0;
            return (
              <button
                key={cat.id}
                onClick={() => handleSelectTab(cat.id)}
                className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-medium shrink-0 transition-all cursor-pointer shadow-xs ${
                  isSelected
                    ? 'bg-[#FF6500] text-white shadow-md shadow-orange-500/20'
                    : 'bg-white hover:bg-slate-50 text-slate-700'
                }`}
              >
                <span>{cat.title}</span>
                <span className={`text-[11px] font-medium ${isSelected ? 'text-white/80' : 'text-slate-400'}`}>
                  {count}
                </span>
              </button>
            );
          })}
        </div>

        {filteredProducts.length === 0 ? (
          <div className="text-center py-12 bg-white rounded-3xl p-6 shadow-xs">
            <FaBoxesStacked className="h-8 w-8 text-slate-300 mx-auto mb-2" />
            <h3 className="text-sm font-medium text-slate-800">No Materials Found in This Category</h3>
            <p className="text-xs text-slate-400 mt-0.5 font-normal">
              Try selecting All Materials or browse our full merchant catalog
            </p>
            <div className="mt-3 flex items-center justify-center gap-2">
              <button
                onClick={() => handleSelectTab('all')}
                className="px-4 py-2 rounded-xl bg-[#FF6500] text-white text-xs font-medium shadow-xs hover:bg-[#e05900] transition-colors"
              >
                View All Materials
              </button>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5 sm:gap-4">
            {filteredProducts.map((product) => (
              <div
                key={product.id}
                onClick={() => handleCardClick(product.id)}
                className="group bg-white rounded-3xl shadow-xs hover:shadow-md transition-all duration-300 flex flex-col justify-between overflow-hidden cursor-pointer"
              >
                <div className="relative h-44 w-full bg-slate-100 overflow-hidden">
                  <img
                    src={getMediaUrl(product.image)}
                    alt={product.title}
                    className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                  />
                </div>

                <div className="p-4 flex-1 flex flex-col justify-between space-y-3">
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2 text-xs text-slate-500 font-medium">
                      <span className="uppercase tracking-wider">{product.category}</span>
                      <span className="truncate text-slate-700">{product.brand}</span>
                    </div>

                    <h3 className="font-medium text-sm text-slate-900 line-clamp-2 leading-snug group-hover:text-[#FF6500] transition-colors">
                      {product.title}
                    </h3>

                    <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500 font-medium pt-1">
                      {product.grade && (
                        <span className="flex items-center gap-1.5">
                          <span>{product.grade}</span>
                          <span className="h-2.5 w-px bg-slate-300 inline-block" />
                        </span>
                      )}
                      {product.gauge && (
                        <span className="flex items-center gap-1.5">
                          <span>{product.gauge}</span>
                          <span className="h-2.5 w-px bg-slate-300 inline-block" />
                        </span>
                      )}
                      <span>{product.weightSpec}</span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-xs font-medium pt-1">
                      {product.stockQty != null && product.stockQty > 0 ? (
                        <span className="flex items-center gap-1 text-emerald-600">
                          <FaCircleCheck className="h-3 w-3" />
                          <span>In Stock</span>
                        </span>
                      ) : (
                        <span className="text-rose-600">Out of Stock</span>
                      )}
                      <span className="h-2.5 w-px bg-slate-300 inline-block" />
                      <span className="flex items-center gap-1 text-slate-600">
                        <FaTruckFast className="h-3 w-3 text-[#FF6500]" />
                        <span>Site Delivery</span>
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-medium text-slate-600">MOQ {product.moq} {product.unit}</span>
                      {product.stockQty != null && product.stockQty > 0 && (
                        <>
                          <span className="h-2.5 w-px bg-slate-300 inline-block" />
                          <span className="font-normal text-slate-400">
                            {product.stockQty} {product.unit}s available
                          </span>
                        </>
                      )}
                    </div>
                  </div>

                  <div className="pt-2 flex items-end justify-between gap-2">
                    <div>
                      <div className="text-[11px] font-normal text-slate-400">Wholesale Rate</div>
                      <div className="flex items-baseline gap-1">
                        <span className="text-lg font-medium text-slate-900">
                          ₹{product.price.toLocaleString()}
                        </span>
                        <span className="text-xs font-normal text-slate-500">
                          / {product.unit}
                        </span>
                      </div>
                      <PromotionPrice product={product} />
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleCardClick(product.id);
                        }}
                        aria-label="View Details"
                        className="h-8 w-8 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 flex items-center justify-center transition-colors cursor-pointer"
                      >
                        <FaEye className="h-3.5 w-3.5" />
                      </button>

                      <button type="button"
                        onClick={(e) => {
                          if (currentCart.some(item => item.product.id === product.id)) {
                            e.stopPropagation();
                            router.push('/cart');
                          } else handleAddToCart(e, product);
                        }}
                        aria-label={currentCart.some(item => item.product.id === product.id) ? `View ${product.title} in cart` : `Add ${product.title} to cart`}
                        className="h-10 px-3 rounded-xl bg-[#FF6500] hover:bg-[#e05900] text-white text-xs font-medium flex items-center gap-1.5 transition-colors cursor-pointer shadow-xs"
                      >
                        <FaCartPlus className="h-3 w-3" />
                        <span>{currentCart.some(item => item.product.id === product.id) ? 'View cart' : 'Add'}</span>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
};
