import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Download, LayoutDashboard } from "lucide-react";
import { api } from "@/services/api";
import type { OutputFormat, ReportDefinition, ReportExecution } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { formatDateTime } from "@/lib/utils";

export function ReportTemplatesPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [selectedFormats, setSelectedFormats] = useState<Record<number, OutputFormat>>({});
  const [lastExecution, setLastExecution] = useState<ReportExecution | null>(null);

  const { data: reports = [], isLoading } = useQuery({
    queryKey: ["reports"],
    queryFn: async () => (await api.get<ReportDefinition[]>("/reports")).data,
  });

  const runMutation = useMutation({
    mutationFn: async ({ report, runAsync }: { report: ReportDefinition; runAsync: boolean }) => {
      const defaults: Record<string, unknown> = {};
      (report.parameters_schema || []).forEach((p) => {
        if (p.name && p.default !== undefined) {
          defaults[String(p.name)] = p.default;
        }
      });
      const fmt = selectedFormats[report.id] || report.default_format;
      const res = await api.post<ReportExecution>("/executions", {
        report_id: report.id,
        output_format: fmt,
        parameters: defaults,
        run_async: runAsync,
      });
      return res.data;
    },
    onSuccess: (exec) => {
      setLastExecution(exec);
      queryClient.invalidateQueries({ queryKey: ["executions"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    },
  });

  const handleDownload = async (executionId: number, fileName: string | null) => {
    const res = await api.get(`/executions/${executionId}/download`, { responseType: "blob" });
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const a = document.createElement("a");
    a.href = url;
    a.download = fileName || `report_${executionId}`;
    a.click();
    window.URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Report Templates</h1>
        <p className="text-xs text-muted-foreground">
          Manage versioned report templates and execute reports in Excel, PDF, or CSV formats.
        </p>
      </div>

      {lastExecution && (
        <Card className="border-primary/40">
          <CardContent className="p-4 flex items-center justify-between text-xs">
            <div>
              <span className="font-semibold">Execution #{lastExecution.id}</span> — Status:{" "}
              <Badge variant={lastExecution.status === "COMPLETED" ? "success" : "default"}>
                {lastExecution.status}
              </Badge>
              {lastExecution.row_count !== null && <span className="ml-2">Rows: {lastExecution.row_count}</span>}
            </div>
            {lastExecution.status === "COMPLETED" && (
              <Button size="sm" onClick={() => handleDownload(lastExecution.id, lastExecution.file_name)}>
                <Download className="h-3.5 w-3.5" />
                <span>Download {lastExecution.output_format}</span>
              </Button>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Configured Report Definitions</CardTitle>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Report Name</th>
                <th className="px-4 py-2.5 font-medium">Version</th>
                <th className="px-4 py-2.5 font-medium">Approval</th>
                <th className="px-4 py-2.5 font-medium">Output Format</th>
                <th className="px-4 py-2.5 font-medium">Updated</th>
                <th className="px-4 py-2.5 font-medium text-right">Run</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {isLoading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                    Loading report templates...
                  </td>
                </tr>
              ) : (
                reports.map((r) => (
                  <tr key={r.id} className="hover:bg-muted/30">
                    <td className="px-4 py-2">
                      <div className="font-medium">{r.name}</div>
                      {r.description && <div className="text-[11px] text-muted-foreground">{r.description}</div>}
                    </td>
                    <td className="px-4 py-2 font-mono">v{r.current_version}</td>
                    <td className="px-4 py-2">
                      <Badge variant={r.requires_approval ? "warning" : "neutral"}>
                        {r.requires_approval ? "MAKER-CHECKER" : "AUTO"}
                      </Badge>
                    </td>
                    <td className="px-4 py-2">
                      <select
                        className="h-7 rounded border border-input bg-card px-2 text-xs"
                        value={selectedFormats[r.id] || r.default_format}
                        onChange={(e) =>
                          setSelectedFormats((prev) => ({ ...prev, [r.id]: e.target.value as OutputFormat }))
                        }
                      >
                        <option value="EXCEL">EXCEL</option>
                        <option value="PDF">PDF</option>
                        <option value="CSV">CSV</option>
                      </select>
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{formatDateTime(r.updated_at)}</td>
                    <td className="px-4 py-2 text-right space-x-1.5 whitespace-nowrap">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => navigate(`/reports/${r.id}/view`)}
                      >
                        <LayoutDashboard className="h-3 w-3" />
                        <span>Open Dashboard</span>
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => runMutation.mutate({ report: r, runAsync: false })}
                        disabled={runMutation.isPending}
                      >
                        <Play className="h-3 w-3" />
                        <span>Run Now</span>
                      </Button>
                      <Button
                        size="sm"
                        onClick={() => runMutation.mutate({ report: r, runAsync: true })}
                        disabled={runMutation.isPending}
                      >
                        <span>Queue Job</span>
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
