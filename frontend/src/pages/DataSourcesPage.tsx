import { useState, type ChangeEvent, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Database, FileSpreadsheet, LayoutDashboard, Plus, RefreshCw, Table as TableIcon, Trash2, Upload } from "lucide-react";
import { api } from "@/services/api";
import type {
  DatabaseConnection,
  DatabaseType,
  InspectFileResponse,
  SchemaTable,
  UploadedDatasetItem,
} from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { StatusBadge } from "@/components/ui/status-badge";
import { formatDateTime } from "@/lib/utils";

const DEFAULT_PORTS: Record<DatabaseType, number> = {
  POSTGRESQL: 5432,
  MYSQL: 3306,
  MSSQL: 1433,
  ORACLE: 1521,
};

export function DataSourcesPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<"SQL" | "FILES">("SQL");

  // SQL Connections state
  const [showForm, setShowForm] = useState(false);
  const [selectedSchemaConnId, setSelectedSchemaConnId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [dbType, setDbType] = useState<DatabaseType>("POSTGRESQL");
  const [host, setHost] = useState("postgres");
  const [port, setPort] = useState(5432);
  const [databaseName, setDatabaseName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Excel / CSV Upload state
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [inspectData, setInspectData] = useState<InspectFileResponse | null>(null);
  const [datasetName, setDatasetName] = useState("");
  const [importMode, setImportMode] = useState<"SINGLE" | "ALL_SHEETS">("SINGLE");
  const [selectedSheet, setSelectedSheet] = useState<string>("");
  const [uploadMsg, setUploadMsg] = useState<string | null>(null);

  const { data: connections = [], isLoading } = useQuery({
    queryKey: ["connections"],
    queryFn: async () => (await api.get<DatabaseConnection[]>("/connections")).data,
  });

  const { data: datasets = [], isLoading: datasetsLoading } = useQuery({
    queryKey: ["datasets"],
    queryFn: async () => (await api.get<UploadedDatasetItem[]>("/datasets")).data,
  });

  const { data: schemaTables = [], isFetching: schemaLoading } = useQuery({
    queryKey: ["connection-schema", selectedSchemaConnId],
    enabled: selectedSchemaConnId !== null,
    queryFn: async () => (await api.get<SchemaTable[]>(`/connections/${selectedSchemaConnId}/schema`)).data,
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      await api.post("/connections", {
        name,
        description: description || null,
        db_type: dbType,
        host,
        port: Number(port),
        database_name: databaseName,
        username,
        password,
        is_read_only: true,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["connections"] });
      setShowForm(false);
      setName("");
      setDescription("");
      setDatabaseName("");
      setUsername("");
      setPassword("");
      setError(null);
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(detail || "Failed to save connection");
    },
  });

  const testMutation = useMutation({
    mutationFn: async (id: number) => (await api.post(`/connections/${id}/test`)).data,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["connections"] }),
  });

  const deleteMutation = useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/connections/${id}`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["connections"] }),
  });

  const inspectMutation = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      const res = await api.post<InspectFileResponse>("/datasets/inspect", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      return res.data;
    },
    onSuccess: (res) => {
      setInspectData(res);
      if (res.sheets.length > 0) setSelectedSheet(res.sheets[0].sheet_name);
    },
  });

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!selectedFile) return;
      const form = new FormData();
      form.append("file", selectedFile);
      form.append("dataset_name", datasetName || selectedFile.name.replace(/\.[^.]+$/, ""));
      form.append("import_mode", importMode);
      if (importMode === "SINGLE" && selectedSheet) {
        form.append("sheet_name", selectedSheet);
      }
      form.append("create_report", "true");
      const res = await api.post<UploadedDatasetItem[]>("/datasets/upload", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      return res.data;
    },
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["datasets"] });
      queryClient.invalidateQueries({ queryKey: ["reports"] });
      setUploadMsg(`Imported ${created?.length || 1} dataset table(s) and created dynamic report(s).`);
      setSelectedFile(null);
      setInspectData(null);
      setDatasetName("");
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setUploadMsg(detail || "Failed to import file");
    },
  });

  const deleteDatasetMutation = useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/datasets/${id}`);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["datasets"] }),
  });

  const handleFileSelect = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setSelectedFile(file);
    setDatasetName(file.name.replace(/\.[^.]+$/, ""));
    setUploadMsg(null);
    inspectMutation.mutate(file);
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  const activePreviewSheet = inspectData?.sheets.find((s) => s.sheet_name === selectedSheet) || inspectData?.sheets[0];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Data Sources</h1>
          <p className="text-xs text-muted-foreground">
            Connect to SQL databases or import Excel workbooks (single sheet or whole workbook) and CSV files.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant={activeTab === "SQL" ? "default" : "outline"} size="sm" onClick={() => setActiveTab("SQL")}>
            <Database className="h-3.5 w-3.5" />
            <span>SQL Databases</span>
          </Button>
          <Button variant={activeTab === "FILES" ? "default" : "outline"} size="sm" onClick={() => setActiveTab("FILES")}>
            <FileSpreadsheet className="h-3.5 w-3.5" />
            <span>Excel & CSV Datasets</span>
          </Button>
          {activeTab === "SQL" && (
            <Button size="sm" onClick={() => setShowForm((s) => !s)}>
              <Plus className="h-4 w-4" />
              <span>{showForm ? "Cancel" : "Add Connection"}</span>
            </Button>
          )}
        </div>
      </div>

      {activeTab === "FILES" ? (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Upload Excel Workbook (.xlsx) or CSV</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-xs">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
                <div>
                  <label className="block font-medium mb-1">Choose File (.xlsx, .xlsm, .csv)</label>
                  <Input type="file" accept=".xlsx,.xlsm,.xls,.csv" onChange={handleFileSelect} />
                </div>
                <div>
                  <label className="block font-medium mb-1">Dataset Name</label>
                  <Input
                    placeholder="e.g. Monthly GL Trial Balance"
                    value={datasetName}
                    onChange={(e) => setDatasetName(e.target.value)}
                  />
                </div>
                {inspectData && inspectData.file_type === "EXCEL" && (
                  <div>
                    <label className="block font-medium mb-1">Import Mode</label>
                    <select
                      className="h-9 w-full rounded-md border border-input bg-card px-3 text-xs"
                      value={importMode}
                      onChange={(e) => setImportMode(e.target.value as "SINGLE" | "ALL_SHEETS")}
                    >
                      <option value="SINGLE">Single Sheet Only</option>
                      <option value="ALL_SHEETS">Whole Workbook (All {inspectData.sheets.length} Sheets)</option>
                    </select>
                  </div>
                )}
              </div>

              {inspectData && (
                <div className="border rounded-md p-3 space-y-3 bg-muted/20">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant="default">{inspectData.file_type}</Badge>
                      <span className="font-semibold">{inspectData.filename}</span>
                      <span className="text-muted-foreground">({inspectData.sheets.length} sheet(s) detected)</span>
                    </div>
                    {inspectData.file_type === "EXCEL" && importMode === "SINGLE" && (
                      <div className="flex items-center gap-2">
                        <span>Select Sheet:</span>
                        <select
                          className="h-8 rounded border border-input bg-card px-2 text-xs"
                          value={selectedSheet}
                          onChange={(e) => setSelectedSheet(e.target.value)}
                        >
                          {inspectData.sheets.map((s) => (
                            <option key={s.sheet_name} value={s.sheet_name}>
                              {s.sheet_name} ({s.row_count} rows)
                            </option>
                          ))}
                        </select>
                      </div>
                    )}
                  </div>

                  {activePreviewSheet && (
                    <div className="overflow-x-auto border rounded bg-card">
                      <table className="w-full text-[11px]">
                        <thead className="bg-muted/50 border-b text-left">
                          <tr>
                            {activePreviewSheet.columns.map((c) => (
                              <th key={c} className="px-2.5 py-1.5 font-medium whitespace-nowrap">
                                {c}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y">
                          {activePreviewSheet.sample_rows.map((r, i) => (
                            <tr key={i}>
                              {activePreviewSheet.columns.map((c) => (
                                <td key={c} className="px-2.5 py-1 whitespace-nowrap">
                                  {String(r[c] ?? "")}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  <Button onClick={() => uploadMutation.mutate()} disabled={uploadMutation.isPending}>
                    <Upload className="h-3.5 w-3.5" />
                    <span>
                      {uploadMutation.isPending
                        ? "Importing..."
                        : importMode === "ALL_SHEETS"
                        ? `Import All ${inspectData.sheets.length} Sheets & Create Reports`
                        : "Import Sheet & Create Report"}
                    </span>
                  </Button>
                </div>
              )}

              {uploadMsg && <div className="text-xs text-primary font-medium">{uploadMsg}</div>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Imported Excel & CSV Datasets</CardTitle>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-muted/50 border-b text-left">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Dataset Name</th>
                    <th className="px-4 py-2.5 font-medium">Source File</th>
                    <th className="px-4 py-2.5 font-medium">Sheet</th>
                    <th className="px-4 py-2.5 font-medium">SQL Table</th>
                    <th className="px-4 py-2.5 font-medium">Rows</th>
                    <th className="px-4 py-2.5 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {datasetsLoading ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                        Loading datasets...
                      </td>
                    </tr>
                  ) : datasets.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                        No Excel or CSV datasets imported yet.
                      </td>
                    </tr>
                  ) : (
                    datasets.map((ds) => (
                      <tr key={ds.id} className="hover:bg-muted/30">
                        <td className="px-4 py-2 font-medium">{ds.name}</td>
                        <td className="px-4 py-2 text-muted-foreground">{ds.source_filename}</td>
                        <td className="px-4 py-2">{ds.sheet_name || "CSV"}</td>
                        <td className="px-4 py-2 font-mono text-[11px]">{ds.table_name}</td>
                        <td className="px-4 py-2 tabular-nums">{ds.row_count.toLocaleString()}</td>
                        <td className="px-4 py-2 text-right space-x-1 whitespace-nowrap">
                          {ds.report_id && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => navigate(`/reports/${ds.report_id}/view`)}
                            >
                              <LayoutDashboard className="h-3 w-3" />
                              <span>Open Dashboard</span>
                            </Button>
                          )}
                          <Button variant="ghost" size="sm" onClick={() => deleteDatasetMutation.mutate(ds.id)}>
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
      ) : (
        <>
          {showForm && (
            <Card>
              <CardHeader>
                <CardTitle>New Read-Only Database Connection</CardTitle>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  {error && <div className="md:col-span-3 text-xs text-destructive">{error}</div>}
                  <Input placeholder="Connection Name" value={name} onChange={(e) => setName(e.target.value)} required />
                  <select
                    className="h-9 rounded-md border border-input bg-card px-3 text-sm"
                    value={dbType}
                    onChange={(e) => {
                      const next = e.target.value as DatabaseType;
                      setDbType(next);
                      setPort(DEFAULT_PORTS[next]);
                    }}
                  >
                    <option value="POSTGRESQL">PostgreSQL</option>
                    <option value="MYSQL">MySQL</option>
                    <option value="MSSQL">MSSQL (SQL Server)</option>
                    <option value="ORACLE">Oracle</option>
                  </select>
                  <Input placeholder="Host" value={host} onChange={(e) => setHost(e.target.value)} required />
                  <Input
                    type="number"
                    placeholder="Port"
                    value={port}
                    onChange={(e) => setPort(Number(e.target.value))}
                    required
                  />
                  <Input
                    placeholder="Database / Service Name"
                    value={databaseName}
                    onChange={(e) => setDatabaseName(e.target.value)}
                    required
                  />
                  <Input
                    placeholder="Read-Only Username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    required
                  />
                  <Input
                    type="password"
                    placeholder="Password (encrypted at rest)"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                  <Input
                    placeholder="Description (optional)"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                  />
                  <Button type="submit" disabled={createMutation.isPending}>
                    Save Connection
                  </Button>
                </form>
              </CardContent>
            </Card>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle>Configured Connections</CardTitle>
              </CardHeader>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-muted/50 border-b text-left">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Name</th>
                      <th className="px-4 py-2.5 font-medium">Engine</th>
                      <th className="px-4 py-2.5 font-medium">Endpoint</th>
                      <th className="px-4 py-2.5 font-medium">Status</th>
                      <th className="px-4 py-2.5 font-medium">Last Tested</th>
                      <th className="px-4 py-2.5 font-medium text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {isLoading ? (
                      <tr>
                        <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                          Loading connections...
                        </td>
                      </tr>
                    ) : connections.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">
                          No database connections configured.
                        </td>
                      </tr>
                    ) : (
                      connections.map((c) => (
                        <tr key={c.id} className="hover:bg-muted/30">
                          <td className="px-4 py-2 font-medium">
                            <div className="flex items-center gap-1.5">
                              <Database className="h-3.5 w-3.5 text-primary" />
                              <span>{c.name}</span>
                            </div>
                          </td>
                          <td className="px-4 py-2">{c.db_type}</td>
                          <td className="px-4 py-2 font-mono text-[11px]">
                            {c.host}:{c.port}/{c.database_name}
                          </td>
                          <td className="px-4 py-2">
                            <StatusBadge status={c.status} />
                          </td>
                          <td className="px-4 py-2 text-muted-foreground">{formatDateTime(c.last_tested_at)}</td>
                          <td className="px-4 py-2 text-right space-x-1 whitespace-nowrap">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => testMutation.mutate(c.id)}
                              disabled={testMutation.isPending}
                            >
                              <RefreshCw className="h-3 w-3" />
                              <span>Test</span>
                            </Button>
                            <Button variant="outline" size="sm" onClick={() => setSelectedSchemaConnId(c.id)}>
                              <TableIcon className="h-3 w-3" />
                              <span>Schema</span>
                            </Button>
                            <Button variant="ghost" size="sm" onClick={() => deleteMutation.mutate(c.id)}>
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

            <Card>
              <CardHeader>
                <CardTitle>Schema Browser</CardTitle>
              </CardHeader>
              <CardContent className="max-h-[480px] overflow-y-auto space-y-3">
                {selectedSchemaConnId === null ? (
                  <div className="text-xs text-muted-foreground">
                    Select "Schema" on a connection to browse tables and columns.
                  </div>
                ) : schemaLoading ? (
                  <div className="text-xs text-muted-foreground">Inspecting database schema...</div>
                ) : schemaTables.length === 0 ? (
                  <div className="text-xs text-muted-foreground">No user tables discovered.</div>
                ) : (
                  schemaTables.map((t) => (
                    <div key={`${t.schema_name}.${t.table_name}`} className="border rounded p-2.5 space-y-1.5">
                      <div className="font-mono text-xs font-semibold text-primary">
                        {t.schema_name}.{t.table_name}
                      </div>
                      <div className="space-y-0.5">
                        {t.columns.map((col) => (
                          <div key={col.name} className="flex justify-between text-[11px] text-muted-foreground">
                            <span className="font-mono text-foreground">{col.name}</span>
                            <span>{col.data_type}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
