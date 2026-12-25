import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import type { AuditLogItem } from "@/types";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { formatDateTime } from "@/lib/utils";

export function AuditLogsPage() {
  const [actionFilter, setActionFilter] = useState("");

  const verify = useQuery({
    queryKey: ["audit-verify"],
    enabled: false,
    queryFn: async () =>
      (await api.get<{ valid: boolean; checked: number; unchained_legacy: number; first_bad_id: number | null; reason: string | null }>(
        "/audit/verify"
      )).data,
  });

  const { data: logs = [], isLoading } = useQuery({
    queryKey: ["audit-logs", actionFilter],
    queryFn: async () => {
      const params = actionFilter ? { action: actionFilter } : {};
      return (await api.get<AuditLogItem[]>("/audit", { params })).data;
    },
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Audit Logs</h1>
          <p className="text-xs text-muted-foreground">Hash-chained record of logins, connections, executions, and approvals.</p>
        </div>
        <div className="flex items-center gap-2">
          {verify.data && (
            <span className={verify.data.valid ? "text-xs text-emerald-600" : "text-xs text-destructive"}>
              {verify.data.valid
                ? `Chain intact: ${verify.data.checked} entries (${verify.data.unchained_legacy} older, unchained)`
                : `Broken at entry #${verify.data.first_bad_id}: ${verify.data.reason}`}
            </span>
          )}
          <Button variant="outline" size="sm" onClick={() => verify.refetch()} disabled={verify.isFetching}>
            Verify integrity
          </Button>
        </div>
        <div className="w-64">
          <Input
            placeholder="Filter by action (e.g. LOGIN, REPORT)..."
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
          />
        </div>
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Timestamp</th>
                <th className="px-4 py-2.5 font-medium">User</th>
                <th className="px-4 py-2.5 font-medium">Action</th>
                <th className="px-4 py-2.5 font-medium">Resource</th>
                <th className="px-4 py-2.5 font-medium">IP</th>
                <th className="px-4 py-2.5 font-medium">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {isLoading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                    Loading audit logs...
                  </td>
                </tr>
              ) : logs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                    No matching audit records.
                  </td>
                </tr>
              ) : (
                logs.map((log) => (
                  <tr key={log.id} className="hover:bg-muted/30">
                    <td className="px-4 py-2 text-muted-foreground whitespace-nowrap">
                      {formatDateTime(log.created_at)}
                    </td>
                    <td className="px-4 py-2 font-medium">{log.username || "system"}</td>
                    <td className="px-4 py-2">
                      <Badge variant="neutral">{log.action}</Badge>
                    </td>
                    <td className="px-4 py-2">
                      {log.resource_type}
                      {log.resource_id ? ` #${log.resource_id}` : ""}
                    </td>
                    <td className="px-4 py-2 font-mono">{log.ip_address || "—"}</td>
                    <td className="px-4 py-2 font-mono text-[11px] text-muted-foreground max-w-xs truncate">
                      {log.details ? JSON.stringify(log.details) : "—"}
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
