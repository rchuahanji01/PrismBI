import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2, Upload } from "lucide-react";
import { api } from "@/services/api";
import type { ReportDefinition } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { useColumns } from "@/components/bi/WidgetEditor";
import { apiError } from "@/lib/utils";

interface TemplateSource {
  key: string;
  label: string;
  required: string[];
  fields: { key: string; label: string }[];
}
interface Template {
  key: string;
  name: string;
  description: string;
  pages: string[];
  sources: TemplateSource[];
}
interface SourceChoice {
  report_id: number;
  mapping: Record<string, string>;
}
interface MatchResult {
  columns: Record<string, string[]>;
  suggestions: Record<string, SourceChoice>;
}
interface Rule {
  name: string;
  source: string;
  column: string;
  operator: string;
  value: string;
  warn_at: number;
  bad_at: number;
}

const OPERATORS: [string, string][] = [
  ["=", "equals"],
  ["!=", "is not"],
  [">", "greater than"],
  [">=", "at least"],
  ["<", "less than"],
  ["<=", "at most"],
  ["empty", "is empty"],
  ["not_empty", "is filled"],
];
const selectClass = "h-9 w-full rounded-md border border-input bg-card px-2 text-xs";

export function DashboardBuilderPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [datasetName, setDatasetName] = useState("");
  const [reportIds, setReportIds] = useState<number[]>([]);
  const [templateKey, setTemplateKey] = useState("");
  const [match, setMatch] = useState<MatchResult | null>(null);
  const [sources, setSources] = useState<Record<string, SourceChoice>>({});
  const [rules, setRules] = useState<Rule[]>([]);
  const [name, setName] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [error, setError] = useState<string | null>(null);
  const [autoReport, setAutoReport] = useState(0);

  const { data: reports = [] } = useQuery({
    queryKey: ["reports"],
    queryFn: async () => (await api.get<ReportDefinition[]>("/reports")).data,
  });
  const { data: templates = [] } = useQuery({
    queryKey: ["dashboard-templates"],
    queryFn: async () => (await api.get<Template[]>("/dashboards/templates")).data,
  });
  const template = templates.find((t) => t.key === templateKey);

  const { data: fit = [] } = useQuery({
    queryKey: ["dashboard-recommend", reportIds],
    enabled: reportIds.length > 0,
    queryFn: async () =>
      (await api.post<{ key: string; score: number }[]>("/dashboards/recommend", { report_ids: reportIds })).data,
  });
  const scoreOf = (key: string) => fit.find((f) => f.key === key)?.score ?? 0;

  const auto = useMutation({
    mutationFn: async () =>
      (await api.post<{ id: number }>("/dashboards/auto", { report_id: autoReport || reportIds[0], name, currency })).data,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["bi-dashboards"] });
      navigate(`/bi-dashboards/${res.id}`);
    },
    onError: (err) => setError(apiError(err, "Could not design a dashboard from this data")),
  });

  const [join, setJoin] = useState({ name: "", left: 0, right: 0, leftKey: "", rightKey: "" });
  const left = useColumns(join.left || undefined).data?.columns ?? [];
  const right = useColumns(join.right || undefined).data?.columns ?? [];
  const combine = useMutation({
    mutationFn: async () =>
      (
        await api.post<{ report_id: number }>("/dashboards/combine", {
          name: join.name, left_report_id: join.left, right_report_id: join.right,
          left_key: join.leftKey, right_key: join.rightKey,
        })
      ).data,
    onSuccess: (res) => {
      setError(null);
      setReportIds((ids) => [...ids, res.report_id]);
      setJoin({ name: "", left: 0, right: 0, leftKey: "", rightKey: "" });
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    },
    onError: (err) => setError(apiError(err, "Could not join these datasets")),
  });

  const upload = useMutation({
    mutationFn: async () => {
      const form = new FormData();
      form.append("file", file as File);
      form.append("dataset_name", datasetName || (file as File).name.replace(/\.[^.]+$/, ""));
      form.append("import_mode", "ALL_SHEETS");
      form.append("create_report", "true");
      return (
        await api.post<{ report_id: number | null }[]>("/datasets/upload", form, {
          headers: { "Content-Type": "multipart/form-data" },
        })
      ).data;
    },
    onSuccess: (created) => {
      setError(null);
      setFile(null);
      setReportIds(created.flatMap((d) => (d.report_id ? [d.report_id] : [])));
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    },
    onError: (err) => setError(apiError(err, "Upload failed. Files up to 50 MB (.csv, .xlsx) are accepted.")),
  });

  useEffect(() => {
    setMatch(null);
    setSources({});
    setRules([]);
    if (!templateKey || reportIds.length === 0) return;
    let stale = false;
    api
      .post<MatchResult>(`/dashboards/templates/${templateKey}/match`, { report_ids: reportIds })
      .then((res) => {
        if (stale) return;
        setMatch(res.data);
        setSources(res.data.suggestions);
        setError(null);
      })
      .catch((err) => !stale && setError(apiError(err, "Could not read the selected data")));
    return () => {
      stale = true;
    };
  }, [templateKey, reportIds]);

  const create = useMutation({
    mutationFn: async () =>
      (
        await api.post<{ id: number; skipped: string[] }>("/dashboards/from-template", {
          template: templateKey,
          name,
          currency,
          sources,
          rules: rules.map((r) => ({ ...r, value: r.value || null })),
        })
      ).data,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["bi-dashboards"] });
      navigate(`/bi-dashboards/${res.id}`, { state: { skipped: res.skipped } });
    },
    onError: (err) => setError(apiError(err, "Could not create the dashboard")),
  });

  const chooseReport = (sourceKey: string, reportId: number) => {
    setRules((list) => list.filter((r) => r.source !== sourceKey));
    setSources((current) => {
      const next = { ...current };
      if (!reportId) delete next[sourceKey];
      else next[sourceKey] = { report_id: reportId, mapping: {} };
      return next;
    });
  };
  const mapField = (sourceKey: string, fieldKey: string, column: string) =>
    setSources((current) => ({
      ...current,
      [sourceKey]: { ...current[sourceKey], mapping: { ...current[sourceKey].mapping, [fieldKey]: column } },
    }));
  const updateRule = (index: number, patch: Partial<Rule>) =>
    setRules((list) => list.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  const columnsFor = (sourceKey: string) => match?.columns[String(sources[sourceKey]?.report_id)] ?? [];

  const ready =
    template &&
    name.trim().length > 1 &&
    Object.keys(sources).length > 0 &&
    rules.every((r) => r.name.trim().length > 1 && r.column && (r.operator.endsWith("empty") || r.value)) &&
    template.sources.every((s) => !sources[s.key] || s.required.every((f) => sources[s.key].mapping[f]));

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Build a Dashboard from a Template</h1>
        <p className="text-xs text-muted-foreground">Add your data, pick a template, check the columns, and create.</p>
      </div>
      {error && <div role="alert" className="text-xs text-destructive">{error}</div>}

      <Card>
        <CardHeader><CardTitle>1. Data</CardTitle></CardHeader>
        <CardContent className="space-y-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <input type="file" accept=".csv,.xlsx,.xlsm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <Input className="w-64" placeholder="Dataset name (optional)" value={datasetName} onChange={(e) => setDatasetName(e.target.value)} />
            <Button size="sm" onClick={() => upload.mutate()} disabled={!file || upload.isPending}>
              <Upload className="h-3.5 w-3.5" />
              <span>{upload.isPending ? "Loading rows..." : "Upload all sheets"}</span>
            </Button>
          </div>
          <p className="text-muted-foreground">Or tick data that is already in PrismBI:</p>
          <div className="max-h-40 overflow-auto rounded border p-2 grid grid-cols-1 md:grid-cols-2 gap-1">
            {reports.map((r) => (
              <label key={r.id} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={reportIds.includes(r.id)}
                  onChange={(e) => setReportIds((ids) => (e.target.checked ? [...ids, r.id] : ids.filter((i) => i !== r.id)))}
                />
                <span className="truncate">{r.name}</span>
              </label>
            ))}
          </div>
          <details>
            <summary className="cursor-pointer font-medium">Join two datasets (for example loans with a branch master)</summary>
            <div className="mt-2 grid grid-cols-2 md:grid-cols-6 gap-2 items-end">
              <select aria-label="Main dataset" className={selectClass} value={join.left} onChange={(e) => setJoin({ ...join, left: Number(e.target.value), leftKey: "" })}>
                <option value={0}>Main dataset</option>
                {reports.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </select>
              <select aria-label="Key in main dataset" className={selectClass} value={join.leftKey} onChange={(e) => setJoin({ ...join, leftKey: e.target.value })}>
                <option value="">Its key column</option>
                {left.map((c) => <option key={c.name}>{c.name}</option>)}
              </select>
              <select aria-label="Lookup dataset" className={selectClass} value={join.right} onChange={(e) => setJoin({ ...join, right: Number(e.target.value), rightKey: "" })}>
                <option value={0}>Lookup dataset</option>
                {reports.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </select>
              <select aria-label="Key in lookup dataset" className={selectClass} value={join.rightKey} onChange={(e) => setJoin({ ...join, rightKey: e.target.value })}>
                <option value="">Its key column</option>
                {right.map((c) => <option key={c.name}>{c.name}</option>)}
              </select>
              <Input placeholder="Name of joined data" value={join.name} onChange={(e) => setJoin({ ...join, name: e.target.value })} />
              <Button size="sm" variant="outline" disabled={!join.leftKey || !join.rightKey || join.name.trim().length < 2 || combine.isPending} onClick={() => combine.mutate()}>Join</Button>
            </div>
          </details>
        </CardContent>
      </Card>

      {reportIds.length > 0 && (
        <Card className="border-primary/50">
          <CardHeader><CardTitle>Quickest: design it from my data</CardTitle></CardHeader>
          <CardContent className="flex flex-wrap items-center gap-2 text-xs">
            <span className="w-full text-muted-foreground">Reads the columns and lays out KPIs, trends, breakdowns, a pivot and a detail table. You can change anything afterwards.</span>
            <select aria-label="Data to design from" className={`${selectClass} max-w-xs`} value={autoReport || reportIds[0]} onChange={(e) => setAutoReport(Number(e.target.value))}>
              {reports.filter((r) => reportIds.includes(r.id)).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
            <Input className="w-72" placeholder="Dashboard name" value={name} onChange={(e) => setName(e.target.value)} />
            <Button size="sm" disabled={name.trim().length < 2 || auto.isPending} onClick={() => auto.mutate()}>
              {auto.isPending ? "Designing..." : "Design dashboard"}
            </Button>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader><CardTitle>Or pick a template</CardTitle></CardHeader>
        <CardContent className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {templates.map((t) => (
            <button
              key={t.key}
              type="button"
              aria-pressed={t.key === templateKey}
              onClick={() => setTemplateKey(t.key)}
              className={`text-left rounded-md border p-3 text-xs space-y-2 hover:bg-muted/40 ${t.key === templateKey ? "border-primary ring-1 ring-primary" : ""}`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-sm">{t.name}</span>
                {scoreOf(t.key) > 0 && <Badge variant={scoreOf(t.key) === fit[0]?.score ? "success" : "neutral"}>{scoreOf(t.key)}% fit</Badge>}
              </div>
              <div className="text-muted-foreground">{t.description}</div>
              <div className="flex flex-wrap gap-1">{t.pages.map((p) => <Badge key={p} variant="neutral">{p}</Badge>)}</div>
            </button>
          ))}
        </CardContent>
      </Card>

      {template && match && (
        <>
          <Card>
            <CardHeader><CardTitle>3. Match your columns</CardTitle></CardHeader>
            <CardContent className="space-y-4 text-xs">
              {template.sources.map((s) => (
                <div key={s.key} className="space-y-2">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold w-40">{s.label}</span>
                    <select className={`${selectClass} max-w-md`} value={sources[s.key]?.report_id ?? ""} onChange={(e) => chooseReport(s.key, Number(e.target.value))}>
                      <option value="">Not used</option>
                      {reports.filter((r) => reportIds.includes(r.id)).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                    </select>
                  </div>
                  {sources[s.key] && (
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                      {s.fields.map((f) => (
                        <label key={f.key} className="space-y-1">
                          <span className="block text-[11px]">{f.label}{s.required.includes(f.key) && " *"}</span>
                          <select className={selectClass} value={sources[s.key].mapping[f.key] ?? ""} onChange={(e) => mapField(s.key, f.key, e.target.value)}>
                            <option value="">— none —</option>
                            {columnsFor(s.key).map((c) => <option key={c} value={c}>{c}</option>)}
                          </select>
                        </label>
                      ))}
                    </div>
                  )}
                </div>
              ))}
              <p className="text-muted-foreground">Visuals whose columns are not matched are left out.</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>4. Your rules (optional)</CardTitle></CardHeader>
            <CardContent className="space-y-2 text-xs">
              <p className="text-muted-foreground">
                Each rule counts the rows that meet a condition, turns amber or red at your limits, and lists those rows.
              </p>
              {rules.map((rule, i) => (
                <div key={i} className="grid grid-cols-2 md:grid-cols-8 gap-2 items-end">
                  <Input className="md:col-span-2" placeholder="Rule name" value={rule.name} onChange={(e) => updateRule(i, { name: e.target.value })} />
                  <select className={selectClass} value={rule.source} onChange={(e) => updateRule(i, { source: e.target.value, column: "" })}>
                    {template.sources.filter((s) => sources[s.key]).map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
                  </select>
                  <select className={selectClass} value={rule.column} onChange={(e) => updateRule(i, { column: e.target.value })}>
                    <option value="">Choose column</option>
                    {columnsFor(rule.source).map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                  <select className={selectClass} value={rule.operator} onChange={(e) => updateRule(i, { operator: e.target.value })}>
                    {OPERATORS.map(([op, label]) => <option key={op} value={op}>{label}</option>)}
                  </select>
                  <Input placeholder="Value" value={rule.value} disabled={rule.operator.endsWith("empty")} onChange={(e) => updateRule(i, { value: e.target.value })} />
                  <div className="flex gap-1">
                    <Input type="number" title="Amber at this many rows" value={rule.warn_at} onChange={(e) => updateRule(i, { warn_at: Number(e.target.value) })} />
                    <Input type="number" title="Red at this many rows" value={rule.bad_at} onChange={(e) => updateRule(i, { bad_at: Number(e.target.value) })} />
                  </div>
                  <Button variant="ghost" size="sm" aria-label="Remove rule" onClick={() => setRules((l) => l.filter((_, n) => n !== i))}>
                    <Trash2 className="h-3.5 w-3.5 text-destructive" />
                  </Button>
                </div>
              ))}
              <Button
                variant="outline"
                size="sm"
                disabled={Object.keys(sources).length === 0}
                onClick={() => {
                  const first = Object.keys(sources)[0];
                  setRules((l) => [...l, { name: "", source: first, column: "", operator: "=", value: "", warn_at: 1, bad_at: 10 }]);
                }}
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Add rule</span>
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>5. Create</CardTitle></CardHeader>
            <CardContent className="flex flex-wrap items-center gap-2">
              <Input className="w-72" placeholder="Dashboard name" value={name} onChange={(e) => setName(e.target.value)} />
              <div className="w-24">
                <select aria-label="Currency" className={selectClass} value={currency} onChange={(e) => setCurrency(e.target.value)}>
                  {["INR", "USD", "EUR", "GBP"].map((c) => <option key={c}>{c}</option>)}
                </select>
              </div>
              <Button onClick={() => create.mutate()} disabled={!ready || create.isPending}>Create dashboard</Button>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
