import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { api } from "@/services/api";
import type { ApprovalRequestItem } from "@/types";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { StatusBadge } from "@/components/ui/status-badge";
import { formatDateTime } from "@/lib/utils";

export function ApprovalsPage() {
  const queryClient = useQueryClient();
  const [comments, setComments] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);

  const { data: approvals = [], isLoading } = useQuery({
    queryKey: ["approvals"],
    queryFn: async () => (await api.get<ApprovalRequestItem[]>("/approvals")).data,
  });

  const decisionMutation = useMutation({
    mutationFn: async ({ id, action }: { id: number; action: "approve" | "reject" }) => {
      await api.post(`/approvals/${id}/${action}`, { comments: comments[id] || null });
    },
    onSuccess: () => {
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
      queryClient.invalidateQueries({ queryKey: ["executions"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(detail || "Action not permitted");
    },
  });

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Maker-Checker Approvals</h1>
        <p className="text-xs text-muted-foreground">
          Review generated reports before delivery. Report creators cannot approve their own reports.
        </p>
      </div>

      {error && (
        <div className="rounded border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-700 dark:text-red-400">
          {error}
        </div>
      )}

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Approval ID</th>
                <th className="px-4 py-2.5 font-medium">Report</th>
                <th className="px-4 py-2.5 font-medium">Execution</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Requested</th>
                <th className="px-4 py-2.5 font-medium">Reviewer Comment</th>
                <th className="px-4 py-2.5 font-medium text-right">Decision</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {isLoading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                    Loading approval queue...
                  </td>
                </tr>
              ) : approvals.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                    No approval requests pending or recorded.
                  </td>
                </tr>
              ) : (
                approvals.map((a) => (
                  <tr key={a.id} className="hover:bg-muted/30">
                    <td className="px-4 py-2 font-mono">#{a.id}</td>
                    <td className="px-4 py-2 font-medium">{a.report_name || `Report #${a.report_id}`}</td>
                    <td className="px-4 py-2 font-mono">Exec #{a.execution_id}</td>
                    <td className="px-4 py-2">
                      <StatusBadge status={a.status} />
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{formatDateTime(a.created_at)}</td>
                    <td className="px-4 py-2">
                      {a.status === "PENDING" ? (
                        <Input
                          className="h-7 text-xs w-48"
                          placeholder="Note (required to reject)"
                          value={comments[a.id] || ""}
                          onChange={(e) => setComments((prev) => ({ ...prev, [a.id]: e.target.value }))}
                        />
                      ) : (
                        <span className="text-muted-foreground">{a.comments || "—"}</span>
                      )}
                    </td>
                    <td className="px-4 py-2 text-right space-x-1 whitespace-nowrap">
                      {a.status === "PENDING" && (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => decisionMutation.mutate({ id: a.id, action: "approve" })}
                          >
                            <Check className="h-3.5 w-3.5 text-emerald-600" />
                            <span>Approve</span>
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => decisionMutation.mutate({ id: a.id, action: "reject" })}
                          >
                            <X className="h-3.5 w-3.5 text-destructive" />
                            <span>Reject</span>
                          </Button>
                        </>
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
