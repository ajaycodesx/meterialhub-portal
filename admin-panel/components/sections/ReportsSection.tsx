'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  FaDownload,
  FaCircleCheck,
  FaSpinner,
  FaBoxesStacked,
  FaChevronRight
} from 'react-icons/fa6';
import { adminApi } from '../../lib/api';
import { Button } from '../ui/Button';

interface CategoryRow {
  categoryId: string;
  name: string;
  gmv: number;
  share: number;
  platformFee: number;
  tonnage: number;
}

const inr = (value: number) => `INR ${value.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;

function csvCell(value: string | number): string {
  const text = String(value);
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export const ReportsSection: React.FC = () => {
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [exportSuccess, setExportSuccess] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    (async () => {
      try {
        const overviewRes = await adminApi.getOverview();
        if (isMounted) {
          setData(overviewRes);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err.message || 'Could not load the platform report.');
          setLoading(false);
        }
      }
    })();
    return () => {
      isMounted = false;
    };
  }, []);

  const categoryBreakdown: CategoryRow[] = data?.categoryBreakdown ?? [];
  const commissionPercent = data?.systemHealth?.commissionPercent;

  function handleExportCsv() {
    const header = ['Category', 'Share %', 'Sales (INR)', 'Platform fee (INR)', 'Tonnage (MT)'];
    const rows = categoryBreakdown.map((cat) => [cat.name, cat.share, cat.gmv, cat.platformFee, cat.tonnage]);
    const csv = [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\n');

    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `materialhub-category-report-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(url);

    setExportSuccess('Category report downloaded as CSV');
    setTimeout(() => setExportSuccess(null), 4000);
  }

  if (loading && !data) {
    return (
      <div className="py-12 text-center text-slate-400">
        <FaSpinner className="h-6 w-6 animate-spin mx-auto mb-2 text-[#FF6500]" />
        <p className="text-xs font-medium">Aggregating platform reports...</p>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-medium">{error}</div>
    );
  }

  const totalGmv: number = data?.totalGmv ?? 0;
  const platformRevenue: number = data?.platformRevenue ?? 0;
  const netSettlements: number = data?.netSettlements ?? 0;
  const totalTonnage: number = data?.todaysTonnageDispatched ?? 0;

  return (
    <div className="space-y-6">
      {exportSuccess && (
        <div className="p-3.5 bg-emerald-50 border border-emerald-200 rounded-2xl flex items-center gap-2.5 text-xs font-medium text-emerald-800">
          <FaCircleCheck className="h-4 w-4 text-emerald-600 shrink-0" />
          <span>{exportSuccess}</span>
        </div>
      )}

      <div className="p-4 bg-white rounded-2xl border border-slate-200/80 shadow-xs flex flex-col sm:flex-row gap-3 items-center justify-between">
        <div>
          <h2 className="text-sm font-medium text-slate-900">Executive Financial & Tonnage Audit</h2>
          <p className="text-xs text-slate-500 font-medium">
            All-time totals for orders that count as sales: confirmed, packing, out for delivery and delivered
          </p>
        </div>

        <Button
          size="sm"
          variant="outline"
          onClick={handleExportCsv}
          disabled={categoryBreakdown.length === 0}
          icon={<FaDownload />}
          className="shrink-0"
        >
          Export Category CSV
        </Button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 bg-white rounded-2xl border border-slate-200 shadow-xs space-y-1">
          <p className="text-xs font-medium text-slate-500">Gross Merchandise Value</p>
          <p className="text-xl font-medium text-slate-900">{inr(totalGmv)}</p>
          <p className="text-[11px] text-slate-400 font-medium">Total contractor order billing</p>
        </div>
        <div className="p-4 bg-white rounded-2xl border border-slate-200 shadow-xs space-y-1">
          <p className="text-xs font-medium text-slate-500">
            Platform Marketplace Margin{commissionPercent != null ? ` (${commissionPercent}%)` : ''}
          </p>
          <p className="text-xl font-medium text-emerald-600">{inr(platformRevenue)}</p>
          <p className="text-[11px] text-slate-400 font-medium">Net platform commissions</p>
        </div>
        <div className="p-4 bg-white rounded-2xl border border-slate-200 shadow-xs space-y-1">
          <p className="text-xs font-medium text-slate-500">Payable Merchant Settlements</p>
          <p className="text-xl font-medium text-slate-900">{inr(netSettlements)}</p>
          <p className="text-[11px] text-slate-400 font-medium">Direct store disbursement ledger</p>
        </div>
        <div className="p-4 bg-white rounded-2xl border border-slate-200 shadow-xs space-y-1">
          <p className="text-xs font-medium text-slate-500">Tonnage Dispatched Today</p>
          <p className="text-xl font-medium text-[#FF6500]">{totalTonnage.toFixed(1)} MT</p>
          <p className="text-[11px] text-slate-400 font-medium">Orders on the road or delivered today</p>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-medium text-slate-900">Category Volume & Tonnage Share</h3>
            <p className="text-xs text-slate-500 font-medium">Material sales by category, from confirmed order line items</p>
          </div>
          <Link
            href="/categories"
            className="text-xs font-medium text-slate-700 hover:text-[#FF6500] transition-colors flex items-center gap-1"
          >
            Manage Categories
            <FaChevronRight className="h-2.5 w-2.5" />
          </Link>
        </div>

        {categoryBreakdown.length === 0 ? (
          <div className="py-12 px-4 rounded-xl bg-slate-50 text-center flex flex-col items-center justify-center">
            <div className="w-10 h-10 rounded-xl bg-white text-slate-400 flex items-center justify-center text-lg mb-2 shadow-xs">
              <FaBoxesStacked className="h-5 w-5 text-slate-400" />
            </div>
            <p className="text-xs font-medium text-slate-800">No data</p>
            <p className="text-[11px] font-medium text-slate-500 max-w-md mt-0.5">
              Category sales and tonnage appear here once buyers have placed confirmed orders.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200/80 bg-slate-50 text-slate-500 font-medium uppercase text-[11px]">
                  <th className="py-3 pl-3">Material Category</th>
                  <th className="py-3 text-center">Sales Share</th>
                  <th className="py-3 text-right">Material Sales</th>
                  <th className="py-3 text-right">
                    Platform Fee{commissionPercent != null ? ` (${commissionPercent}%)` : ''}
                  </th>
                  <th className="py-3 pr-3 text-right">Tonnage</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {categoryBreakdown.map((cat) => (
                  <tr key={cat.categoryId} className="hover:bg-slate-50/60 transition-colors">
                    <td className="py-3 pl-3 font-medium text-slate-900">{cat.name}</td>
                    <td className="py-3 text-center font-medium text-slate-700">{cat.share}%</td>
                    <td className="py-3 text-right font-medium text-slate-900">{inr(cat.gmv)}</td>
                    <td className="py-3 text-right font-medium text-emerald-600">{inr(cat.platformFee)}</td>
                    <td className="py-3 pr-3 text-right font-medium text-slate-800">{cat.tonnage.toFixed(1)} MT</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
