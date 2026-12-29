import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, CheckCheck } from 'lucide-react';
import { api } from '../services/api';
import type { DataEnvironment } from '../types/api';
import { EmptyState, ErrorState, formatDateTime, LoadingState, Panel, StatusPill } from '../components/UiBits';

export function AlertsPage({ env }: { env: DataEnvironment }) {
  const [statusFilter, setStatusFilter] = useState('all');
  const qc = useQueryClient();

  const { data, isLoading, error } = useQuery({
    queryKey: ['alerts', env, statusFilter],
    queryFn: () => api.alerts(env, statusFilter),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: 'acknowledged' | 'resolved' }) => api.updateAlert(id, status),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['alerts', env] });
      qc.invalidateQueries({ queryKey: ['overview', env] });
    },
  });

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!data) return null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-500">
          Automated operational alerts for low stock, stockouts, sales anomalies, revenue drops, and sync failures.
        </p>
        <div className="flex gap-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-1 text-xs">
          {['all', 'open', 'acknowledged', 'resolved'].map((st) => (
            <button
              key={st}
              onClick={() => setStatusFilter(st)}
              className={`rounded-md px-3 py-1 font-medium capitalize transition ${
                statusFilter === st ? 'bg-indigo-600 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {data.alerts.length === 0 ? (
        <EmptyState title="No alerts" description={`No ${statusFilter === 'all' ? '' : statusFilter + ' '}alerts in ${env.toUpperCase()}.`} />
      ) : (
        <Panel title={`Business Alerts (${data.alerts.length})`}>
          <div className="space-y-3">
            {data.alerts.map((a) => (
              <div
                key={a.id}
                className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-slate-200 dark:border-slate-800 p-4"
              >
                <div className="space-y-1 max-w-3xl">
                  <div className="flex items-center gap-2 flex-wrap">
                    <StatusPill status={a.severity} />
                    <StatusPill status={a.status} />
                    <span className="text-[11px] font-mono uppercase text-slate-500">{a.alert_type.replace(/_/g, ' ')}</span>
                    <span className="text-[11px] text-slate-400">• {formatDateTime(a.created_at)}</span>
                  </div>
                  <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">{a.title}</h4>
                  <p className="text-xs text-slate-600 dark:text-slate-400">{a.message}</p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {a.status === 'open' && (
                    <button
                      onClick={() => updateMutation.mutate({ id: a.id, status: 'acknowledged' })}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
                    >
                      <Check className="h-3.5 w-3.5" /> Acknowledge
                    </button>
                  )}
                  {a.status !== 'resolved' && (
                    <button
                      onClick={() => updateMutation.mutate({ id: a.id, status: 'resolved' })}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-emerald-700"
                    >
                      <CheckCheck className="h-3.5 w-3.5" /> Resolve
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
}
