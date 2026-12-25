import { useQuery } from "@tanstack/react-query";
import {
  FileSpreadsheet,
  PlayCircle,
  CheckCircle2,
  XCircle,
  Clock,
  ShieldCheck,
} from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { api } from "@/services/api";
import type { DashboardSummary } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import { formatDateTime } from "@/lib/utils";

export function DashboardPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: async () => {
      const res = await api.get<DashboardSummary>("/dashboard/summary");
      return res.data;
    },
    refetchInterval: 15000,
  });

  if (isLoading) {
    return <div className="text-sm text-muted-foreground">Loading operational metrics...</div>;
  }
  if (error || !data) {
    return <div className="text-sm text-destructive">Failed to load dashboard metrics.</div>;
  }

  const kpis = [
    { label: "Total Configured Reports", value: data.total_reports, icon: FileSpreadsheet, color: "text-primary" },
    { label: "Executed Today", value: data.executed_today, icon: PlayCircle, color: "text-blue-600" },
    { label: "Successful Executions", value: data.successful_executions, icon: CheckCircle2, color: "text-emerald-600" },
    { label: "Failed Executions", value: data.failed_executions, icon: XCircle, color: "text-red-600" },
    { label: "Pending Approval", value: data.pending_approvals, icon: ShieldCheck, color: "text-amber-600" },
    { label: "Scheduled Reports", value: data.scheduled_reports, icon: Clock, color: "text-indigo-600" },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Operations Dashboard</h1>
        <p className="text-xs text-muted-foreground">
          Real-time overview of configured reports, execution throughput, approvals, and schedules.
        </p>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <Card key={kpi.label}>
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-muted-foreground">{kpi.label}</span>
                  <Icon className={`h-4 w-4 ${kpi.color}`} />
                </div>
                <div className="mt-2 text-2xl font-bold tabular-nums">{kpi.value}</div>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Charts + Status Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>7-Day Execution Trend</CardTitle>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.daily_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="completed" name="Completed" fill="#10b981" radius={[3, 3, 0, 0]} />
                <Bar dataKey="failed" name="Failed" fill="#ef4444" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Job Status Breakdown</CardTitle>
          </CardHeader>
          <CardContent>
            {data.status_breakdown.length === 0 ? (
              <div className="text-xs text-muted-foreground py-8 text-center">No executions recorded yet.</div>
            ) : (
              <div className="space-y-2.5">
                {data.status_breakdown.map((item) => (
                  <div key={item.status} className="flex items-center justify-between text-xs">
                    <StatusBadge status={item.status} />
                    <span className="font-semibold tabular-nums">{item.count}</span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Recent Executions */}
      <Card>
        <CardHeader>
          <CardTitle>Recent Execution Activity</CardTitle>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">ID</th>
                <th className="px-4 py-2.5 font-medium">Report</th>
                <th className="px-4 py-2.5 font-medium">Format</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Rows</th>
                <th className="px-4 py-2.5 font-medium">Duration</th>
                <th className="px-4 py-2.5 font-medium">Started</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {data.recent_executions.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                    No report executions yet. Run a report from Report Templates or Report Designer.
                  </td>
                </tr>
              ) : (
                data.recent_executions.map((ex) => (
                  <tr key={ex.id} className="hover:bg-muted/30">
                    <td className="px-4 py-2 font-mono">#{ex.id}</td>
                    <td className="px-4 py-2 font-medium">{ex.report_name}</td>
                    <td className="px-4 py-2">{ex.output_format}</td>
                    <td className="px-4 py-2">
                      <StatusBadge status={ex.status} />
                    </td>
                    <td className="px-4 py-2 tabular-nums">{ex.row_count ?? "—"}</td>
                    <td className="px-4 py-2 tabular-nums">
                      {ex.duration_seconds !== null ? `${ex.duration_seconds.toFixed(2)}s` : "—"}
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{formatDateTime(ex.created_at)}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
}
