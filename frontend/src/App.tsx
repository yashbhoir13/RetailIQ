import React, { useEffect, useState } from 'react';
import {
  BarChart3,
  Bell,
  Boxes,
  Database,
  LayoutDashboard,
  LineChart,
  LogOut,
  Menu,
  Moon,
  PackageSearch,
  PlugZap,
  Sun,
  TrendingUp,
  Users,
  X,
} from 'lucide-react';
import { AuthScreen } from './components/AuthScreen';
import { useRealtime } from './hooks/useRealtime';
import { AlertsPage } from './pages/AlertsPage';
import { CustomersPage } from './pages/CustomersPage';
import { DataSourcesPage } from './pages/DataSourcesPage';
import { ForecastingPage } from './pages/ForecastingPage';
import { InventoryPage } from './pages/InventoryPage';
import { OverviewPage } from './pages/OverviewPage';
import { ProductsPage } from './pages/ProductsPage';
import { SalesPage } from './pages/SalesPage';
import { SqlLabPage } from './pages/SqlLabPage';
import { clearAuth, getStoredToken, getStoredUser } from './services/api';
import type { AuthUser, DataEnvironment, PageId } from './types/api';

const NAV_ITEMS: Array<{ id: PageId; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: 'overview', label: 'Executive Overview', icon: LayoutDashboard },
  { id: 'sales', label: 'Sales Intelligence', icon: TrendingUp },
  { id: 'inventory', label: 'Inventory Intelligence', icon: Boxes },
  { id: 'products', label: 'Product Intelligence', icon: PackageSearch },
  { id: 'customers', label: 'Customer Intelligence', icon: Users },
  { id: 'forecasting', label: 'Forecasting & ML', icon: LineChart },
  { id: 'alerts', label: 'Business Alerts', icon: Bell },
  { id: 'sources', label: 'Data Sources', icon: PlugZap },
  { id: 'sql-lab', label: 'SQL Analytics Lab', icon: Database },
];

const ENV_BADGE_STYLES: Record<DataEnvironment, string> = {
  demo: 'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800',
  sandbox: 'bg-sky-100 text-sky-800 border-sky-300 dark:bg-sky-950/70 dark:text-sky-300 dark:border-sky-800',
  production: 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-800',
};

export default function App() {
  const [user, setUser] = useState<AuthUser | null>(() => (getStoredToken() ? getStoredUser() : null));
  const [page, setPage] = useState<PageId>('overview');
  const [env, setEnv] = useState<DataEnvironment>('demo');
  const [days, setDays] = useState<number>(30);
  const [dark, setDark] = useState<boolean>(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const { connected } = useRealtime(Boolean(user));

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  useEffect(() => {
    const onUnauthorized = () => setUser(null);
    window.addEventListener('retailiq:unauthorized', onUnauthorized);
    return () => window.removeEventListener('retailiq:unauthorized', onUnauthorized);
  }, []);

  if (!user) {
    return <AuthScreen onAuthenticated={setUser} />;
  }

  const currentNav = NAV_ITEMS.find((n) => n.id === page) || NAV_ITEMS[0];

  const renderPage = () => {
    switch (page) {
      case 'overview':
        return <OverviewPage env={env} days={days} />;
      case 'sales':
        return <SalesPage env={env} days={days} />;
      case 'inventory':
        return <InventoryPage env={env} days={days} />;
      case 'products':
        return <ProductsPage env={env} days={days} />;
      case 'customers':
        return <CustomersPage env={env} />;
      case 'forecasting':
        return <ForecastingPage env={env} />;
      case 'alerts':
        return <AlertsPage env={env} />;
      case 'sources':
        return <DataSourcesPage env={env} />;
      case 'sql-lab':
        return <SqlLabPage env={env} />;
    }
  };

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      {/* Mobile overlay */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-30 bg-slate-950/50 lg:hidden" onClick={() => setSidebarOpen(false)} />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 transform border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 transition-transform lg:static lg:translate-x-0 flex flex-col ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-200 dark:border-slate-800 px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
              <BarChart3 className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight">RetailIQ</div>
              <div className="text-[10px] text-slate-500">Enterprise Retail BI</div>
            </div>
          </div>
          <button className="lg:hidden text-slate-500" onClick={() => setSidebarOpen(false)}>
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = page === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setPage(item.id);
                  setSidebarOpen(false);
                }}
                className={`w-full flex items-center gap-3 rounded-lg px-3 py-2 text-xs font-medium transition ${
                  active
                    ? 'bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300'
                    : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-200 dark:border-slate-800 p-4 text-xs">
          <div className="flex items-center justify-between mb-2">
            <div className="truncate">
              <div className="font-semibold text-slate-800 dark:text-slate-200 truncate">{user.full_name}</div>
              <div className="text-[11px] text-slate-500 uppercase">{user.role}</div>
            </div>
            <button
              onClick={() => {
                clearAuth();
                setUser(null);
              }}
              title="Sign out"
              className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 flex h-16 flex-wrap items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 bg-white/90 dark:bg-slate-900/90 backdrop-blur px-4 lg:px-6">
          <div className="flex items-center gap-3">
            <button className="lg:hidden rounded-md p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => setSidebarOpen(true)}>
              <Menu className="h-5 w-5" />
            </button>
            <h2 className="text-base font-semibold tracking-tight">{currentNav.label}</h2>
            <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider ${ENV_BADGE_STYLES[env]}`}>
              {env === 'demo' ? 'DEMO DATA' : env}
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <span
              className="hidden sm:inline-flex items-center gap-1.5 text-[11px] text-slate-500"
              title="WebSocket real-time feed status"
            >
              <span className={`h-2 w-2 rounded-full ${connected ? 'bg-emerald-500' : 'bg-slate-300 dark:bg-slate-600'}`} />
              {connected ? 'Live WS' : 'Polling'}
            </span>

            <select
              aria-label="Data environment"
              value={env}
              onChange={(e) => setEnv(e.target.value as DataEnvironment)}
              className="rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-2.5 py-1.5 text-xs font-medium"
            >
              <option value="demo">Demo (Synthetic)</option>
              <option value="sandbox">Sandbox</option>
              <option value="production">Production</option>
            </select>

            <select
              aria-label="Date range"
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              className="rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-2.5 py-1.5 text-xs font-medium"
            >
              <option value={7}>Last 7d</option>
              <option value={30}>Last 30d</option>
              <option value={60}>Last 60d</option>
              <option value={90}>Last 90d</option>
            </select>

            <button
              aria-label="Toggle theme"
              onClick={() => setDark((d) => !d)}
              className="rounded-lg border border-slate-200 dark:border-slate-700 p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
          {renderPage()}
        </main>
      </div>
    </div>
  );
}
