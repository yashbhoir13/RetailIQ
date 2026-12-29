import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../services/api';
import type { DataEnvironment } from '../types/api';
import { EmptyState, ErrorState, formatCurrency, KpiCard, LoadingState, Panel, StatusPill } from '../components/UiBits';

export function ProductsPage({ env, days }: { env: DataEnvironment; days: number }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['products', env, days],
    queryFn: () => api.products(env, days),
  });

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!data) return null;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <KpiCard title="Total Product Revenue" value={formatCurrency(data.total_revenue)} />
        <KpiCard title="Cost Data Coverage" value={`${data.cost_coverage_pct}%`} subtitle="Profitability computed strictly on cost-backed SKUs" />
        <KpiCard title="Active Categories" value={String(data.categories.length)} />
      </div>

      {data.top_products.length === 0 ? (
        <EmptyState title="No products found" description={`No product analytics available for ${env.toUpperCase()}.`} />
      ) : (
        <>
          <Panel title="Category Profitability & Revenue" subtitle="Gross profit shown only where unit_cost exists">
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.categories}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="category" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                  <Tooltip formatter={(val: number) => formatCurrency(val)} />
                  <Bar dataKey="revenue" name="Revenue" fill="#4f46e5" radius={[3, 3, 0, 0]} />
                  <Bar dataKey="gross_profit" name="Gross Profit" fill="#10b981" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Panel>

          <Panel title="Top-Performing Products" subtitle="Profitability, share of revenue & lifecycle classification">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 pr-3">Product</th>
                    <th className="py-2 pr-3">Category</th>
                    <th className="py-2 pr-3">Units</th>
                    <th className="py-2 pr-3">Avg/Day</th>
                    <th className="py-2 pr-3">Revenue</th>
                    <th className="py-2 pr-3">Share</th>
                    <th className="py-2 pr-3">Gross Profit</th>
                    <th className="py-2 pr-3">Margin</th>
                    <th className="py-2">Lifecycle</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {data.top_products.map((p) => (
                    <tr key={p.product_id}>
                      <td className="py-2.5 pr-3">
                        <div className="font-medium text-slate-900 dark:text-slate-100">{p.name}</div>
                        <div className="text-[11px] font-mono text-slate-500">{p.sku}</div>
                      </td>
                      <td className="py-2.5 pr-3 text-slate-500">{p.category}</td>
                      <td className="py-2.5 pr-3 tabular-nums">{p.units_sold}</td>
                      <td className="py-2.5 pr-3 tabular-nums">{p.avg_daily_demand}</td>
                      <td className="py-2.5 pr-3 tabular-nums font-medium">{formatCurrency(p.net_revenue)}</td>
                      <td className="py-2.5 pr-3 tabular-nums">{p.revenue_share_pct}%</td>
                      <td className="py-2.5 pr-3 tabular-nums">
                        {p.gross_profit !== null ? formatCurrency(p.gross_profit) : <span className="text-slate-400">No cost</span>}
                      </td>
                      <td className="py-2.5 pr-3 tabular-nums">
                        {p.gross_margin_pct !== null ? `${p.gross_margin_pct}%` : <span className="text-slate-400">—</span>}
                      </td>
                      <td className="py-2.5"><StatusPill status={p.lifecycle} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title="Underperforming SKUs" subtitle="Lowest unit velocity products">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 pr-3">SKU</th>
                    <th className="py-2 pr-3">Product</th>
                    <th className="py-2 pr-3">Units</th>
                    <th className="py-2 pr-3">Revenue</th>
                    <th className="py-2">Lifecycle</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {data.underperforming.map((p) => (
                    <tr key={p.product_id}>
                      <td className="py-2 pr-3 font-mono">{p.sku}</td>
                      <td className="py-2 pr-3 font-medium">{p.name}</td>
                      <td className="py-2 pr-3 tabular-nums">{p.units_sold}</td>
                      <td className="py-2 pr-3 tabular-nums">{formatCurrency(p.net_revenue)}</td>
                      <td className="py-2"><StatusPill status={p.lifecycle} /></td>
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
