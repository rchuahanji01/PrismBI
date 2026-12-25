export type UserRole =
  | "ADMIN"
  | "REPORT_CREATOR"
  | "REPORT_EXECUTOR"
  | "REPORT_REVIEWER"
  | "REPORT_VIEWER";

export interface User {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  mfa_enabled?: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface DashboardSummary {
  total_reports: number;
  executed_today: number;
  successful_executions: number;
  failed_executions: number;
  pending_approvals: number;
  scheduled_reports: number;
  status_breakdown: { status: string; count: number }[];
  daily_trend: { date: string; completed: number; failed: number }[];
  recent_executions: {
    id: number;
    report_id: number;
    report_name: string;
    status: string;
    output_format: string;
    row_count: number | null;
    duration_seconds: number | null;
    created_at: string;
  }[];
}

export interface AuditLogItem {
  id: number;
  user_id: number | null;
  username: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

export type DatabaseType = "POSTGRESQL" | "MYSQL" | "MSSQL" | "ORACLE";

export interface DatabaseConnection {
  id: number;
  name: string;
  description: string | null;
  db_type: DatabaseType;
  host: string;
  port: number;
  database_name: string;
  username: string;
  ssl_mode: string | null;
  is_read_only: boolean;
  status: string;
  last_tested_at: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface SchemaTable {
  schema_name: string;
  table_name: string;
  columns: { name: string; data_type: string; nullable: boolean }[];
}

export interface QueryPreviewResult {
  columns: { name: string; type: string }[];
  rows: Record<string, unknown>[];
  row_count: number;
  truncated: boolean;
  execution_ms: number;
  detected_parameters: string[];
}

export type OutputFormat = "EXCEL" | "PDF" | "CSV";

export interface ReportDefinition {
  id: number;
  name: string;
  description: string | null;
  connection_id: number;
  sql_query: string;
  parameters_schema: Record<string, unknown>[] | null;
  default_format: OutputFormat;
  template_config: Record<string, unknown> | null;
  validation_rules: Record<string, unknown>[] | null;
  requires_approval: boolean;
  current_version: number;
  is_active: boolean;
  created_by_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface ReportExecution {
  id: number;
  report_id: number;
  report_name?: string | null;
  schedule_id: number | null;
  triggered_by_id: number | null;
  status: string;
  output_format: OutputFormat;
  parameters: Record<string, unknown> | null;
  row_count: number | null;
  file_name: string | null;
  file_size_bytes: number | null;
  duration_seconds: number | null;
  retry_count: number;
  failure_reason: string | null;
  validation_results: { passed: boolean; checks: { rule: string; passed: boolean; message: string }[] } | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ReportSchedule {
  id: number;
  report_id: number;
  report_name?: string | null;
  name: string;
  frequency: "DAILY" | "WEEKLY" | "MONTHLY" | "CRON";
  cron_expression: string | null;
  execution_time: string;
  timezone: string;
  output_format: OutputFormat;
  is_enabled: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  created_at: string;
}

export interface ApprovalRequestItem {
  id: number;
  execution_id: number;
  report_id: number;
  report_name?: string | null;
  requested_by_id: number | null;
  reviewed_by_id: number | null;
  status: "PENDING" | "APPROVED" | "REJECTED";
  comments: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface DeliveryConfigItem {
  id: number;
  report_id: number;
  name: string;
  delivery_type: "LOCAL" | "EMAIL" | "SFTP";
  destination: string;
  filename_pattern: string;
  is_enabled: boolean;
  created_at: string;
}

export interface DeliveryLogItem {
  id: number;
  execution_id: number;
  config_id: number | null;
  delivery_type: "LOCAL" | "EMAIL" | "SFTP";
  destination: string;
  status: "PENDING" | "DELIVERED" | "FAILED";
  attempt_count: number;
  error_message: string | null;
  delivered_at: string | null;
  created_at: string;
}

export interface NumericColumnStats {
  sum: number;
  avg: number;
  min: number;
  max: number;
}

export interface ReportRunViewResponse {
  report: ReportDefinition;
  columns: { name: string; type: string }[];
  rows: Record<string, unknown>[];
  row_count: number;
  truncated: boolean;
  execution_ms: number;
  numeric_summary: Record<string, NumericColumnStats>;
}

export interface ReportShareItem {
  id: number;
  report_id: number;
  shared_with_user_id: number | null;
  shared_with_username: string | null;
  shared_with_role: string | null;
  permission: "VIEW" | "EXECUTE" | "EDIT";
  share_token: string | null;
  expires_at: string | null;
  created_at: string;
}

export interface SheetPreviewInfo {
  sheet_name: string;
  row_count: number;
  columns: string[];
  sample_rows: Record<string, unknown>[];
}

export interface InspectFileResponse {
  filename: string;
  file_type: "EXCEL" | "CSV";
  sheets: SheetPreviewInfo[];
}

export interface UploadedDatasetItem {
  id: number;
  name: string;
  source_filename: string;
  file_type: string;
  sheet_name: string | null;
  table_name: string;
  row_count: number;
  columns_meta: { name: string; dtype: string }[] | null;
  connection_id: number | null;
  report_id: number | null;
  created_at: string;
}

export type WidgetType =
  | "KPI_CARD" | "GAUGE" | "BAR_CHART" | "HBAR_CHART" | "STACKED_BAR" | "COMBO" | "LINE_CHART" | "AREA_CHART"
  | "PIE_CHART" | "DONUT_CHART" | "TREEMAP" | "WATERFALL" | "SCATTER" | "MATRIX" | "DATA_TABLE";

export interface DashboardWidgetConfig {
  id: string;
  title: string;
  subtitle?: string;
  report_id: number;
  widget_type: WidgetType;
  col_span: number;
  height_px: number;
  x_key?: string;
  y_key?: string;
  aggregation: "SUM" | "AVG" | "COUNT" | "MIN" | "MAX" | "RAW";
  value_format: "NUMBER" | "CURRENCY" | "PERCENT";
  color: string;
  page?: string | null;
  currency?: string;
  query?: Record<string, unknown> | null;
  rule?: { warn: number; bad: number; direction: string } | null;
}

export interface BIDashboardItem {
  id: number;
  name: string;
  description: string | null;
  global_filters: { name: string; label?: string; type?: string; options?: string[]; default?: unknown }[] | null;
  widgets: DashboardWidgetConfig[] | null;
  is_published: boolean;
  created_at: string;
  updated_at: string;
}
