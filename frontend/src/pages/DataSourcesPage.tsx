import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, ExternalLink, Play, RefreshCw, Zap } from 'lucide-react';
import { api } from '../services/api';
import type { DataEnvironment } from '../types/api';
import { ErrorState, formatDateTime, KpiCard, LoadingState, Panel, StatusPill } from '../components/UiBits';

export function DataSourcesPage({ env }: { env: DataEnvironment }) {
  const qc = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ['integrations', env],
    queryFn: () => api.integrations(env),
    refetchInterval: 20000,
  });

  const emitMutation = useMutation({
    mutationFn: () => api.emitDemoOrder(),
    onSuccess: (res) => {
      setNotice(`Synthetic DEMO order ${res.order_number || ''} ingested through webhook -> DB -> analytics -> WebSocket pipeline.`);
      qc.invalidateQueries({ queryKey: ['integrations'] });
      qc.invalidateQueries({ queryKey: ['overview'] });
      qc.invalidateQueries({ queryKey: ['sales'] });
      qc.invalidateQueries({ queryKey: ['inventory'] });
    },
  });

  const checkMutation = useMutation({
    mutationFn: (provider: string) => api.checkConnector(provider),
    onSuccess: (res) => setNotice(`${res.status.toUpperCase()}: ${res.message}`),
  });

  const syncMutation = useMutation({
    mutationFn: (provider: string) => api.syncConnector(provider),
    onSuccess: (res) => {
      setNotice(res.message || `Synced ${res.orders_synced ?? 0} orders and ${res.products_synced ?? 0} products.`);
      qc.invalidateQueries({ queryKey: ['integrations'] });
    },
  });

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!data) return null;

  const { connectors, monitoring } = data;

  return (
    <div className="space-y-6">
      {notice && (
        <div className="flex items-center gap-2 rounded-xl border border-indigo-200 dark:border-indigo-900 bg-indigo-50 dark:bg-indigo-950/40 px-4 py-3 text-xs text-indigo-800 dark:text-indigo-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard title="Total Events" value={String(monitoring.metrics.total_events)} subtitle={`Env: ${env.toUpperCase()}`} />
        <KpiCard title="Processed" value={String(monitoring.metrics.processed_events)} />
        <KpiCard title="Failed / Pending" value={`${monitoring.metrics.failed_events} / ${monitoring.metrics.pending_events}`} />
        <KpiCard
          title="Success Rate"
          value={monitoring.metrics.success_rate_pct !== null ? `${monitoring.metrics.success_rate_pct}%` : '—'}
          subtitle={`Last event: ${formatDateTime(monitoring.metrics.last_event_received_at)}`}
        />
      </div>

      {/* Live Demo Event Trigger (explicitly isolated to DEMO environment) */}
      <Panel
        title="Real-Time Pipeline Test (DEMO Environment Only)"
        subtitle="Emits a clearly labelled synthetic order into webhook_events -> durable worker -> orders/inventory -> star schema -> WebSocket broadcast."
        action={
          <button
            onClick={() => emitMutation.mutate()}
            disabled={emitMutation.isPending}
            className="inline-flex items-center gap-2 rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-amber-700 disabled:opacity-60"
          >
            <Zap className="h-3.5 w-3.5" />
            {emitMutation.isPending ? 'Ingesting...' : 'Emit Synthetic DEMO Order'}
          </button>
        }
      >
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Synthetic DEMO orders are strictly tagged <code className="font-mono">data_environment=&apos;demo&apos;</code> and never appear in <code className="font-mono">sandbox</code> or <code className="font-mono">production</code> analytics.
        </p>
      </Panel>

      {/* External Connectors */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {connectors.map((c) => (
          <Panel
            key={c.provider}
            title={c.setup.title}
            subtitle={`Target environment: ${c.environment.toUpperCase()} • Webhook: ${c.setup.webhook_endpoint_path}`}
            action={<StatusPill status={c.configured ? 'connected' : 'configuration_required'} label={c.configured ? 'configured' : 'configuration required'} />}
          >
            <div className="space-y-4 text-xs">
              {!c.configured && (
                <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 p-3">
                  <div className="font-semibold text-slate-800 dark:text-slate-200 mb-1">Missing Environment Configuration:</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-600 dark:text-slate-400 font-mono text-[11px]">
                    {c.missing_fields.map((f) => <li key={f}>{f}</li>)}
                  </ul>
                </div>
              )}

              <div>
                <div className="font-semibold text-slate-800 dark:text-slate-200 mb-1">Authorization Steps:</div>
                <ol className="list-decimal pl-4 space-y-1 text-slate-600 dark:text-slate-400">
                  {c.setup.steps.map((st, idx) => <li key={idx}>{st}</li>)}
                </ol>
              </div>

              <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={() => checkMutation.mutate(c.provider)}
                  disabled={checkMutation.isPending}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Test Connection
                </button>
                <button
                  onClick={() => syncMutation.mutate(c.provider)}
                  disabled={syncMutation.isPending}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  <Play className="h-3.5 w-3.5" /> Manual Sync
                </button>
                {c.setup.docs[0] && (
                  <a
                    href={c.setup.docs[0]}
                    target="_blank"
                    rel="noreferrer"
                    className="ml-auto inline-flex items-center gap-1 text-indigo-600 hover:underline"
                  >
                    Official Docs <ExternalLink className="h-3 w-3" />
                  </a>
                )}
              </div>
            </div>
          </Panel>
        ))}
      </div>

      {/* Webhook Events Table */}
      <Panel title="Recent Webhook & Ingestion Events" subtitle="Durable audit queue with event_time, ingested_at, signature verification & retries">
        {monitoring.recent_events.length === 0 ? (
          <p className="text-xs text-slate-500 py-8 text-center">No webhook events recorded in {env.toUpperCase()} yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                  <th className="py-2 pr-3">Provider</th>
                  <th className="py-2 pr-3">Topic</th>
                  <th className="py-2 pr-3">External Event ID</th>
                  <th className="py-2 pr-3">Signature</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Retries</th>
                  <th className="py-2">Ingested At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {monitoring.recent_events.map((ev) => (
                  <tr key={ev.id}>
                    <td className="py-2 pr-3 uppercase font-medium">{ev.provider}</td>
                    <td className="py-2 pr-3 font-mono">{ev.topic}</td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-500 max-w-[180px] truncate">{ev.external_event_id}</td>
                    <td className="py-2 pr-3">{ev.signature_valid ? <span className="text-emerald-600 font-medium">valid</span> : <span className="text-amber-600">unverified</span>}</td>
                    <td className="py-2 pr-3"><StatusPill status={ev.status} /></td>
                    <td className="py-2 pr-3 tabular-nums">{ev.retry_count}</td>
                    <td className="py-2 text-slate-500">{formatDateTime(ev.ingested_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
