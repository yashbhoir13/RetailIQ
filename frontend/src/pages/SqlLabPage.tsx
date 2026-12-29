import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Database, Play } from 'lucide-react';
import { api } from '../services/api';
import type { DataEnvironment } from '../types/api';
import { ErrorState, LoadingState, Panel } from '../components/UiBits';

export function SqlLabPage({ env }: { env: DataEnvironment }) {
  const [selectedId, setSelectedId] = useState<string>('monthly_revenue');
  const { data: catalog, isLoading, error } = useQuery({
    queryKey: ['sql-lab-catalog'],
    queryFn: () => api.sqlLabCatalog(),
  });

  const runMutation = useMutation({
    mutationFn: (id: string) => api.sqlLabExecute(id, env),
  });

  useEffect(() => {
    if (selectedId) {
      runMutation.mutate(selectedId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId, env]);

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={(error as Error).message} />;
  if (!catalog) return null;

  const selected = catalog.queries.find((q) => q.id === selectedId) || catalog.queries[0];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
      <div className="lg:col-span-1 space-y-2">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 px-1 mb-2">
          Curated SQL Queries
        </div>
        {catalog.queries.map((q) => (
          <button
            key={q.id}
            onClick={() => setSelectedId(q.id)}
            className={`w-full text-left rounded-xl border p-3 transition ${
              selectedId === q.id
                ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-950/40'
                : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 hover:border-slate-300 dark:hover:border-slate-700'
            }`}
          >
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-900 dark:text-slate-100">
              <Database className="h-3.5 w-3.5 text-indigo-600" />
              {q.title}
            </div>
            <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">{q.description}</p>
          </button>
        ))}
      </div>

      <div className="lg:col-span-3 space-y-6">
        <Panel
          title={selected.title}
          subtitle={`${selected.description} • Bound parameter :env = '${env}'`}
          action={
            <button
              onClick={() => runMutation.mutate(selected.id)}
              disabled={runMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
            >
              <Play className="h-3.5 w-3.5" /> Run Query
            </button>
          }
        >
          <pre className="overflow-x-auto rounded-lg bg-slate-950 p-4 text-[11px] leading-relaxed text-emerald-300 font-mono">
            {selected.sql}
          </pre>
        </Panel>

        <Panel
          title={`Query Results (${runMutation.data?.row_count ?? 0} rows)`}
          subtitle="Read-only allowlisted parameterized SQL execution"
        >
          {runMutation.isPending ? (
            <LoadingState message="Executing SQL query..." />
          ) : runMutation.error ? (
            <ErrorState message={(runMutation.error as Error).message} />
          ) : runMutation.data && runMutation.data.rows.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    {runMutation.data.columns.map((col) => (
                      <th key={col} className="py-2 pr-4 font-mono font-medium whitespace-nowrap">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {runMutation.data.rows.map((row, idx) => (
                    <tr key={idx}>
                      {runMutation.data.columns.map((col) => (
                        <td key={col} className="py-2 pr-4 font-mono whitespace-nowrap text-slate-700 dark:text-slate-300">
                          {row[col] === null || row[col] === undefined ? 'NULL' : String(row[col])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-slate-500 py-8 text-center">Query returned 0 rows for environment {env.toUpperCase()}.</p>
          )}
        </Panel>
      </div>
    </div>
  );
}
