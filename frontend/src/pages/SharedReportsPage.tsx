import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ExternalLink } from "lucide-react";
import { api } from "@/services/api";
import type { ReportDefinition } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

export function SharedReportsPage() {
  const navigate = useNavigate();
  const { data: reports = [], isLoading } = useQuery({
    queryKey: ["shared-with-me"],
    queryFn: async () => (await api.get<ReportDefinition[]>("/reports/shared-with-me")).data,
  });

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Shared With Me</h1>
        <p className="text-xs text-muted-foreground">
          Interactive banking reports shared with your user account or role.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Accessible Shared Reports</CardTitle>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-muted/50 border-b text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Report Name</th>
                <th className="px-4 py-2.5 font-medium">Format</th>
                <th className="px-4 py-2.5 font-medium">Version</th>
                <th className="px-4 py-2.5 font-medium text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {isLoading ? (
                <tr>
                  <td colSpan={4} className="px-4 py-6 text-center text-muted-foreground">
                    Loading shared reports...
                  </td>
                </tr>
              ) : reports.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-6 text-center text-muted-foreground">
                    No reports have been shared with your role or account yet.
                  </td>
                </tr>
              ) : (
                reports.map((r) => (
                  <tr key={r.id} className="hover:bg-muted/30">
                    <td className="px-4 py-2">
                      <div className="font-medium">{r.name}</div>
                      <div className="text-[11px] text-muted-foreground">{r.description}</div>
                    </td>
                    <td className="px-4 py-2">
                      <Badge variant="default">{r.default_format}</Badge>
                    </td>
                    <td className="px-4 py-2 font-mono">v{r.current_version}</td>
                    <td className="px-4 py-2 text-right">
                      <Button size="sm" onClick={() => navigate(`/reports/${r.id}/view`)}>
                        <ExternalLink className="h-3.5 w-3.5" />
                        <span>Open Dashboard</span>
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
