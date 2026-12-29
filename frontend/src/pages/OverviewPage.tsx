import { useQuery } from '@tanstack/react-query';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Activity, AlertTriangle, DollarSign, Package, ShoppingBag, TrendingUp } from 'lucide-react';
import { api } from '../services/api';
import type { DataEnvironment } from '../types/api';
import {
  EmptyState,
  ErrorState,
  formatCurrency,
  formatDateTime,
  formatNumber,
  KpiCard,
  LoadingState,
  Panel,
  StatusPill,
} from '../components/UiBits';

export function OverviewPage({ env, days }: { env: DataEnvironment; days: number }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['overview', env, days],
    queryFn: () => api.overview(env, days),
    refetchInterval: 30000,
  });

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!data) return null;

  const { kpis, revenue_trend, sales_by_category, recent_transactions, freshness, stores } = data;
  const hasData = kpis.order_count > 0 || recent_transactions.length > 0;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
        <KpiCard
          title="Net Revenue"
          value={formatCurrency(kpis.net_revenue)}
          subtitle={`Today: ${formatCurrency(kpis.revenue_today)}`}
          icon={<DollarSign className="h-4 w-4" />}
          badge={
            kpis.revenue_growth_pct !== null ? (
              <span
                className={`text-xs font-medium ${kpis.revenue_growth_pct >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}
              >
                {kpis.revenue_growth_pct >= 0 ? '+' : ''}
                {kpis.revenue_growth_pct}%
              </span>
            ) : undefined
          }
        />
        <KpiCard
          title="Orders Today"
          value={formatNumber(kpis.orders_today)}
          subtitle={`${formatNumber(kpis.order_count)} in last ${days}d`}
          icon={<ShoppingBag className="h-4 w-4" />}
        />
        <KpiCard
          title="Average Order Value"
          value={formatCurrency(kpis.average_order_value)}
          subtitle={`Discounts: ${formatCurrency(kpis.discounts)}`}
          icon={<TrendingUp className="h-4 w-4" />}
        />
        <KpiCard
          title="Units Sold"
          value={formatNumber(kpis.units_sold)}
          subtitle={`Return rate: ${kpis.return_rate_pct}%`}
          icon={<Package className="h-4 w-4" />}
        />
        <KpiCard
          title="Gross Profit"
          value={kpis.margin_available ? formatCurrency(kpis.gross_profit) : 'N/A'}
          subtitle={
            kpis.margin_available
              ? `Margin: ${kpis.gross_margin_pct}% (${kpis.cost_coverage_pct}% cost cov.)`
              : 'Cost data unavailable'
          }
          icon={<Activity className="h-4 w-4" />}
        />
      </div>

      {/* Freshness + Store status bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 py-3 text-xs">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="font-medium text-slate-600 dark:text-slate-300">Data freshness:</span>
          <StatusPill status={freshness.status} />
          <span className="text-slate-500">
            Last ingested: {formatDateTime(freshness.last_ingested_at)}
          </span>
        </div>
        <div className="flex items-center gap-3 flex-wrap">
          {kpis.open_alerts > 0 && (
            <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400 font-medium">
              <AlertTriangle className="h-3.5 w-3.5" />
              {kpis.open_alerts} open alert(s)
            </span>
          )}
          <span className="text-slate-500">Stores in {env.toUpperCase()}: {stores.length}</span>
        </div>
      </div>

      {!hasData ? (
        <EmptyState
          title={`No ${env.toUpperCase()} records yet`}
          description={
            env === 'demo'
              ? 'Demo seed data is empty. Visit Data Sources & Monitoring to emit synthetic demo events.'
              : `No authorized ${env} store events have been ingested. Configure Square or Shopify in Data Sources & Monitoring. RetailIQ never mixes demo data into ${env}.`
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Panel title="Revenue Trend" subtitle={`Daily net revenue (last ${days} days)`} className="lg:col-span-2">
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={revenue_trend}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(v) => v.slice(5)} />
                    <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                    <Tooltip formatter={(val: number) => [formatCurrency(val), 'Net Revenue']} />
                    <Area
                      type="monotone"
                      dataKey="net_revenue"
                      stroke="#4f46e5"
                      strokeWidth={2}
                      fill="#6366f1"
                      fillOpacity={0.14}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Panel>

            <Panel title="Sales by Category" subtitle="Revenue contribution">
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={sales_by_category.slice(0, 7)} layout="vertical" margin={{ left: 16 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" horizontal={false} />
                    <XAxis type="number" tick={{ fontSize: 11 }} tickFormatter={(v) => `$${Math.round(v)}`} />
                    <YAxis type="category" dataKey="category" width={100} tick={{ fontSize: 11 }} />
                    <Tooltip formatter={(val: number) => [formatCurrency(val), 'Revenue']} />
                    <Bar dataKey="revenue" fill="#4f46e5" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Panel title="Recent Transactions" subtitle="Latest ingested orders (event_time vs ingested_at)" className="lg:col-span-2">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                      <th className="py-2 pr-3 font-medium">Order #</th>
                      <th className="py-2 pr-3 font-medium">Channel</th>
                      <th className="py-2 pr-3 font-medium">Units</th>
                      <th className="py-2 pr-3 font-medium">Net Amount</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                      <th className="py-2 font-medium">Event Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                    {recent_transactions.map((tx) => (
                      <tr key={tx.id}>
                        <td className="py-2.5 pr-3 font-mono font-medium text-slate-900 dark:text-slate-100">{tx.order_number}</td>
                        <td className="py-2.5 pr-3 uppercase text-slate-500">{tx.channel}</td>
                        <td className="py-2.5 pr-3 tabular-nums">{tx.total_units}</td>
                        <td className="py-2.5 pr-3 font-medium tabular-nums">{formatCurrency(tx.net_amount)}</td>
                        <td className="py-2.5 pr-3"><StatusPill status={tx.status} /></td>
                        <td className="py-2.5 text-slate-500">{formatDateTime(tx.event_time)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel title="Store Connections" subtitle={`Environment: ${env.toUpperCase()}`}>
              <div className="space-y-3">
                {stores.map((s) => (
                  <div
                    key={s.id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 dark:border-slate-800 p-3"
                  >
                    <div>
                      <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">{s.name}</div>
                      <div className="text-[11px] text-slate-500 mt-0.5">
                        {s.provider.toUpperCase()} {s.city ? `• ${s.city}` : ''}
                      </div>
                    </div>
                    <StatusPill status={s.connection_status} />
                  </div>
                ))}
              </div>
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}
