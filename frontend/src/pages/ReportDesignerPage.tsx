import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Save } from "lucide-react";
import { api } from "@/services/api";
import type { DatabaseConnection, OutputFormat, QueryPreviewResult, SchemaTable } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

export function ReportDesignerPage() {
  const queryClient = useQueryClient();
  const [connectionId, setConnectionId] = useState<number | "">("");
  const [sqlQuery, setSqlQuery] = useState(
    "SELECT b.branch_code, b.branch_name, a.account_id, a.customer_name, a.current_balance, a.status\nFROM demo_banking.accounts a\nJOIN demo_banking.branches b ON a.branch_code = b.branch_code\nWHERE a.status = :status\nORDER BY a.current_balance DESC"
  );
  const [paramsJson, setParamsJson] = useState('{"status": "ACTIVE"}');
  const [previewData, setPreviewData] = useState<QueryPreviewResult | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const pageSize = 15;

  const [reportName, setReportName] = useState("");
  const [reportDesc, setReportDesc] = useState("");
  const [defaultFormat, setDefaultFormat] = useState<OutputFormat>("EXCEL");
  const [requiresApproval, setRequiresApproval] = useState(false);
  const [chartType, setChartType] = useState<"bar" | "line" | "area" | "pie">("bar");
  const [chartXKey, setChartXKey] = useState("");
  const [chartYKey, setChartYKey] = useState("");
  const [currencyCols, setCurrencyCols] = useState("");
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  const { data: connections = [] } = useQuery({
    queryKey: ["connections"],
    queryFn: async () => {
      const list = (await api.get<DatabaseConnection[]>("/connections")).data;
      if (list.length > 0 && connectionId === "") {
        setConnectionId(list[0].id);
      }
      return list;
    },
  });

  const { data: schemaTables = [] } = useQuery({
    queryKey: ["designer-schema", connectionId],
    enabled: connectionId !== "",
    queryFn: async () => (await api.get<SchemaTable[]>(`/connections/${connectionId}/schema`)).data,
  });

  const previewMutation = useMutation({
    mutationFn: async () => {
      let parsedParams: Record<string, unknown> = {};
      if (paramsJson.trim()) {
        parsedParams = JSON.parse(paramsJson);
      }
      const res = await api.post<QueryPreviewResult>("/reports/preview", {
        connection_id: Number(connectionId),
        sql_query: sqlQuery,
        parameters: parsedParams,
        limit: 200,
      });
      return res.data;
    },
    onSuccess: (data) => {
      setPreviewData(data);
      setPreviewError(null);
      setPage(1);
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setPreviewError(detail || (err instanceof Error ? err.message : "Query preview failed"));
    },
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      let parsedParams: Record<string, unknown> = {};
      if (paramsJson.trim()) {
        parsedParams = JSON.parse(paramsJson);
      }
      const paramSchema = Object.entries(parsedParams).map(([key, val]) => ({
        name: key,
        type: typeof val,
        default: val,
        required: true,
      }));
      await api.post("/reports", {
        name: reportName,
        description: reportDesc || null,
        connection_id: Number(connectionId),
        sql_query: sqlQuery,
        parameters_schema: paramSchema,
        default_format: defaultFormat,
        requires_approval: requiresApproval,
        template_config: {
          title: reportName,
          pdf_orientation: "landscape",
          currency_columns: currencyCols
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
          totals_columns: currencyCols
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
          chart_config: {
            type: chartType,
            x_key: chartXKey || undefined,
            y_key: chartYKey || undefined,
            title: `${reportName} — Visual Summary`,
          },
        },
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["reports"] });
      setSaveMessage("Report definition saved successfully.");
      setReportName("");
      setReportDesc("");
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setSaveMessage(detail || "Failed to save report definition.");
    },
  });

  const handleSave = (e: FormEvent) => {
    e.preventDefault();
    setSaveMessage(null);
    saveMutation.mutate();
  };

  const totalPages = previewData ? Math.max(1, Math.ceil(previewData.rows.length / pageSize)) : 1;
  const pagedRows = previewData ? previewData.rows.slice((page - 1) * pageSize, page * pageSize) : [];

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold tracking-tight">SQL Report Designer</h1>
        <p className="text-xs text-muted-foreground">
          Author parameterized read-only SQL queries, preview results, and save versioned report definitions.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
        {/* Schema Explorer */}
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle>Connection & Schema</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <select
              className="h-9 w-full rounded-md border border-input bg-card px-2.5 text-xs"
              value={connectionId}
              onChange={(e) => setConnectionId(Number(e.target.value))}
            >
              {connections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.db_type})
                </option>
              ))}
            </select>

            <div className="max-h-96 overflow-y-auto space-y-2">
              {schemaTables.map((t) => (
                <div key={`${t.schema_name}.${t.table_name}`} className="border rounded p-2 text-[11px]">
                  <div className="font-mono font-semibold text-primary">
                    {t.schema_name}.{t.table_name}
                  </div>
                  <div className="mt-1 space-y-0.5 text-muted-foreground">
                    {t.columns.map((c) => (
                      <div key={c.name} className="flex justify-between">
                        <span className="font-mono">{c.name}</span>
                        <span>{c.data_type}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        {/* SQL Editor + Preview */}
        <div className="lg:col-span-3 space-y-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>SQL Query Editor (Strict Read-Only)</CardTitle>
              <Button size="sm" onClick={() => previewMutation.mutate()} disabled={!connectionId || previewMutation.isPending}>
                <Play className="h-3.5 w-3.5" />
                <span>{previewMutation.isPending ? "Running..." : "Run Preview"}</span>
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              <textarea
                className="w-full h-44 rounded-md border border-input bg-card p-3 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={sqlQuery}
                onChange={(e) => setSqlQuery(e.target.value)}
              />
              <div>
                <label className="text-xs font-medium block mb-1">Parameters (JSON)</label>
                <Input
                  className="font-mono text-xs"
                  value={paramsJson}
                  onChange={(e) => setParamsJson(e.target.value)}
                  placeholder='{"status": "ACTIVE"}'
                />
              </div>
              {previewError && (
                <div className="rounded border border-red-500/30 bg-red-500/10 p-2.5 text-xs text-red-700 dark:text-red-400">
                  {previewError}
                </div>
              )}
            </CardContent>
          </Card>

          {previewData && (
            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle>
                  Preview Results ({previewData.row_count} rows · {previewData.execution_ms} ms)
                </CardTitle>
                <div className="flex items-center gap-2 text-xs">
                  {previewData.truncated && <Badge variant="warning">Truncated at limit</Badge>}
                  <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                    Prev
                  </Button>
                  <span>
                    Page {page} / {totalPages}
                  </span>
                  <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
                    Next
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-muted/50 border-b text-left">
                    <tr>
                      {previewData.columns.map((col) => (
                        <th key={col.name} className="px-3 py-2 font-medium whitespace-nowrap">
                          {col.name} <span className="text-[10px] text-muted-foreground">({col.type})</span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {pagedRows.map((row, idx) => (
                      <tr key={idx} className="hover:bg-muted/30">
                        {previewData.columns.map((col) => (
                          <td key={col.name} className="px-3 py-1.5 whitespace-nowrap">
                            {row[col.name] === null || row[col.name] === undefined ? "—" : String(row[col.name])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}

          {/* Save Report Definition */}
          <Card>
            <CardHeader>
              <CardTitle>Save as Dynamic Report & Dashboard</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSave} className="grid grid-cols-1 md:grid-cols-4 gap-3 items-center">
                <Input
                  placeholder="Report Name"
                  value={reportName}
                  onChange={(e) => setReportName(e.target.value)}
                  required
                />
                <Input
                  placeholder="Description"
                  value={reportDesc}
                  onChange={(e) => setReportDesc(e.target.value)}
                />
                <select
                  className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                  value={defaultFormat}
                  onChange={(e) => setDefaultFormat(e.target.value as OutputFormat)}
                >
                  <option value="EXCEL">Excel (.xlsx)</option>
                  <option value="PDF">PDF (.pdf)</option>
                  <option value="CSV">CSV (.csv)</option>
                </select>
                <Input
                  placeholder="Currency cols (e.g. current_balance)"
                  value={currencyCols}
                  onChange={(e) => setCurrencyCols(e.target.value)}
                />
                <select
                  className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                  value={chartType}
                  onChange={(e) => setChartType(e.target.value as "bar" | "line" | "area" | "pie")}
                >
                  <option value="bar">Dashboard Chart: Bar</option>
                  <option value="line">Dashboard Chart: Line</option>
                  <option value="area">Dashboard Chart: Area</option>
                  <option value="pie">Dashboard Chart: Pie</option>
                </select>
                <Input
                  placeholder="Chart X-Axis column (optional)"
                  value={chartXKey}
                  onChange={(e) => setChartXKey(e.target.value)}
                />
                <Input
                  placeholder="Chart Y-Axis column (optional)"
                  value={chartYKey}
                  onChange={(e) => setChartYKey(e.target.value)}
                />
                <div className="flex items-center gap-3">
                  <label className="flex items-center gap-1.5 text-xs">
                    <input
                      type="checkbox"
                      checked={requiresApproval}
                      onChange={(e) => setRequiresApproval(e.target.checked)}
                    />
                    <span>Require Approval</span>
                  </label>
                  <Button type="submit" size="sm" disabled={!connectionId || saveMutation.isPending}>
                    <Save className="h-3.5 w-3.5" />
                    <span>Save</span>
                  </Button>
                </div>
                {saveMessage && <div className="md:col-span-4 text-xs text-primary">{saveMessage}</div>}
              </form>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
