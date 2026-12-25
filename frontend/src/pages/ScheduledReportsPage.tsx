import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { api } from "@/services/api";
import type { OutputFormat, ReportDefinition, ReportSchedule } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { apiError, formatDateTime } from "@/lib/utils";

export function ScheduledReportsPage() {
  const queryClient = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [reportId, setReportId] = useState<number | "">("");
  const [name, setName] = useState("");
  const [frequency, setFrequency] = useState<"DAILY" | "WEEKLY" | "MONTHLY" | "CRON">("DAILY");
  const [executionTime, setExecutionTime] = useState("08:00");
  const [cron, setCron] = useState("0 8 * * 1-5");
  const [timeZone, setTimeZone] = useState(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
  const [formError, setFormError] = useState<string | null>(null);
  const [outputFormat, setOutputFormat] = useState<OutputFormat>("EXCEL");

  const { data: reports = [] } = useQuery({
    queryKey: ["reports"],
    queryFn: async () => {
      const list = (await api.get<ReportDefinition[]>("/reports")).data;
      if (list.length > 0 && reportId === "") setReportId(list[0].id);
      return list;
    },
  });

  const { data: schedules = [], isLoading } = useQuery({
    queryKey: ["schedules"],
    queryFn: async () => (await api.get<ReportSchedule[]>("/schedules")).data,
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      await api.post("/schedules", {
        report_id: Number(reportId),
        name,
        frequency,
        execution_time: executionTime,
        output_format: outputFormat,
        timezone: timeZone,
        cron_expression: frequency === "CRON" ? cron : null,
        is_enabled: true,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["schedules"] });
      setShowForm(false);
      setName("");
      setFormError(null);
    },
    onError: (err: unknown) => setFormError(apiError(err, "Could not save the schedule")),
  });

  const toggleMutation = useMutation({
    mutationFn: async (s: ReportSchedule) => {
      await api.patch(`/schedules/${s.id}/toggle`, { is_enabled: !s.is_enabled });
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["schedules"] }),
  });

  const deleteMutation = useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/schedules/${id}`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["schedules"] }),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Scheduled Reports</h1>
          <p className="text-xs text-muted-foreground">
            Persistent recurring schedules executed via APScheduler and Celery workers.
          </p>
        </div>
        <Button size="sm" onClick={() => setShowForm((s) => !s)}>
          <Plus className="h-4 w-4" />
          <span>{showForm ? "Cancel" : "New Schedule"}</span>
        </Button>
      </div>

      {showForm && (
        <Card>
          <CardHeader>
            <CardTitle>Create Recurring Schedule</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-5 gap-3">
              <select
                className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                value={reportId}
                onChange={(e) => setReportId(Number(e.target.value))}
                required
              >
                {reports.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
              <Input placeholder="Schedule Name" value={name} onChange={(e) => setName(e.target.value)} required />
              <select
                className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                value={frequency}
                onChange={(e) => setFrequency(e.target.value as "DAILY" | "WEEKLY" | "MONTHLY" | "CRON")}
              >
                <option value="DAILY">DAILY</option>
                <option value="WEEKLY">WEEKLY</option>
                <option value="MONTHLY">MONTHLY</option>
                <option value="CRON">CRON</option>
              </select>
              {frequency === "CRON" ? (
                <Input placeholder="min hour day month weekday" value={cron} onChange={(e) => setCron(e.target.value)} required />
              ) : (
                <Input type="time" value={executionTime} onChange={(e) => setExecutionTime(e.target.value)} required />
              )}
              <Input placeholder="Time zone, e.g. Asia/Kolkata" value={timeZone} onChange={(e) => setTimeZone(e.target.value)} required />
              {formError && <div className="text-xs text-destructive">{formError}</div>}
              <div className="flex gap-2">
                <select
                  className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                  value={outputFormat}
                  onChange={(e) => setOutputFormat(e.target.value as OutputFormat)}
                >
                  <option value="EXCEL">EXCEL</option>
                  <option value="PDF">PDF</option>
                  <option value="CSV">CSV</option>
                </select>
                <Button type="submit" disabled={createMutation.isPending}>
                  Save
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Name</th>
                <th className="px-4 py-2.5 font-medium">Report</th>
                <th className="px-4 py-2.5 font-medium">Frequency</th>
                <th className="px-4 py-2.5 font-medium">Time</th>
                <th className="px-4 py-2.5 font-medium">Next Run</th>
                <th className="px-4 py-2.5 font-medium">State</th>
                <th className="px-4 py-2.5 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {isLoading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                    Loading schedules...
                  </td>
                </tr>
              ) : schedules.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                    No schedules configured.
                  </td>
                </tr>
              ) : (
                schedules.map((s) => (
                  <tr key={s.id} className="hover:bg-muted/30">
                    <td className="px-4 py-2 font-medium">{s.name}</td>
                    <td className="px-4 py-2">{s.report_name || `#${s.report_id}`}</td>
                    <td className="px-4 py-2">{s.frequency}</td>
                    <td className="px-4 py-2 font-mono">{s.frequency === "CRON" ? s.cron_expression : `${s.execution_time} ${s.timezone}`}</td>
                    <td className="px-4 py-2 text-muted-foreground">{formatDateTime(s.next_run_at)}</td>
                    <td className="px-4 py-2">
                      <Badge variant={s.is_enabled ? "success" : "neutral"}>
                        {s.is_enabled ? "ENABLED" : "DISABLED"}
                      </Badge>
                    </td>
                    <td className="px-4 py-2 text-right space-x-1">
                      <Button variant="outline" size="sm" onClick={() => toggleMutation.mutate(s)}>
                        {s.is_enabled ? "Disable" : "Enable"}
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => deleteMutation.mutate(s.id)}>
                        <Trash2 className="h-3.5 w-3.5 text-destructive" />
                      </Button>
                    </td>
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
