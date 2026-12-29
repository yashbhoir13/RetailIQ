import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../services/api';
import type { DataEnvironment } from '../types/api';
import { EmptyState, ErrorState, formatCurrency, KpiCard, LoadingState, Panel, StatusPill } from '../components/UiBits';

export function CustomersPage({ env }: { env: DataEnvironment }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['customers', env],
    queryFn: () => api.customers(env, 90),
  });

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!data) return null;

  const { summary, rfm_available, rfm_message, segments, top_customers } = data;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard title="Active Customers" value={String(summary.total_customers)} subtitle="Pseudonymous IDs" />
        <KpiCard title="New / Returning" value={`${summary.new_customers} / ${summary.returning_customers}`} />
        <KpiCard title="Repeat Rate" value={`${summary.repeat_purchase_rate_pct}%`} />
        <KpiCard title="Avg Spend" value={formatCurrency(summary.avg_customer_spend)} />
        <KpiCard title="Avg Frequency" value={`${summary.avg_purchase_frequency} orders`} />
      </div>

      {summary.total_customers === 0 ? (
        <EmptyState title="No customer history" description={`No customer-linked orders found in ${env.toUpperCase()}.`} />
      ) : (
        <>
          {!rfm_available && rfm_message && (
            <div className="rounded-xl border border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 p-4 text-xs text-amber-800 dark:text-amber-300">
              {rfm_message}
            </div>
          )}

          {rfm_available && segments.length > 0 && (
            <Panel title="RFM Customer Segmentation" subtitle="Revenue and customer count by behavioral segment (90 days)">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-center">
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={segments}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                      <XAxis dataKey="segment" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                      <Tooltip formatter={(val: number) => [formatCurrency(val), 'Revenue']} />
                      <Bar dataKey="revenue" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                        <th className="py-2 pr-3">Segment</th>
                        <th className="py-2 pr-3">Customers</th>
                        <th className="py-2 pr-3">Revenue</th>
                        <th className="py-2 pr-3">Avg Spend</th>
                        <th className="py-2">Avg Freq</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                      {segments.map((s) => (
                        <tr key={s.segment}>
                          <td className="py-2 pr-3 font-medium">{s.segment}</td>
                          <td className="py-2 pr-3 tabular-nums">{s.customers}</td>
                          <td className="py-2 pr-3 tabular-nums font-medium">{formatCurrency(s.revenue)}</td>
                          <td className="py-2 pr-3 tabular-nums">{formatCurrency(s.avg_spend)}</td>
                          <td className="py-2 tabular-nums">{s.avg_frequency}x</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </Panel>
          )}

          <Panel title="Top Customers (Anonymized References)" subtitle="No raw email or PII is exposed in analytics">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 pr-3">Ref</th>
                    <th className="py-2 pr-3">Region</th>
                    <th className="py-2 pr-3">Recency</th>
                    <th className="py-2 pr-3">Orders</th>
                    <th className="py-2 pr-3">Avg Order</th>
                    <th className="py-2 pr-3">Lifetime Spend</th>
                    <th className="py-2">Segment</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {top_customers.map((c) => (
                    <tr key={c.customer_id}>
                      <td className="py-2 pr-3 font-mono">{c.customer_ref}</td>
                      <td className="py-2 pr-3 text-slate-500">{c.region || '—'}</td>
                      <td className="py-2 pr-3 tabular-nums">{c.recency_days}d ago</td>
                      <td className="py-2 pr-3 tabular-nums">{c.frequency}</td>
                      <td className="py-2 pr-3 tabular-nums">{formatCurrency(c.avg_order_value)}</td>
                      <td className="py-2 pr-3 tabular-nums font-medium">{formatCurrency(c.monetary)}</td>
                      <td className="py-2">{c.segment ? <StatusPill status="recent" label={c.segment} /> : '—'}</td>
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
