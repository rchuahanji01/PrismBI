import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Edit3, Eye, FilterX, GripVertical, Maximize2, Pencil, Plus, Printer, RefreshCw, Trash2, Undo2 } from "lucide-react";
import { api } from "@/services/api";
import type { BIDashboardItem, DashboardWidgetConfig, ReportDefinition } from "@/types";
import { Visual, type Payload } from "@/components/bi/Visual";
import { useColumns, WidgetEditor } from "@/components/bi/WidgetEditor";
import { inputStyle, THEMES, type ThemeName } from "@/components/bi/theme";
import { apiError } from "@/lib/utils";

type Slicer = { name: string; label?: string; type?: string };
type Snapshot = { widgets: DashboardWidgetConfig[]; slicers: Slicer[] };
type CrossFilter = { field: string; value: unknown; bucket?: string | null };

export function BIDashboardStudioPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const canvas = useRef<HTMLDivElement>(null);
  const skipped = (useLocation().state as { skipped?: string[] } | null)?.skipped ?? [];

  const [themeName, setThemeName] = useState<ThemeName>(() => (localStorage.getItem("bankflow_bi_theme") as ThemeName) || "light");
  const [editMode, setEditMode] = useState(false);
  const [page, setPage] = useState<string | null>(null);
  const [filters, setFilters] = useState<Record<string, unknown>>({});
  const [crossFilter, setCrossFilter] = useState<CrossFilter | null>(null);
  const [editing, setEditing] = useState<DashboardWidgetConfig | "new" | null>(null);
  const [dragged, setDragged] = useState<string | null>(null);
  const [history, setHistory] = useState<Snapshot[]>([]);
  const theme = THEMES[themeName] ?? THEMES.light;

  useEffect(() => localStorage.setItem("bankflow_bi_theme", themeName), [themeName]);

  const { data: dash, isLoading } = useQuery({
    queryKey: ["bi-dashboard", id],
    queryFn: async () => (await api.get<BIDashboardItem>(`/dashboards/${id}`)).data,
  });
  const { data: reports = [] } = useQuery({
    queryKey: ["reports"],
    queryFn: async () => (await api.get<ReportDefinition[]>("/reports")).data,
  });

  const widgets = dash?.widgets ?? [];
  const slicers = (dash?.global_filters ?? []) as Slicer[];
  const pages = [...new Set(widgets.map((w) => w.page || ""))];
  const activePage = page !== null && pages.includes(page) ? page : pages[0] ?? "";
  const visible = widgets.filter((w) => (w.page || "") === activePage);
  const { data: slicerColumns } = useColumns(editMode ? visible[0]?.report_id : undefined);

  const execution = useQuery({
    queryKey: ["bi-dashboard-exec", id, filters, crossFilter, activePage, dash?.updated_at],
    enabled: Boolean(dash),
    placeholderData: keepPreviousData, // keep the old figures on screen while new ones load
    staleTime: 60 * 1000,
    queryFn: async () =>
      (
        await api.post<{ widget_data: Record<string, Payload>; available_fields: Record<string, unknown[]> }>(
          `/dashboards/${id}/execute`,
          { filters, cross_filter: crossFilter, page: activePage }
        )
      ).data,
  });
  const choices = execution.data?.available_fields ?? {};

  const save = useMutation({
    mutationFn: async (next: Snapshot) =>
      api.patch(`/dashboards/${id}`, { widgets: next.widgets, global_filters: next.slicers }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["bi-dashboard", id] }),
  });
  const change = (next: Partial<Snapshot>) => {
    setHistory((h) => [...h.slice(-19), { widgets, slicers }]);
    save.mutate({ widgets, slicers, ...next });
  };
  const undo = () => {
    const previous = history[history.length - 1];
    if (!previous) return;
    setHistory((h) => h.slice(0, -1));
    save.mutate(previous);
  };
  const drop = (targetId: string) => {
    if (!dragged || dragged === targetId) return;
    const next = [...widgets];
    const from = next.findIndex((w) => w.id === dragged);
    const to = next.findIndex((w) => w.id === targetId);
    next.splice(to, 0, ...next.splice(from, 1));
    setDragged(null);
    change({ widgets: next });
  };

  const colorOf = (field: string | undefined, value: string, index: number) => {
    const known = field ? (choices[field] ?? []).map(String) : [];
    const position = known.length && known.length <= theme.series.length ? known.indexOf(value) : -1;
    return value === "Other" ? theme.muted : theme.series[(position >= 0 ? position : index) % theme.series.length];
  };
  const pick = (field: string, value: unknown, bucket?: string | null) =>
    setCrossFilter((current) => (current?.field === field && current.value === value ? null : { field, value, bucket }));

  if (isLoading || !dash) return <div className="text-xs text-muted-foreground">Loading dashboard...</div>;

  const button = "inline-flex items-center gap-1.5 h-8 rounded px-2.5 text-xs font-medium hover:opacity-80 disabled:opacity-40";
  const filtered = crossFilter || Object.values(filters).some((v) => Array.isArray(v) && v.length);

  return (
    <div ref={canvas} className="bi-canvas -m-4 p-4 min-h-full overflow-y-auto space-y-3" style={{ background: theme.plane, color: theme.ink }}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <button type="button" aria-label="Back to dashboards" className={`${button} print:hidden`} style={inputStyle(theme)} onClick={() => navigate("/")}>
            <ArrowLeft className="h-3.5 w-3.5" />
          </button>
          <h1 className="text-lg font-bold tracking-tight">{dash.name}</h1>
          {execution.isFetching && <RefreshCw aria-label="Updating" className="h-3.5 w-3.5 animate-spin" style={{ color: theme.muted }} />}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 print:hidden">
          <select aria-label="Theme" className={button} style={inputStyle(theme)} value={themeName} onChange={(e) => setThemeName(e.target.value as ThemeName)}>
            {Object.entries(THEMES).map(([key, t]) => <option key={key} value={key}>{t.label}</option>)}
          </select>
          <button type="button" className={button} style={inputStyle(theme)} onClick={() => queryClient.invalidateQueries({ queryKey: ["bi-dashboard-exec", id] })}>
            <RefreshCw className="h-3.5 w-3.5" />Refresh
          </button>
          <button type="button" className={button} style={inputStyle(theme)} onClick={() => window.print()}>
            <Printer className="h-3.5 w-3.5" />Print / PDF
          </button>
          <button type="button" className={button} style={inputStyle(theme)} onClick={() => (document.fullscreenElement ? document.exitFullscreen() : canvas.current?.requestFullscreen())}>
            <Maximize2 className="h-3.5 w-3.5" />Present
          </button>
          <button type="button" className={button} style={inputStyle(theme)} onClick={() => { setEditMode((m) => !m); setEditing(null); }}>
            {editMode ? <Eye className="h-3.5 w-3.5" /> : <Edit3 className="h-3.5 w-3.5" />}
            {editMode ? "Done" : "Customise"}
          </button>
          {editMode && (
            <>
              <button type="button" className={button} style={inputStyle(theme)} onClick={() => setEditing("new")}><Plus className="h-3.5 w-3.5" />Add visual</button>
              <button type="button" className={button} style={inputStyle(theme)} disabled={!history.length || save.isPending} onClick={undo}><Undo2 className="h-3.5 w-3.5" />Undo</button>
            </>
          )}
        </div>
      </header>

      {save.isError && <div role="alert" className="text-xs" style={{ color: "#dc3c3d" }}>{apiError(save.error, "Could not save. Only the owner or an admin can change this dashboard.")}</div>}
      {execution.isError && <div role="alert" className="text-xs" style={{ color: "#dc3c3d" }}>{apiError(execution.error, "Could not load the figures")}</div>}
      {skipped.length > 0 && <div className="text-xs print:hidden" style={{ color: theme.muted }}>Left out because their columns were not matched: {skipped.join("; ")}</div>}

      {pages.length > 1 && (
        <div role="tablist" className="flex flex-wrap gap-1">
          {pages.map((p) => (
            <button
              key={p}
              type="button"
              role="tab"
              aria-selected={p === activePage}
              onClick={() => setPage(p)}
              className="px-3 py-1.5 rounded-full text-xs font-semibold"
              style={p === activePage ? { background: theme.series[0], color: "#fff" } : inputStyle(theme)}
            >
              {p || "Main"}
            </button>
          ))}
        </div>
      )}

      {(slicers.length > 0 || crossFilter || editMode) && (
        <div className="flex flex-wrap items-end gap-2 rounded-lg p-2" style={{ background: theme.surface, border: `1px solid ${theme.border}` }}>
          {slicers.map((s) => (
            <div key={s.name} className="min-w-[140px]">
              <div className="flex items-center justify-between text-[10px] mb-0.5" style={{ color: theme.muted }}>
                <span>{s.label || s.name}</span>
                {editMode && (
                  <button type="button" aria-label={`Remove ${s.label || s.name} filter`} onClick={() => { setFilters((f) => ({ ...f, [s.name]: [] })); change({ slicers: slicers.filter((x) => x.name !== s.name) }); }}>✕</button>
                )}
              </div>
              <select
                aria-label={s.label || s.name}
                className="h-7 w-full rounded px-1.5 text-xs"
                style={inputStyle(theme)}
                value={String((filters[s.name] as unknown[] | undefined)?.[0] ?? "")}
                onChange={(e) => setFilters((f) => ({ ...f, [s.name]: e.target.value ? [e.target.value] : [] }))}
              >
                <option value="">All</option>
                {(choices[s.name] ?? []).map((o) => <option key={String(o)} value={String(o)}>{String(o)}</option>)}
              </select>
            </div>
          ))}
          {editMode && (
            <select
              aria-label="Add a filter"
              className="h-7 rounded px-1.5 text-xs print:hidden"
              style={inputStyle(theme)}
              value=""
              onChange={(e) => e.target.value && change({ slicers: [...slicers, { name: e.target.value, label: e.target.value.replace(/_/g, " "), type: "multi_select" }] })}
            >
              <option value="">+ Add filter</option>
              {(slicerColumns?.columns ?? []).filter((c) => c.kind === "dimension" && !slicers.some((s) => s.name === c.name)).map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
            </select>
          )}
          {filtered && (
            <button type="button" className={`${button} ml-auto`} style={{ background: theme.series[0], color: "#fff" }} onClick={() => { setFilters({}); setCrossFilter(null); }}>
              <FilterX className="h-3.5 w-3.5" />
              Clear{crossFilter ? `: ${crossFilter.field.replace(/_/g, " ")} = ${String(crossFilter.value)}` : " filters"}
            </button>
          )}
        </div>
      )}

      {widgets.length === 0 ? (
        <div className="rounded-lg p-8 text-center text-xs" style={{ background: theme.surface, color: theme.muted }}>
          This dashboard is empty. Choose Customise, then Add visual.
        </div>
      ) : (
        <div className="bi-grid">
          {visible.map((w) => {
            const payload = execution.data?.widget_data?.[w.id];
            return (
              <section
                key={w.id}
                aria-label={w.title}
                className={`bi-cell ${w.widget_type === "KPI_CARD" ? "bi-kpi" : ""} rounded-lg p-3 flex flex-col min-w-0`}
                style={{ ["--span" as string]: w.col_span, background: theme.surface, border: `1px ${editMode ? "dashed" : "solid"} ${editMode ? theme.series[0] : theme.border}` }}
                draggable={editMode}
                onDragStart={() => setDragged(w.id)}
                onDragOver={(e) => editMode && e.preventDefault()}
                onDrop={() => drop(w.id)}
              >
                <div className="flex items-center justify-between gap-2 mb-1.5">
                  <h2 className="text-xs font-semibold truncate" style={{ color: theme.muted }} title={w.title}>{w.title}</h2>
                  {editMode && (
                    <span className="flex items-center gap-1.5 shrink-0">
                      <GripVertical className="h-3.5 w-3.5 cursor-move" aria-label="Drag to move" />
                      <button type="button" aria-label={`Edit ${w.title}`} onClick={() => setEditing(w)}><Pencil className="h-3.5 w-3.5" /></button>
                      <button type="button" aria-label={`Delete ${w.title}`} onClick={() => change({ widgets: widgets.filter((x) => x.id !== w.id) })}><Trash2 className="h-3.5 w-3.5" style={{ color: "#dc3c3d" }} /></button>
                    </span>
                  )}
                </div>
                {!!payload?.ignored_filters?.length && (
                  <div className="text-[10px] mb-1" style={{ color: theme.muted }}>⚠ Not filtered by {payload.ignored_filters.join(", ")}</div>
                )}
                <div className="flex-1 min-h-0" style={w.widget_type === "KPI_CARD" || w.widget_type === "GAUGE" ? { height: 100, flex: "none" } : undefined}>
                  {!payload ? (
                    <div className="text-xs" style={{ color: theme.muted }}>Loading…</div>
                  ) : payload.error ? (
                    <div className="text-xs" style={{ color: "#dc3c3d" }}>{payload.error}</div>
                  ) : (
                    <Visual widget={w} payload={payload} theme={theme} colorOf={colorOf} onPick={pick} />
                  )}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {editing && (
        <WidgetEditor
          key={editing === "new" ? "new" : editing.id}
          widget={editing === "new" ? null : editing}
          reports={reports}
          pages={pages.filter(Boolean)}
          page={activePage}
          currency={widgets[0]?.currency ?? "INR"}
          onClose={() => setEditing(null)}
          onSave={(saved) => {
            change({ widgets: widgets.some((w) => w.id === saved.id) ? widgets.map((w) => (w.id === saved.id ? saved : w)) : [...widgets, saved] });
            setPage(saved.page || "");
            setEditing(null);
          }}
        />
      )}
    </div>
  );
}
