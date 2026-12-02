'use client';

import { useMemo } from 'react';
import { useRouter } from 'next/navigation';
import { NoData } from '../common/NoData';
import { getMediaUrl } from '../../lib/api';
import { Product } from '../../types/buyer';
import {
  FaArrowTrendUp,
  FaArrowTrendDown,
  FaMinus,
  FaRotateRight,
  FaChevronRight,
  FaBoxesStacked,
  FaClock
} from 'react-icons/fa6';

interface WholesaleRateIndexProps {
  rates?: any[];
  products?: Product[];
}

const toWords = (text: string) =>
  text
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter((word) => word.length > 2);

function findProductImage(materialName: string, products: Product[]): string | null {
  const wanted = toWords(materialName);
  let bestImage: string | null = null;
  let bestScore = 0;
  for (const product of products) {
    const available = toWords(`${product.title} ${product.category} ${product.brand}`);
    const score = wanted.filter((word) => available.includes(word)).length;
    if (score > bestScore && product.image) {
      bestScore = score;
      bestImage = product.image;
    }
  }
  return bestImage;
}

export function WholesaleRateIndex({ rates = [], products = [] }: WholesaleRateIndexProps) {
  const router = useRouter();

  const cards = useMemo(
    () =>
      rates.map((rate: any) => ({
        id: rate.id,
        name: rate.materialName,
        unit: rate.unit,
        price: rate.wholesaleRate,
        previousPrice: rate.prevRate,
        trend: rate.trend === 'up' || rate.trend === 'down' ? (rate.trend as 'up' | 'down') : 'stable',
        change: rate.changePercent ?? 0,
        updated: rate.lastUpdated,
        image: findProductImage(rate.materialName, products),
      })),
    [rates, products]
  );

  if (cards.length === 0) {
    return <NoData title="No market rates yet" description="Rates are published by MaterialHub operations." />;
  }

  return (
    <section className="w-full bg-transparent">
      <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-3 sm:space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-center sm:text-left items-center sm:items-start">
          <div className="w-full sm:w-auto">
            <p className="text-xs sm:text-sm font-medium uppercase tracking-wider text-[#FF6500] mb-1 sm:mb-1.5 flex items-center justify-center sm:justify-start gap-1.5">
              <FaRotateRight className="h-3.5 w-3.5 text-emerald-600" />
              Building Material Prices
            </p>
            <h2 className="text-xl sm:text-2xl font-medium text-slate-900 tracking-tight leading-snug">
              Wholesale Material Rates
            </h2>
            <p className="text-xs sm:text-sm text-slate-500 font-normal mt-1 leading-relaxed">
              Explore listed rates for popular building materials. Check product pages for current prices.
            </p>
          </div>

          <button
            onClick={() => router.push('/catalog')}
            className="self-center sm:self-auto text-xs sm:text-sm font-medium text-slate-700 hover:text-[#FF6500] transition-colors cursor-pointer flex items-center gap-1 shrink-0"
          >
            <span>View More</span>
            <FaChevronRight className="h-3 w-3" />
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5 sm:gap-4">
          {cards.map((card) => (
            <div
              key={card.id}
              onClick={() => router.push('/catalog')}
              className="group bg-white rounded-3xl shadow-xs hover:shadow-md transition-all duration-300 flex flex-col justify-between overflow-hidden cursor-pointer"
            >
              <div className="relative h-44 w-full bg-slate-100 overflow-hidden flex items-center justify-center">
                {card.image ? (
                  <img
                    src={getMediaUrl(card.image)}
                    alt={card.name}
                    className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                  />
                ) : (
                  <FaBoxesStacked className="h-10 w-10 text-slate-300" />
                )}
              </div>

              <div className="p-4 flex-1 flex flex-col justify-between space-y-3">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2 text-xs text-slate-500 font-medium">
                    <span className="uppercase tracking-wider">Market Rate</span>
                    {card.trend === 'up' && (
                      <span className="flex items-center gap-1 text-emerald-600">
                        <FaArrowTrendUp className="h-3 w-3" />
                        <span>+{card.change}%</span>
                      </span>
                    )}
                    {card.trend === 'down' && (
                      <span className="flex items-center gap-1 text-[#FF6500]">
                        <FaArrowTrendDown className="h-3 w-3" />
                        <span>-{card.change}%</span>
                      </span>
                    )}
                    {card.trend === 'stable' && (
                      <span className="flex items-center gap-1 text-slate-400">
                        <FaMinus className="h-3 w-3" />
                        <span>0.0%</span>
                      </span>
                    )}
                  </div>

                  <h3 className="font-medium text-sm text-slate-900 line-clamp-2 leading-snug group-hover:text-[#FF6500] transition-colors">
                    {card.name}
                  </h3>

                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 font-medium pt-1">
                    <span>Per {card.unit}</span>
                    <span className="h-2.5 w-px bg-slate-300 inline-block" />
                    <span>Previous ₹{Number(card.previousPrice).toLocaleString('en-IN')}</span>
                  </div>

                  <div className="flex items-center gap-1 text-xs font-medium text-slate-600 pt-1">
                    <FaClock className="h-3 w-3 text-[#FF6500]" />
                    <span>Updated {card.updated}</span>
                  </div>
                </div>

                <div className="pt-2 flex items-end justify-between gap-2">
                  <div>
                    <div className="text-[11px] font-normal text-slate-400">Wholesale Rate</div>
                    <div className="flex items-baseline gap-1">
                      <span className="text-lg font-medium text-slate-900">
                        ₹{Number(card.price).toLocaleString('en-IN')}
                      </span>
                      <span className="text-xs font-normal text-slate-500">/ {card.unit}</span>
                    </div>
                  </div>

                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      router.push('/catalog');
                    }}
                    className="h-8 px-3 rounded-xl bg-[#FF6500] hover:bg-[#e05900] text-white text-xs font-medium flex items-center gap-1.5 transition-colors cursor-pointer shadow-xs shrink-0"
                  >
                    <span>View Stock</span>
                    <FaChevronRight className="h-2.5 w-2.5" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>

        <p className="text-xs text-slate-500 font-normal text-center sm:text-left">
          Rates are published by MaterialHub operations. Checkout currently shows a tax estimate.
        </p>
      </div>
    </section>
  );
}
