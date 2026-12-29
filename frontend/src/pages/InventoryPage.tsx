import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { SlidersHorizontal } from 'lucide-react';
import { api } from '../services/api';
import type { DataEnvironment, InventoryItem } from '../types/api';
import {
  EmptyState,
  ErrorState,
  formatCurrency,
  formatDateTime,
  KpiCard,
  LoadingState,
  Panel,
  StatusPill,
} from '../components/UiBits';

export function InventoryPage({ env, days }: { env: DataEnvironment; days: number }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState<InventoryItem | null>(null);
  const [leadTime, setLeadTime] = useState(7);
  const [serviceLevel, setServiceLevel] = useState(0.95);
  const [minQty, setMinQty] = useState(5);

  const { data, isLoading, error } = useQuery({
    queryKey: ['inventory', env, days],
    queryFn: () => api.inventory(env, Math.min(days, 90)),
  });

  const policyMutation = useMutation({
    mutationFn: () =>
      api.updatePolicy(editing!.product_id, {
        lead_time_days: leadTime,
        safety_stock_service_level: serviceLevel,
        min_reorder_qty: minQty,
      }),
    onSuccess: () => {
      setEditing(null);
      qc.invalidateQueries({ queryKey: ['inventory', env] });
    },
  });

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!data) return null;

  const { summary, items, recent_movements } = data;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard title="Tracked SKUs" value={String(summary.total_skus)} />
        <KpiCard title="Out of Stock" value={String(summary.out_of_stock_skus)} />
        <KpiCard title="Low Stock" value={String(summary.low_stock_skus)} />
        <KpiCard title="Overstock / Dead" value={`${summary.overstock_skus} / ${summary.dead_stock_skus}`} />
        <KpiCard
          title="Value at Cost"
          value={summary.inventory_value_at_cost !== null ? formatCurrency(summary.inventory_value_at_cost) : 'N/A'}
          subtitle={`Retail: ${formatCurrency(summary.inventory_value_at_retail)} • ${summary.cost_coverage_pct}% cost cov.`}
        />
      </div>

      {items.length === 0 ? (
        <EmptyState title="No inventory records" description={`No inventory tracked for ${env.toUpperCase()} stores yet.`} />
      ) : (
        <>
          <Panel
            title="Reorder Recommendations (Human Approval Required)"
            subtitle="Reorder Point = Avg Daily Demand × Lead Time + Safety Stock (z × σ × √Lead Time). RetailIQ never auto-purchases."
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 pr-3">SKU / Product</th>
                    <th className="py-2 pr-3">Available</th>
                    <th className="py-2 pr-3">Avg/Day</th>
                    <th className="py-2 pr-3">Lead Time</th>
                    <th className="py-2 pr-3">Safety</th>
                    <th className="py-2 pr-3">ROP</th>
                    <th className="py-2 pr-3">Days Left</th>
                    <th className="py-2 pr-3">Turnover</th>
                    <th className="py-2 pr-3">Suggest Qty</th>
                    <th className="py-2 pr-3">Recommendation</th>
                    <th className="py-2">Policy</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {items.map((it) => (
                    <tr key={it.inventory_id}>
                      <td className="py-2.5 pr-3">
                        <div className="font-medium text-slate-900 dark:text-slate-100">{it.product_name}</div>
                        <div className="text-[11px] font-mono text-slate-500">{it.sku} • {it.store_name}</div>
                      </td>
                      <td className="py-2.5 pr-3 tabular-nums font-semibold">{it.available_qty}</td>
                      <td className="py-2.5 pr-3 tabular-nums">{it.avg_daily_demand}</td>
                      <td className="py-2.5 pr-3 tabular-nums">{it.lead_time_days}d</td>
                      <td className="py-2.5 pr-3 tabular-nums">{it.safety_stock}</td>
                      <td className="py-2.5 pr-3 tabular-nums font-medium">{it.reorder_point}</td>
                      <td className="py-2.5 pr-3 tabular-nums">{it.days_until_stockout ?? '∞'}</td>
                      <td className="py-2.5 pr-3 tabular-nums">{it.turnover_ratio}x</td>
                      <td className="py-2.5 pr-3 tabular-nums font-medium text-indigo-600 dark:text-indigo-400">
                        {it.suggested_order_qty > 0 ? `+${it.suggested_order_qty}` : '—'}
                      </td>
                      <td className="py-2.5 pr-3"><StatusPill status={it.recommendation} /></td>
                      <td className="py-2.5">
                        <button
                          onClick={() => {
                            setEditing(it);
                            setLeadTime(it.lead_time_days);
                            setServiceLevel(it.service_level);
                            setMinQty(5);
                          }}
                          className="inline-flex items-center gap-1 rounded border border-slate-200 dark:border-slate-700 px-2 py-1 text-[11px] hover:bg-slate-100 dark:hover:bg-slate-800"
                        >
                          <SlidersHorizontal className="h-3 w-3" /> Edit
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title="Recent Inventory Movements" subtitle="Immutable stock ledger">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 pr-3">SKU</th>
                    <th className="py-2 pr-3">Product</th>
                    <th className="py-2 pr-3">Type</th>
                    <th className="py-2 pr-3">Delta</th>
                    <th className="py-2 pr-3">After</th>
                    <th className="py-2 pr-3">Notes</th>
                    <th className="py-2">Event Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {recent_movements.map((m) => (
                    <tr key={m.id}>
                      <td className="py-2 pr-3 font-mono">{m.sku}</td>
                      <td className="py-2 pr-3">{m.product_name}</td>
                      <td className="py-2 pr-3 uppercase text-slate-500">{m.movement_type}</td>
                      <td className={`py-2 pr-3 tabular-nums font-semibold ${m.quantity_delta >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                        {m.quantity_delta >= 0 ? '+' : ''}{m.quantity_delta}
                      </td>
                      <td className="py-2 pr-3 tabular-nums">{m.quantity_after}</td>
                      <td className="py-2 pr-3 text-slate-500">{m.notes || '—'}</td>
                      <td className="py-2 text-slate-500">{formatDateTime(m.event_time)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}

      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4">
          <div className="w-full max-w-md rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-xl">
            <h4 className="text-base font-semibold text-slate-900 dark:text-white">Reorder Policy — {editing.product_name}</h4>
            <p className="text-xs text-slate-500 mb-4 font-mono">{editing.sku}</p>
            <div className="space-y-3 text-xs">
              <div>
                <label className="block font-medium mb-1">Supplier Lead Time (days)</label>
                <input
                  type="number"
                  min={1}
                  max={180}
                  value={leadTime}
                  onChange={(e) => setLeadTime(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Safety Stock Service Level</label>
                <select
                  value={serviceLevel}
                  onChange={(e) => setServiceLevel(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2"
                >
                  <option value={0.85}>85% (z = 1.04)</option>
                  <option value={0.9}>90% (z = 1.28)</option>
                  <option value={0.95}>95% (z = 1.65)</option>
                  <option value={0.98}>98% (z = 2.05)</option>
                  <option value={0.99}>99% (z = 2.33)</option>
                </select>
              </div>
              <div>
                <label className="block font-medium mb-1">Minimum Reorder Point Qty</label>
                <input
                  type="number"
                  min={1}
                  value={minQty}
                  onChange={(e) => setMinQty(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                />
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button onClick={() => setEditing(null)} className="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs">
                Cancel
              </button>
              <button
                onClick={() => policyMutation.mutate()}
                disabled={policyMutation.isPending}
                className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
              >
                {policyMutation.isPending ? 'Saving...' : 'Save Policy'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
