import { useAuth } from "@/hooks/useAuth";
import { useEffect, useMemo, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowUpDown,
  BarChart3,
  Check,
  Copy,
  Download,
  Filter,
  Link2,
  Play,
  Search,
  Share2,
  Trash2,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "@/services/api";
import type { OutputFormat, ReportExecution, ReportRunViewResponse, ReportShareItem } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

const CHART_COLORS = ["#1e40af", "#0f766e", "#b45309", "#6d28d9", "#be123c", "#0369a1"];

export function ReportDashboardViewPage() {
  const { user } = useAuth();
  const { id, token } = useParams<{ id?: string; token?: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [paramValues, setParamValues] = useState<Record<string, unknown>>({});
  const [appliedParams, setAppliedParams] = useState<Record<string, unknown>>({});
  const [searchText, setSearchText] = useState("");
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortAsc, setSortAsc] = useState(true);
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [chartType, setChartType] = useState<"bar" | "line" | "area" | "pie">("bar");
  const [xKey, setXKey] = useState<string>("");
  const [yKey, setYKey] = useState<string>("");

  const [showShareModal, setShowShareModal] = useState(false);
  const [shareRole, setShareRole] = useState<string>("REPORT_VIEWER");
  const [sharePerm, setSharePerm] = useState<"VIEW" | "EXECUTE">("VIEW");
  const [copiedToken, setCopiedToken] = useState<string | null>(null);

  const endpoint = token ? `/reports/shared/${token}/run-view` : `/reports/${id}/run-view`;

  const { data, isLoading, isFetching, error } = useQuery({
    queryKey: ["report-view", id || token, appliedParams],
    queryFn: async () => {
      const res = await api.post<ReportRunViewResponse>(endpoint, {
        parameters: appliedParams,
        limit: 500,
      });
      return res.data;
    },
  });

  const { data: shares = [] } = useQuery({
    queryKey: ["report-shares", data?.report.id],
    enabled: Boolean(data?.report.id) && !token && showShareModal,
    queryFn: async () => (await api.get<ReportShareItem[]>(`/reports/${data!.report.id}/shares`)).data,
  });

  useEffect(() => {
    if (!data) return;
    // Initialize parameter defaults once
    const schema = (data.report.parameters_schema || []) as { name: string; default?: unknown }[];
    if (Object.keys(paramValues).length === 0 && schema.length > 0) {
      const init: Record<string, unknown> = {};
      schema.forEach((p) => {
        if (p.name && p.default !== undefined) init[p.name] = p.default;
      });
      setParamValues(init);
    }

    // Initialize chart settings from template_config or infer
    const chartCfg = (data.report.template_config?.chart_config || {}) as {
      type?: "bar" | "line" | "area" | "pie";
      x_key?: string;
      y_key?: string;
    };
    if (chartCfg.type) setChartType(chartCfg.type);
    const colNames = data.columns.map((c) => c.name);
    const numCols = Object.keys(data.numeric_summary);
    if (!xKey) {
      setXKey(chartCfg.x_key && colNames.includes(chartCfg.x_key) ? chartCfg.x_key : colNames[0] || "");
    }
    if (!yKey) {
      setYKey(chartCfg.y_key && numCols.includes(chartCfg.y_key) ? chartCfg.y_key : numCols[0] || "");
    }
  }, [data]);

  const exportMutation = useMutation({
    mutationFn: async (fmt: OutputFormat) => {
      if (!data) return;
      const exec = (
        await api.post<ReportExecution>("/executions", {
          report_id: data.report.id,
          output_format: fmt,
          parameters: appliedParams,
          run_async: false,
        })
      ).data;
      if (exec.status === "COMPLETED") {
        const dl = await api.get(`/executions/${exec.id}/download`, { responseType: "blob" });
        const url = window.URL.createObjectURL(new Blob([dl.data]));
        const a = document.createElement("a");
        a.href = url;
        a.download = exec.file_name || `report_${exec.id}.${fmt.toLowerCase()}`;
        a.click();
        window.URL.revokeObjectURL(url);
      }
    },
  });

  const shareRoleMutation = useMutation({
    mutationFn: async () => {
      if (!data) return;
      await api.post(`/reports/${data.report.id}/shares`, {
        shared_with_role: shareRole,
        permission: sharePerm,
      });
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["report-shares", data?.report.id] }),
  });

  const shareLinkMutation = useMutation({
    mutationFn: async () => {
      if (!data) return;
      await api.post(`/reports/${data.report.id}/shares`, {
        generate_link: true,
        permission: "VIEW",
        expires_hours: 168,
      });
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["report-shares", data?.report.id] }),
  });

  const revokeShareMutation = useMutation({
    mutationFn: async (shareId: number) => {
      if (!data) return;
      await api.delete(`/reports/${data.report.id}/shares/${shareId}`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["report-shares", data?.report.id] }),
  });

  const currencyCols = useMemo(
    () => new Set<string>((data?.report.template_config?.currency_columns as string[]) || []),
    [data]
  );

  const filteredAndSortedRows = useMemo(() => {
    if (!data) return [];
    let rows = data.rows;
    if (searchText.trim()) {
      const q = searchText.toLowerCase();
      rows = rows.filter((r) => Object.values(r).some((v) => String(v ?? "").toLowerCase().includes(q)));
    }
    if (sortCol) {
      rows = [...rows].sort((a, b) => {
        const av = a[sortCol];
        const bv = b[sortCol];
        if (typeof av === "number" && typeof bv === "number") {
          return sortAsc ? av - bv : bv - av;
        }
        return sortAsc
          ? String(av ?? "").localeCompare(String(bv ?? ""))
          : String(bv ?? "").localeCompare(String(av ?? ""));
      });
    }
    return rows;
  }, [data, searchText, sortCol, sortAsc]);

  const totalPages = Math.max(1, Math.ceil(filteredAndSortedRows.length / pageSize));
  const pagedRows = filteredAndSortedRows.slice((page - 1) * pageSize, page * pageSize);

  const formatCell = (col: string, val: unknown) => {
    if (val === null || val === undefined) return "—";
    if (typeof val === "number") {
      if (currencyCols.has(col)) {
        return val.toLocaleString(undefined, { style: "currency", currency: "USD" });
      }
      return val.toLocaleString();
    }
    return String(val);
  };

  if (isLoading) {
    return <div className="text-xs text-muted-foreground">Executing report dashboard...</div>;
  }
  if (error || !data) {
    return <div className="text-xs text-destructive">Failed to load report dashboard view.</div>;
  }

  const paramSchema = (data.report.parameters_schema || []) as {
    name: string;
    label?: string;
    type?: string;
    options?: string[];
  }[];
  const numericEntries = Object.entries(data.numeric_summary);

  return (
    <div className="space-y-4">
      {/* Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {!token && (
            <Button variant="outline" size="sm" onClick={() => navigate("/templates")}>
              <ArrowLeft className="h-3.5 w-3.5" />
            </Button>
          )}
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold tracking-tight">{data.report.name}</h1>
              <Badge variant="default">v{data.report.current_version}</Badge>
            </div>
            <p className="text-xs text-muted-foreground">{data.report.description || "Dynamic Report Dashboard"}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => exportMutation.mutate("EXCEL")} disabled={exportMutation.isPending}>
            <Download className="h-3.5 w-3.5" />
            <span>Excel</span>
          </Button>
          <Button variant="outline" size="sm" onClick={() => exportMutation.mutate("PDF")} disabled={exportMutation.isPending}>
            <Download className="h-3.5 w-3.5" />
            <span>PDF</span>
          </Button>
          <Button variant="outline" size="sm" onClick={() => exportMutation.mutate("CSV")} disabled={exportMutation.isPending}>
            <Download className="h-3.5 w-3.5" />
            <span>CSV</span>
          </Button>
          {!token && (user?.role === "ADMIN" || user?.id === data.report.created_by_id) && (
            <Button size="sm" onClick={() => setShowShareModal((s) => !s)}>
              <Share2 className="h-3.5 w-3.5" />
              <span>Share Report</span>
            </Button>
          )}
        </div>
      </div>

      {/* Share Modal/Panel */}
      {showShareModal && !token && (
        <Card className="border-primary/40">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Share Report & Access Control</CardTitle>
            <Button variant="ghost" size="sm" onClick={() => setShowShareModal(false)}>
              Close
            </Button>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label className="block font-medium mb-1">Share with Role</label>
                <select
                  className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                  value={shareRole}
                  onChange={(e) => setShareRole(e.target.value)}
                >
                  <option value="REPORT_VIEWER">REPORT_VIEWER</option>
                  <option value="REPORT_EXECUTOR">REPORT_EXECUTOR</option>
                  <option value="REPORT_REVIEWER">REPORT_REVIEWER</option>
                  <option value="REPORT_CREATOR">REPORT_CREATOR</option>
                </select>
              </div>
              <div>
                <label className="block font-medium mb-1">Permission</label>
                <select
                  className="h-9 rounded-md border border-input bg-card px-2.5 text-xs"
                  value={sharePerm}
                  onChange={(e) => setSharePerm(e.target.value as "VIEW" | "EXECUTE")}
                >
                  <option value="VIEW">VIEW</option>
                  <option value="EXECUTE">EXECUTE</option>
                </select>
              </div>
              <Button size="sm" onClick={() => shareRoleMutation.mutate()} disabled={shareRoleMutation.isPending}>
                Grant Role Access
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => shareLinkMutation.mutate()}
                disabled={shareLinkMutation.isPending}
              >
                <Link2 className="h-3.5 w-3.5" />
                <span>Generate 7-Day Share Link</span>
              </Button>
            </div>

            {shares.length > 0 && (
              <div className="border rounded divide-y">
                {shares.map((s) => (
                  <div key={s.id} className="px-3 py-2 flex items-center justify-between gap-2">
                    <div>
                      {s.shared_with_role && <Badge variant="default">Role: {s.shared_with_role}</Badge>}
                      {s.share_token && (
                        <span className="font-mono text-[11px] ml-2">
                          {window.location.origin}/shared/{s.share_token}
                        </span>
                      )}
                      <span className="ml-2 text-muted-foreground">({s.permission})</span>
                    </div>
                    <div className="flex items-center gap-1">
                      {s.share_token && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            navigator.clipboard.writeText(`${window.location.origin}/shared/${s.share_token}`);
                            setCopiedToken(s.share_token);
                            setTimeout(() => setCopiedToken(null), 2000);
                          }}
                        >
                          {copiedToken === s.share_token ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                          <span>{copiedToken === s.share_token ? "Copied" : "Copy Link"}</span>
                        </Button>
                      )}
                      <Button size="sm" variant="ghost" onClick={() => revokeShareMutation.mutate(s.id)}>
                        <Trash2 className="h-3.5 w-3.5 text-destructive" />
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Dynamic Parameter Filter Bar */}
      {paramSchema.length > 0 && (
        <Card>
          <CardContent className="p-3 flex flex-wrap items-end gap-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground mr-2 self-center">
              <Filter className="h-3.5 w-3.5" />
              <span>Parameters</span>
            </div>
            {paramSchema.map((p) => (
              <div key={p.name} className="min-w-[160px]">
                <label className="text-[11px] font-medium block mb-1">{p.label || p.name}</label>
                {p.type === "select" && p.options ? (
                  <select
                    className="h-8 w-full rounded-md border border-input bg-card px-2.5 text-xs"
                    value={String(paramValues[p.name] ?? "")}
                    onChange={(e) => setParamValues((prev) => ({ ...prev, [p.name]: e.target.value }))}
                  >
                    {p.options.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                ) : (
                  <Input
                    className="h-8 text-xs"
                    type={p.type === "number" ? "number" : p.type === "date" ? "date" : "text"}
                    value={String(paramValues[p.name] ?? "")}
                    onChange={(e) =>
                      setParamValues((prev) => ({
                        ...prev,
                        [p.name]: p.type === "number" ? Number(e.target.value) : e.target.value,
                      }))
                    }
                  />
                )}
              </div>
            ))}
            <Button
              size="sm"
              onClick={() => {
                setPage(1);
                setAppliedParams({ ...paramValues });
              }}
              disabled={isFetching}
            >
              <Play className="h-3.5 w-3.5" />
              <span>{isFetching ? "Refreshing..." : "Apply & Run"}</span>
            </Button>
          </CardContent>
        </Card>
      )}

      {/* Auto-Computed KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <Card>
          <CardContent className="p-3.5">
            <div className="text-[11px] text-muted-foreground">Total Rows</div>
            <div className="text-xl font-bold tabular-nums mt-1">{data.row_count.toLocaleString()}</div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5">
            <div className="text-[11px] text-muted-foreground">Query Latency</div>
            <div className="text-xl font-bold tabular-nums mt-1">{data.execution_ms} ms</div>
          </CardContent>
        </Card>
        {numericEntries.slice(0, 2).map(([colName, stats]) => (
          <Card key={colName}>
            <CardContent className="p-3.5">
              <div className="text-[11px] text-muted-foreground truncate">Total {colName}</div>
              <div className="text-xl font-bold tabular-nums mt-1">
                {currencyCols.has(colName)
                  ? stats.sum.toLocaleString(undefined, { style: "currency", currency: "USD" })
                  : stats.sum.toLocaleString()}
              </div>
              <div className="text-[10px] text-muted-foreground mt-0.5">
                Avg: {stats.avg.toLocaleString()} · Max: {stats.max.toLocaleString()}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Interactive Chart Panel */}
      {xKey && yKey && data.rows.length > 0 && (
        <Card>
          <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-primary" />
              <CardTitle>
                {(data.report.template_config?.chart_config as { title?: string })?.title || `${yKey} by ${xKey}`}
              </CardTitle>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <select
                className="h-7 rounded border border-input bg-card px-2"
                value={chartType}
                onChange={(e) => setChartType(e.target.value as "bar" | "line" | "area" | "pie")}
              >
                <option value="bar">Bar Chart</option>
                <option value="line">Line Chart</option>
                <option value="area">Area Chart</option>
                <option value="pie">Pie Chart</option>
              </select>
              <select
                className="h-7 rounded border border-input bg-card px-2"
                value={xKey}
                onChange={(e) => setXKey(e.target.value)}
              >
                {data.columns.map((c) => (
                  <option key={c.name} value={c.name}>
                    X: {c.name}
                  </option>
                ))}
              </select>
              <select
                className="h-7 rounded border border-input bg-card px-2"
                value={yKey}
                onChange={(e) => setYKey(e.target.value)}
              >
                {numericEntries.map(([cname]) => (
                  <option key={cname} value={cname}>
                    Y: {cname}
                  </option>
                ))}
              </select>
            </div>
          </CardHeader>
          <CardContent className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              {chartType === "bar" ? (
                <BarChart data={data.rows.slice(0, 25)}>
                  <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                  <XAxis dataKey={xKey} tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey={yKey} fill="#1e40af" radius={[3, 3, 0, 0]} />
                </BarChart>
              ) : chartType === "line" ? (
                <LineChart data={data.rows.slice(0, 25)}>
                  <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                  <XAxis dataKey={xKey} tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line type="monotone" dataKey={yKey} stroke="#1e40af" strokeWidth={2} />
                </LineChart>
              ) : chartType === "area" ? (
                <AreaChart data={data.rows.slice(0, 25)}>
                  <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                  <XAxis dataKey={xKey} tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Area type="monotone" dataKey={yKey} stroke="#1e40af" fill="#1e40af33" />
                </AreaChart>
              ) : (
                <PieChart>
                  <Tooltip />
                  <Pie
                    data={data.rows.slice(0, 10)}
                    dataKey={yKey}
                    nameKey={xKey}
                    cx="50%"
                    cy="50%"
                    outerRadius={95}
                    label
                  >
                    {data.rows.slice(0, 10).map((_, idx) => (
                      <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                    ))}
                  </Pie>
                </PieChart>
              )}
            </ResponsiveContainer>
          </CardContent>
        </Card>
      )}

      {/* Interactive Data Grid */}
      <Card>
        <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-2">
          <CardTitle>Report Dataset ({filteredAndSortedRows.length} rows)</CardTitle>
          <div className="flex items-center gap-2">
            <div className="relative w-56">
              <Search className="h-3.5 w-3.5 absolute left-2.5 top-2.5 text-muted-foreground" />
              <Input
                className="h-8 pl-8 text-xs"
                placeholder="Search rows..."
                value={searchText}
                onChange={(e) => {
                  setSearchText(e.target.value);
                  setPage(1);
                }}
              />
            </div>
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              Prev
            </Button>
            <span className="text-xs">
              {page} / {totalPages}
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
                {data.columns.map((col) => (
                  <th
                    key={col.name}
                    className="px-3 py-2 font-medium whitespace-nowrap cursor-pointer hover:bg-muted"
                    onClick={() => {
                      if (sortCol === col.name) setSortAsc((s) => !s);
                      else {
                        setSortCol(col.name);
                        setSortAsc(true);
                      }
                    }}
                  >
                    <div className="inline-flex items-center gap-1">
                      <span>{col.name}</span>
                      <ArrowUpDown className="h-3 w-3 text-muted-foreground" />
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {pagedRows.map((row, idx) => (
                <tr key={idx} className="hover:bg-muted/30">
                  {data.columns.map((col) => (
                    <td
                      key={col.name}
                      className={`px-3 py-1.5 whitespace-nowrap ${
                        typeof row[col.name] === "number" ? "text-right tabular-nums" : ""
                      }`}
                    >
                      {formatCell(col.name, row[col.name])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
}
