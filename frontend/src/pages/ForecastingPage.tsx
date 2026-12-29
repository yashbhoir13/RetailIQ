import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Area,
  ComposedChart,
  CartesianGrid,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import { api } from '../services/api';
import type { DataEnvironment } from '../types/api';
import { ErrorState, formatCurrency, formatDateTime, KpiCard, LoadingState, Panel, StatusPill } from '../components/UiBits';

export function ForecastingPage({ env }: { env: DataEnvironment }) {
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({
    queryKey: ['forecast', env],
    queryFn: () => api.forecast(env, 14),
  });

  const retrainMutation = useMutation({
    mutationFn: () => api.retrainForecast(env, 14),
    onSuccess: (res) => qc.setQueryData(['forecast', env], res),
  });

  if (isLoading) return <LoadingState message="Evaluating forecasting models on chronological holdout..." />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!data) return null;

  const isInsufficient = data.status === 'insufficient_data';

  const combinedChartData = [
    ...(data.history || []).slice(-35).map((h) => ({
      date: h.date,
      actual: h.actual,
      predicted: null as number | null,
      band: null as [number, number] | null,
    })),
    ...(data.forecasts || []).map((f) => ({
      date: f.date,
      actual: null as number | null,
      predicted: f.predicted,
      band: [f.lower_bound, f.upper_bound] as [number, number],
    })),
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs text-slate-500">
            Strict chronological holdout validation (no future leakage). Seasonal Naive baseline vs Ridge Regression.
          </p>
        </div>
        <button
          onClick={() => retrainMutation.mutate()}
          disabled={retrainMutation.isPending}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${retrainMutation.isPending ? 'animate-spin' : ''}`} />
          Retrain Model
        </button>
      </div>

      {isInsufficient ? (
        <div className="rounded-xl border border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 p-6">
          <div className="flex items-start gap-3">
            <AlertTriangle className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
            <div>
              <h4 className="text-sm font-semibold text-amber-900 dark:text-amber-200">Insufficient Historical Data</h4>
              <p className="text-xs text-amber-800 dark:text-amber-300 mt-1">{data.message}</p>
            </div>
          </div>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
            <KpiCard title="Selected Model" value={data.model?.name || '—'} subtitle={data.model?.version} />
            <KpiCard title="Held-Out MAE" value={formatCurrency(data.evaluation?.mae)} subtitle={`Baseline: ${formatCurrency(data.evaluation?.baseline_mae)}`} />
            <KpiCard title="Held-Out RMSE" value={formatCurrency(data.evaluation?.rmse)} subtitle={`Baseline: ${formatCurrency(data.evaluation?.baseline_rmse)}`} />
            <KpiCard
              title="Held-Out MAPE"
              value={data.evaluation?.mape !== null && data.evaluation?.mape !== undefined ? `${data.evaluation.mape}%` : 'N/A'}
              subtitle={`Baseline: ${data.evaluation?.baseline_mape ?? '—'}%`}
            />
            <KpiCard title="Training Days" value={String(data.history_days)} subtitle={`Holdout: ${data.model?.holdout_days}d`} />
          </div>

          <Panel title="Daily Sales Forecast & 95% Prediction Interval" subtitle="Historical actuals (solid indigo) vs 14-day forecast (dashed emerald) with confidence band">
            <div className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={combinedChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(v) => v.slice(5)} />
                  <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                  <Tooltip />
                  <Area dataKey="band" stroke="none" fill="#10b981" fillOpacity={0.16} name="95% Interval" />
                  <Line type="monotone" dataKey="actual" stroke="#4f46e5" strokeWidth={2} dot={false} name="Actual Revenue" />
                  <Line type="monotone" dataKey="predicted" stroke="#10b981" strokeWidth={2} strokeDasharray="5 4" dot={{ r: 2 }} name="Forecast" />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </Panel>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Panel title="Holdout Backtest (Actual vs Predicted)" subtitle="Out-of-sample evaluation window">
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={data.backtest || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={(v) => v.slice(5)} />
                    <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
                    <Tooltip formatter={(val: number) => formatCurrency(val)} />
                    <Line type="monotone" dataKey="actual" stroke="#4f46e5" strokeWidth={2} name="Actual" />
                    <Line type="monotone" dataKey="predicted" stroke="#10b981" strokeWidth={2} name="Model" />
                    <Line type="monotone" dataKey="baseline" stroke="#94a3b8" strokeDasharray="3 3" name="Naive Baseline" />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </Panel>

            <Panel title="Detected Sales Anomalies (Isolation Forest)" subtitle="Days deviating significantly from normal distribution">
              {!data.anomalies || data.anomalies.length === 0 ? (
                <p className="text-xs text-slate-500 py-8 text-center">No significant sales anomalies detected.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                        <th className="py-2 pr-3">Date</th>
                        <th className="py-2 pr-3">Actual</th>
                        <th className="py-2 pr-3">Expected Mean</th>
                        <th className="py-2 pr-3">Z-Score</th>
                        <th className="py-2">Type</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                      {data.anomalies.map((a) => (
                        <tr key={a.date}>
                          <td className="py-2 pr-3 font-mono">{a.date}</td>
                          <td className="py-2 pr-3 font-medium">{formatCurrency(a.actual_revenue)}</td>
                          <td className="py-2 pr-3 text-slate-500">{formatCurrency(a.expected_mean)}</td>
                          <td className="py-2 pr-3 tabular-nums">{a.z_score}σ</td>
                          <td className="py-2"><StatusPill status={a.type === 'drop' ? 'critical' : 'warning'} label={a.type} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </div>

          <Panel title="Model Monitoring Registry" subtitle="Tracked training runs, versions, and evaluation metrics">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 pr-3">Model</th>
                    <th className="py-2 pr-3">Version</th>
                    <th className="py-2 pr-3">Rows</th>
                    <th className="py-2 pr-3">MAE</th>
                    <th className="py-2 pr-3">Baseline MAE</th>
                    <th className="py-2 pr-3">RMSE</th>
                    <th className="py-2 pr-3">MAPE</th>
                    <th className="py-2">Trained At</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {(data.model_registry || []).map((m) => (
                    <tr key={m.id}>
                      <td className="py-2 pr-3 font-medium">{m.model_name}</td>
                      <td className="py-2 pr-3 font-mono text-slate-500">{m.model_version}</td>
                      <td className="py-2 pr-3 tabular-nums">{m.training_rows}</td>
                      <td className="py-2 pr-3 tabular-nums">{formatCurrency(m.mae)}</td>
                      <td className="py-2 pr-3 tabular-nums text-slate-500">{formatCurrency(m.baseline_mae)}</td>
                      <td className="py-2 pr-3 tabular-nums">{formatCurrency(m.rmse)}</td>
                      <td className="py-2 pr-3 tabular-nums">{m.mape !== null ? `${m.mape}%` : '—'}</td>
                      <td className="py-2 text-slate-500">{formatDateTime(m.trained_at)}</td>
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
