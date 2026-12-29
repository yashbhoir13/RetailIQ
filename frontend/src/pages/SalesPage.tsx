import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../services/api';
import type { DataEnvironment } from '../types/api';
import { EmptyState, ErrorState, formatCurrency, formatNumber, KpiCard, LoadingState, Panel } from '../components/UiBits';

export function SalesPage({ env, days }: { env: DataEnvironment; days: number }) {
  const [channel, setChannel] = useState('all');
  const { data, isLoading, error } = useQuery({
    queryKey: ['sales', env, days, channel],
    queryFn: () => api.sales(env, days, channel),
  });

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!data) return null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm text-slate-500 dark:text-slate-400">
          Channel filter applied to all sales breakdowns
        </div>
        <div className="flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-1 text-xs">
          {['all', 'pos', 'online', 'mobile'].map((ch) => (
            <button
              key={ch}
              onClick={() => setChannel(ch)}
              className={`rounded-md px-3 py-1 font-medium uppercase transition ${
                channel === ch
                  ? 'bg-indigo-600 text-white'
                  : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
              }`}
            >
              {ch}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard title="Gross Sales" value={formatCurrency(data.summary.gross_sales)} />
        <KpiCard title="Discounts" value={formatCurrency(data.summary.discounts)} />
        <KpiCard title="Refunds" value={formatCurrency(data.summary.refunds)} />
        <KpiCard title="Net Revenue" value={formatCurrency(data.summary.net_revenue)} />
        <KpiCard title="Return Rate" value={`${data.summary.return_rate_pct}%`} subtitle={`${formatNumber(data.summary.order_count)} orders`} />
      </div>

      {data.daily.length === 0 ? (
        <EmptyState title="No sales data" description={`No ${env} sales match the current filter.`} />
      ) : (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Panel title="Daily Net Revenue" subtitle="Gross vs net trend">
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={data.daily}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(v) => v.slice(5)} />
                    <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                    <Tooltip formatter={(val: number) => formatCurrency(val)} />
                    <Line type="monotone" dataKey="gross" stroke="#94a3b8" strokeDasharray="4 4" dot={false} name="Gross" />
                    <Line type="monotone" dataKey="revenue" stroke="#4f46e5" strokeWidth={2} dot={false} name="Net" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Panel>

            <Panel title="Hourly Sales Pattern" subtitle="UTC hour distribution">
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.hourly}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="hour" tick={{ fontSize: 11 }} tickFormatter={(v) => `${v}:00`} />
                    <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                    <Tooltip formatter={(val: number) => [formatCurrency(val), 'Revenue']} />
                    <Bar dataKey="revenue" fill="#0ea5e9" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Panel title="Weekly Revenue" subtitle="ISO week roll-up">
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.weekly}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="week" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                    <Tooltip formatter={(val: number) => [formatCurrency(val), 'Revenue']} />
                    <Bar dataKey="revenue" fill="#4f46e5" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>

            <Panel title="Monthly Revenue" subtitle="Calendar month summary">
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.monthly}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                    <Tooltip formatter={(val: number) => [formatCurrency(val), 'Revenue']} />
                    <Bar dataKey="revenue" fill="#10b981" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
          </div>

          <Panel title="Revenue by Product" subtitle="Top 20 SKUs by net revenue">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 pr-3">SKU</th>
                    <th className="py-2 pr-3">Product</th>
                    <th className="py-2 pr-3">Category</th>
                    <th className="py-2 pr-3">Units</th>
                    <th className="py-2 pr-3">Discounts</th>
                    <th className="py-2">Net Revenue</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {data.by_product.map((p) => (
                    <tr key={p.sku}>
                      <td className="py-2 pr-3 font-mono">{p.sku}</td>
                      <td className="py-2 pr-3 font-medium text-slate-900 dark:text-slate-100">{p.product_name}</td>
                      <td className="py-2 pr-3 text-slate-500">{p.category}</td>
                      <td className="py-2 pr-3 tabular-nums">{p.units}</td>
                      <td className="py-2 pr-3 tabular-nums">{formatCurrency(p.discounts)}</td>
                      <td className="py-2 font-medium tabular-nums">{formatCurrency(p.revenue)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
