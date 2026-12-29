import type {
  AlertsResponse,
  AuthUser,
  CustomersResponse,
  DataEnvironment,
  ForecastResponse,
  IntegrationsResponse,
  InventoryResponse,
  OverviewResponse,
  ProductsResponse,
  SalesResponse,
  SqlLabQuery,
  SqlLabResult,
} from '../types/api';

const TOKEN_KEY = 'retailiq_token';
const USER_KEY = 'retailiq_user';
const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function getStoredUser(): AuthUser | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function saveAuth(token: string, user: AuthUser): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearAuth(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (resp.status === 401) {
    clearAuth();
    window.dispatchEvent(new Event('retailiq:unauthorized'));
    throw new Error('Authentication required');
  }
  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    try {
      const errBody = await resp.json();
      msg = errBody.detail || msg;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export const api = {
  login: (email: string, password: string) =>
    apiFetch<{ access_token: string; user: AuthUser }>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  register: (email: string, full_name: string, password: string) =>
    apiFetch<{ access_token: string; user: AuthUser }>('/api/v1/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, full_name, password }),
    }),
  overview: (env: DataEnvironment, days = 30) =>
    apiFetch<OverviewResponse>(`/api/v1/analytics/overview?data_environment=${env}&days=${days}`),
  sales: (env: DataEnvironment, days = 30, channel = 'all') =>
    apiFetch<SalesResponse>(`/api/v1/analytics/sales?data_environment=${env}&days=${days}&channel=${channel}`),
  inventory: (env: DataEnvironment, lookbackDays = 30) =>
    apiFetch<InventoryResponse>(`/api/v1/analytics/inventory?data_environment=${env}&lookback_days=${lookbackDays}`),
  updatePolicy: (productId: string, payload: { lead_time_days: number; safety_stock_service_level: number; min_reorder_qty: number }) =>
    apiFetch(`/api/v1/inventory/${productId}/policy`, { method: 'PATCH', body: JSON.stringify(payload) }),
  products: (env: DataEnvironment, days = 30) =>
    apiFetch<ProductsResponse>(`/api/v1/analytics/products?data_environment=${env}&days=${days}`),
  customers: (env: DataEnvironment, days = 90) =>
    apiFetch<CustomersResponse>(`/api/v1/analytics/customers?data_environment=${env}&days=${days}`),
  forecast: (env: DataEnvironment, horizonDays = 14) =>
    apiFetch<ForecastResponse>(`/api/v1/forecasting/sales?data_environment=${env}&horizon_days=${horizonDays}`),
  retrainForecast: (env: DataEnvironment, horizonDays = 14) =>
    apiFetch<ForecastResponse>(`/api/v1/forecasting/retrain?data_environment=${env}&horizon_days=${horizonDays}`, { method: 'POST' }),
  alerts: (env: DataEnvironment, status = 'all') =>
    apiFetch<AlertsResponse>(`/api/v1/alerts?data_environment=${env}&status=${status}`),
  updateAlert: (alertId: string, status: 'open' | 'acknowledged' | 'resolved') =>
    apiFetch(`/api/v1/alerts/${alertId}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
  integrations: (env: DataEnvironment) =>
    apiFetch<IntegrationsResponse>(`/api/v1/integrations/status?data_environment=${env}`),
  checkConnector: (provider: string) =>
    apiFetch<{ status: string; message: string; missing_fields: string[] }>(`/api/v1/integrations/${provider}/check`, { method: 'POST' }),
  syncConnector: (provider: string) =>
    apiFetch<{ status: string; message?: string; orders_synced?: number; products_synced?: number }>(`/api/v1/integrations/${provider}/sync`, { method: 'POST' }),
  emitDemoOrder: () =>
    apiFetch<{ kind?: string; order_number?: string; net_amount?: number; synthetic: boolean }>('/api/v1/demo/emit-order', { method: 'POST' }),
  sqlLabCatalog: () => apiFetch<{ queries: SqlLabQuery[] }>('/api/v1/sql-lab/queries'),
  sqlLabExecute: (queryId: string, env: DataEnvironment) =>
    apiFetch<SqlLabResult>(`/api/v1/sql-lab/execute/${queryId}?data_environment=${env}`, { method: 'POST' }),
};
