export type DataEnvironment = 'demo' | 'sandbox' | 'production';

export type PageId =
  | 'overview'
  | 'sales'
  | 'inventory'
  | 'products'
  | 'customers'
  | 'forecasting'
  | 'alerts'
  | 'sources'
  | 'sql-lab';

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: 'owner' | 'admin' | 'analyst' | 'viewer';
  store_ids: string[];
}

export interface OverviewResponse {
  data_environment: DataEnvironment;
  period_days: number;
  kpis: {
    total_revenue: number;
    gross_sales: number;
    net_revenue: number;
    revenue_today: number;
    orders_today: number;
    order_count: number;
    average_order_value: number;
    units_sold: number;
    discounts: number;
    refund_value: number;
    return_rate_pct: number;
    revenue_growth_pct: number | null;
    gross_profit: number | null;
    gross_margin_pct: number | null;
    margin_available: boolean;
    cost_coverage_pct: number;
    open_alerts: number;
  };
  revenue_trend: Array<{
    date: string;
    net_revenue: number;
    gross_sales: number;
    orders: number;
    units: number;
  }>;
  sales_by_category: Array<{ category: string; revenue: number }>;
  recent_transactions: Array<{
    id: string;
    order_number: string;
    store_id: string;
    channel: string;
    status: string;
    net_amount: number;
    discount_amount: number;
    total_units: number;
    event_time: string;
    ingested_at: string;
  }>;
  freshness: {
    last_ingested_at: string | null;
    age_seconds: number | null;
    status: 'live' | 'recent' | 'stale' | 'no_data';
  };
  stores: Array<{
    id: string;
    name: string;
    provider: string;
    city: string | null;
    connection_status: string;
    data_environment: DataEnvironment;
  }>;
}

export interface SalesResponse {
  data_environment: DataEnvironment;
  period_days: number;
  daily: Array<{
    date: string;
    revenue: number;
    gross: number;
    discounts: number;
    refunds: number;
    orders: number;
    units: number;
  }>;
  hourly: Array<{ hour: number; revenue: number; orders: number }>;
  weekly: Array<{ week: string; revenue: number; orders: number }>;
  monthly: Array<{ month: string; revenue: number; orders: number }>;
  by_channel: Array<{ channel: string; revenue: number; orders: number }>;
  by_product: Array<{
    sku: string;
    product_name: string;
    category: string;
    units: number;
    revenue: number;
    discounts: number;
  }>;
  by_category: Array<{ category: string; units: number; revenue: number; discounts: number }>;
  summary: {
    gross_sales: number;
    discounts: number;
    refunds: number;
    net_revenue: number;
    return_rate_pct: number;
    order_count: number;
  };
}

export interface InventoryItem {
  inventory_id: string;
  store_id: string;
  store_name: string;
  product_id: string;
  sku: string;
  product_name: string;
  category: string;
  on_hand_qty: number;
  reserved_qty: number;
  available_qty: number;
  avg_daily_demand: number;
  demand_std: number;
  lead_time_days: number;
  service_level: number;
  safety_stock: number;
  reorder_point: number;
  days_until_stockout: number | null;
  turnover_ratio: number;
  units_sold_period: number;
  suggested_order_qty: number;
  recommendation: 'reorder_immediately' | 'monitor' | 'sufficient' | 'overstock_risk';
  requires_human_approval: boolean;
  is_dead_stock: boolean;
  unit_price: number;
  unit_cost: number | null;
  inventory_value_at_cost: number | null;
  inventory_value_at_retail: number;
  expected_14d_demand: number;
}

export interface InventoryResponse {
  data_environment: DataEnvironment;
  lookback_days: number;
  summary: {
    total_skus: number;
    low_stock_skus: number;
    out_of_stock_skus: number;
    overstock_skus: number;
    dead_stock_skus: number;
    inventory_value_at_cost: number | null;
    cost_coverage_pct: number;
    inventory_value_at_retail: number;
  };
  items: InventoryItem[];
  recent_movements: Array<{
    id: string;
    sku: string;
    product_name: string;
    movement_type: string;
    quantity_delta: number;
    quantity_after: number;
    reference_type: string | null;
    notes: string | null;
    event_time: string;
  }>;
}

export interface ProductsResponse {
  data_environment: DataEnvironment;
  period_days: number;
  total_revenue: number;
  cost_coverage_pct: number;
  top_products: Array<{
    product_id: string;
    sku: string;
    name: string;
    category: string;
    unit_price: number;
    unit_cost: number | null;
    has_cost_data: boolean;
    units_sold: number;
    avg_daily_demand: number;
    net_revenue: number;
    revenue_share_pct: number;
    gross_profit: number | null;
    gross_margin_pct: number | null;
    discounts: number;
    lifecycle: string;
  }>;
  underperforming: ProductsResponse['top_products'];
  categories: Array<{
    category: string;
    products: number;
    units_sold: number;
    revenue: number;
    gross_profit: number | null;
    margin_pct: number | null;
  }>;
}

export interface CustomersResponse {
  data_environment: DataEnvironment;
  summary: {
    total_customers: number;
    new_customers: number;
    returning_customers: number;
    repeat_purchase_rate_pct: number;
    avg_customer_spend: number;
    avg_purchase_frequency: number;
    avg_clv_observed?: number | null;
  };
  rfm_available: boolean;
  rfm_message: string | null;
  segments: Array<{
    segment: string;
    customers: number;
    revenue: number;
    avg_spend: number;
    avg_frequency: number;
  }>;
  top_customers: Array<{
    customer_id: string;
    customer_ref: string;
    display_label: string;
    region: string | null;
    recency_days: number;
    frequency: number;
    monetary: number;
    avg_order_value: number;
    segment?: string;
  }>;
}

export interface ForecastResponse {
  status: 'ok' | 'insufficient_data';
  data_environment: DataEnvironment;
  history_days: number;
  min_history_days?: number;
  message?: string;
  model: {
    name: string;
    version: string;
    trained_at: string;
    training_start_date: string;
    training_end_date: string;
    holdout_days: number;
  } | null;
  evaluation: {
    mae: number;
    rmse: number;
    mape: number | null;
    baseline_mae: number;
    baseline_rmse: number;
    baseline_mape: number | null;
    beats_baseline: boolean;
  } | null;
  history: Array<{ date: string; actual: number }>;
  backtest?: Array<{ date: string; actual: number; predicted: number; baseline: number }>;
  forecasts: Array<{ date: string; predicted: number; lower_bound: number; upper_bound: number }>;
  anomalies?: Array<{ date: string; actual_revenue: number; expected_mean: number; z_score: number; type: string }>;
  model_registry?: Array<{
    id: string;
    model_task: string;
    model_name: string;
    model_version: string;
    training_rows: number;
    mae: number | null;
    rmse: number | null;
    mape: number | null;
    baseline_mae: number | null;
    trained_at: string;
    status: string;
  }>;
}

export interface AlertsResponse {
  data_environment: DataEnvironment;
  alerts: Array<{
    id: string;
    alert_type: string;
    severity: 'info' | 'warning' | 'critical';
    title: string;
    message: string;
    status: 'open' | 'acknowledged' | 'resolved';
    metadata: Record<string, unknown>;
    created_at: string;
  }>;
}

export interface IntegrationsResponse {
  data_environment: DataEnvironment;
  connectors: Array<{
    provider: string;
    environment: string;
    configured: boolean;
    status: string;
    missing_fields: string[];
    setup: {
      title: string;
      docs: string[];
      required_scopes: string[];
      webhook_topics: string[];
      webhook_endpoint_path: string;
      steps: string[];
    };
  }>;
  monitoring: {
    metrics: {
      total_events: number;
      processed_events: number;
      failed_events: number;
      pending_events: number;
      success_rate_pct: number | null;
      last_event_received_at: string | null;
    };
    stores: Array<{
      id: string;
      name: string;
      provider: string;
      city: string | null;
      connection_status: string;
      updated_at: string;
    }>;
    sync_statuses: Array<{
      id: string;
      provider: string;
      resource_type: string;
      status: string;
      last_successful_sync_at: string | null;
      last_event_received_at: string | null;
      records_synced: number;
      error_count: number;
      last_error: string | null;
    }>;
    recent_events: Array<{
      id: string;
      provider: string;
      topic: string;
      external_event_id: string;
      signature_valid: boolean;
      status: string;
      retry_count: number;
      error_message: string | null;
      event_time: string;
      ingested_at: string;
    }>;
  };
}

export interface SqlLabQuery {
  id: string;
  title: string;
  description: string;
  sql: string;
}

export interface SqlLabResult {
  id: string;
  title: string;
  description: string;
  sql: string;
  data_environment: DataEnvironment;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  row_count: number;
}
