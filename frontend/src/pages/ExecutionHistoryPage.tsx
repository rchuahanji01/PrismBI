import { useAuth } from "@/hooks/useAuth";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RotateCcw } from "lucide-react";
import { api } from "@/services/api";
import type { ReportExecution } from "@/types";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { StatusBadge } from "@/components/ui/status-badge";
import { formatBytes, formatDateTime } from "@/lib/utils";

export function ExecutionHistoryPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();

  const { data: executions = [], isLoading } = useQuery({
    queryKey: ["executions"],
    queryFn: async () => (await api.get<ReportExecution[]>("/executions")).data,
    refetchInterval: 10000,
  });

  const retryMutation = useMutation({
    mutationFn: async (id: number) => {
      await api.post(`/executions/${id}/retry`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["executions"] }),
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
        <h1 className="text-xl font-bold tracking-tight">Execution History</h1>
        <p className="text-xs text-muted-foreground">
          Monitor report job lifecycle, validation outcomes, retries, and download generated artifacts.
        </p>
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">ID</th>
                <th className="px-4 py-2.5 font-medium">Report</th>
                <th className="px-4 py-2.5 font-medium">Format</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Rows</th>
                <th className="px-4 py-2.5 font-medium">Size</th>
                <th className="px-4 py-2.5 font-medium">Duration</th>
                <th className="px-4 py-2.5 font-medium">Created</th>
                <th className="px-4 py-2.5 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {isLoading ? (
                <tr>
                  <td colSpan={9} className="px-4 py-6 text-center text-muted-foreground">
                    Loading execution history...
                  </td>
                </tr>
              ) : executions.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-6 text-center text-muted-foreground">
                    No executions recorded.
                  </td>
                </tr>
              ) : (
                executions.map((ex) => (
                  <tr key={ex.id} className="hover:bg-muted/30">
                    <td className="px-4 py-2 font-mono">#{ex.id}</td>
                    <td className="px-4 py-2">
                      <div className="font-medium">{ex.report_name || `Report #${ex.report_id}`}</div>
                      {ex.failure_reason && (
                        <div className="text-[11px] text-destructive max-w-xs truncate">{ex.failure_reason}</div>
                      )}
                    </td>
                    <td className="px-4 py-2">{ex.output_format}</td>
                    <td className="px-4 py-2">
                      <StatusBadge status={ex.status} />
                    </td>
                    <td className="px-4 py-2 tabular-nums">{ex.row_count ?? "—"}</td>
                    <td className="px-4 py-2 tabular-nums">{formatBytes(ex.file_size_bytes)}</td>
                    <td className="px-4 py-2 tabular-nums">
                      {ex.duration_seconds !== null ? `${ex.duration_seconds.toFixed(2)}s` : "—"}
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{formatDateTime(ex.created_at)}</td>
                    <td className="px-4 py-2 text-right space-x-1 whitespace-nowrap">
                      {(ex.status === "COMPLETED" ||
                        (ex.status === "AWAITING_APPROVAL" && ["ADMIN", "REPORT_REVIEWER"].includes(user?.role ?? ""))) &&
                        ex.file_name && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => handleDownload(ex.id, ex.file_name)}
                        >
                          <Download className="h-3 w-3" />
                          <span>Download</span>
                        </Button>
                      )}
                      {ex.status === "FAILED" && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => retryMutation.mutate(ex.id)}
                          disabled={retryMutation.isPending}
                        >
                          <RotateCcw className="h-3 w-3" />
                          <span>Retry</span>
                        </Button>
                      )}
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
