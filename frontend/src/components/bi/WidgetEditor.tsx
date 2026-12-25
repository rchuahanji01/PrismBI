import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import type { DashboardWidgetConfig, ReportDefinition, WidgetType } from "@/types";
import { Button } from "@/components/ui/button";
import { apiError } from "@/lib/utils";

export interface Column {
  name: string;
  kind: "measure" | "dimension" | "date" | "id" | "text";
  distinct: number;
}

export const useColumns = (reportId: number | undefined) =>
  useQuery({
    queryKey: ["bi-columns", reportId],
    enabled: Boolean(reportId),
    staleTime: 5 * 60 * 1000,
    queryFn: async () => (await api.get<{ columns: Column[]; rows: number }>(`/dashboards/columns/${reportId}`)).data,
  });

const TYPES: [WidgetType, string][] = [
  ["KPI_CARD", "KPI card"], ["GAUGE", "Gauge (percent)"], ["BAR_CHART", "Column chart"], ["HBAR_CHART", "Bar ranking"],
  ["STACKED_BAR", "Stacked columns"], ["COMBO", "Two-measure columns"], ["LINE_CHART", "Line"], ["AREA_CHART", "Area"],
  ["PIE_CHART", "Pie"], ["DONUT_CHART", "Donut"], ["TREEMAP", "Treemap"], ["WATERFALL", "Waterfall"],
  ["SCATTER", "Scatter"], ["MATRIX", "Pivot matrix"], ["DATA_TABLE", "Table"],
];
const AGGREGATES: [string, string][] = [
  ["sum", "Sum of"], ["avg", "Average of"], ["count", "Count of rows"], ["count_distinct", "Distinct count of"],
  ["min", "Minimum of"], ["max", "Maximum of"], ["formula", "Formula"],
];

interface Measure {
  agg: string;
  field?: string;
  text?: string;
  [key: string]: unknown;
}

const fieldClass = "h-8 w-full rounded border border-input bg-card px-2 text-xs text-foreground";

function MeasureInput({ value, onChange, columns, original }: { value: Measure; onChange: (m: Measure) => void; columns: Column[]; original?: Measure }) {
  // Calculations made by a template (ratios, conditions) can be kept as they are.
  const special = Boolean(original && (original.agg === "ratio" || original.agg === "mismatch" || original.where));
  const kept = special && value === original;
  return (
    <div className="space-y-1">
      <select
        className={fieldClass}
        value={kept ? "keep" : value.agg}
        onChange={(e) => onChange(e.target.value === "keep" && original ? original : { agg: e.target.value, field: value.field, text: value.text })}
      >
        {special && <option value="keep">Keep the template's calculation</option>}
        {AGGREGATES.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select>
      {!kept && value.agg === "formula" && (
        <>
          <textarea
            className={`${fieldClass} h-16 py-1 font-mono`}
            placeholder="SUM(total_overdue) / SUM(principal_outstanding) * 100"
            value={value.text ?? ""}
            onChange={(e) => onChange({ agg: "formula", text: e.target.value })}
          />
          <p className="text-[10px] text-muted-foreground">
            SUM, AVG, MIN, MAX, COUNT(), DISTINCT(col), SUMIF(col, test), COUNTIF(test), + − × ÷
          </p>
        </>
      )}
      {!kept && !["formula", "count"].includes(value.agg) && (
        <select className={fieldClass} value={value.field ?? ""} onChange={(e) => onChange({ agg: value.agg, field: e.target.value })}>
          <option value="">Choose column</option>
          {columns
            .filter((c) => value.agg === "count_distinct" || c.kind === "measure" || c.kind === "dimension")
            .map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
        </select>
      )}
    </div>
  );
}

interface Props {
  widget: DashboardWidgetConfig | null;
  reports: ReportDefinition[];
  pages: string[];
  page: string;
  currency: string;
  onSave: (widget: DashboardWidgetConfig) => void;
  onClose: () => void;
}

export function WidgetEditor({ widget, reports, pages, page, currency, onSave, onClose }: Props) {
  const query = (widget?.query ?? {}) as Record<string, any>;
  const original: Measure | undefined = query.measure;
  const [type, setType] = useState<WidgetType>(widget?.widget_type ?? "BAR_CHART");
  const [title, setTitle] = useState(widget?.title ?? "");
  const [reportId, setReportId] = useState<number>(widget?.report_id ?? reports[0]?.id ?? 0);
  const [group, setGroup] = useState<string>(query.group ?? widget?.x_key ?? "");
  const [series, setSeries] = useState<string>(query.series ?? "");
  const [date, setDate] = useState<string>(query.date ?? "");
  const [measure, setMeasure] = useState<Measure>(original ?? { agg: widget?.aggregation === "COUNT" ? "count" : "sum", field: widget?.y_key });
  const [measure2, setMeasure2] = useState<Measure>(query.measure2 ?? { agg: "sum" });
  const [tableColumns, setTableColumns] = useState<string[]>(query.columns ?? []);
  const [sort, setSort] = useState<string>(query.sort ?? "");
  const [format, setFormat] = useState(widget?.value_format ?? "NUMBER");
  const [span, setSpan] = useState(widget?.col_span ?? 6);
  const [height, setHeight] = useState(widget?.height_px ?? 240);
  const [pageName, setPageName] = useState(widget?.page ?? page);
  const [warn, setWarn] = useState<string>(widget?.rule ? String(widget.rule.warn) : "");
  const [bad, setBad] = useState<string>(widget?.rule ? String(widget.rule.bad) : "");
  const [higherIsGood, setHigherIsGood] = useState(widget?.rule?.direction === "higher_is_good");

  const { data, error } = useColumns(reportId);
  const columns = data?.columns ?? [];
  const isValue = type === "KPI_CARD" || type === "GAUGE";
  const isTable = type === "DATA_TABLE";
  const needsSeries = type === "STACKED_BAR" || type === "MATRIX";
  const needsSecond = type === "COMBO" || type === "SCATTER";
  const groupIsDate = columns.find((c) => c.name === group)?.kind === "date";
  const complete = (m: Measure) => m === original || m.agg === "count" || (m.agg === "formula" ? Boolean(m.text) : Boolean(m.field));
  const ready =
    title.trim() && reportId &&
    (isTable ? tableColumns.length > 0 : complete(measure)) &&
    (isTable || isValue || group) && (!needsSeries || series) && (!needsSecond || complete(measure2));

  const save = () => {
    let next: Record<string, unknown>;
    if (isTable) next = { columns: tableColumns, sort: sort || null, where: query.where ?? null };
    else if (isValue) next = { measure, ...(date ? { date } : {}) };
    else {
      next = { measure, group, bucket: groupIsDate ? "month" : null };
      if (needsSeries) next.series = series;
      if (needsSecond) next.measure2 = measure2;
    }
    onSave({
      ...(widget ?? { id: `w-${Date.now()}`, color: "#257de0", aggregation: "SUM", currency }),
      title: title.trim(),
      report_id: reportId,
      widget_type: type,
      query: next,
      x_key: undefined,
      y_key: undefined,
      value_format: type === "GAUGE" ? "PERCENT" : format,
      col_span: span,
      height_px: height,
      page: pageName.trim() || null,
      rule: isValue && warn !== "" && bad !== "" ? { warn: Number(warn), bad: Number(bad), direction: higherIsGood ? "higher_is_good" : "higher_is_bad" } : null,
    });
  };

  const columnSelect = (value: string, onChange: (v: string) => void, filter: (c: Column) => boolean, empty = "Choose column") => (
    <select className={fieldClass} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{empty}</option>
      {columns.filter((c) => filter(c) || c.name === value).map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
    </select>
  );
  const row = (label: string, control: JSX.Element) => (
    <label className="block space-y-1">
      <span className="block text-[11px] font-medium text-muted-foreground">{label}</span>
      {control}
    </label>
  );
  const groupable = (c: Column) => c.kind !== "measure" && c.kind !== "id";

  return (
    <aside aria-label="Visual editor" className="fixed right-0 top-0 bottom-0 z-40 w-80 overflow-y-auto border-l bg-card text-foreground p-4 space-y-3 shadow-xl text-xs">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold text-sm">{widget ? "Edit visual" : "Add visual"}</h2>
        <Button variant="ghost" size="sm" onClick={onClose}>Close</Button>
      </div>
      {row("Visual type", <select className={fieldClass} value={type} onChange={(e) => setType(e.target.value as WidgetType)}>{TYPES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>)}
      {row("Title", <input className={fieldClass} value={title} onChange={(e) => setTitle(e.target.value)} />)}
      {row("Data", <select className={fieldClass} value={reportId} onChange={(e) => { setReportId(Number(e.target.value)); setGroup(""); setSeries(""); setDate(""); setTableColumns([]); }}>{reports.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>)}
      {error && <div role="alert" className="text-destructive">{apiError(error, "Could not read the columns")}</div>}
      {!isValue && !isTable && row(type === "SCATTER" ? "One point per" : "Group by", columnSelect(group, setGroup, groupable))}
      {needsSeries && row("Split by", columnSelect(series, setSeries, (c) => c.kind === "dimension"))}
      {!isTable && row(type === "SCATTER" ? "Horizontal value" : "Value", <MeasureInput value={measure} onChange={setMeasure} columns={columns} original={original} />)}
      {needsSecond && row(type === "SCATTER" ? "Vertical value" : "Second value", <MeasureInput value={measure2} onChange={setMeasure2} columns={columns} original={query.measure2} />)}
      {type === "KPI_CARD" && row("Trend by (optional)", columnSelect(date, setDate, (c) => c.kind === "date", "No trend"))}
      {isTable && (
        <>
          <fieldset className="space-y-1">
            <legend className="text-[11px] font-medium text-muted-foreground">Columns</legend>
            <div className="max-h-40 overflow-auto rounded border p-2 space-y-1">
              {columns.map((c) => (
                <label key={c.name} className="flex items-center gap-2">
                  <input type="checkbox" checked={tableColumns.includes(c.name)} onChange={(e) => setTableColumns((l) => (e.target.checked ? [...l, c.name] : l.filter((n) => n !== c.name)))} />
                  {c.name}
                </label>
              ))}
            </div>
          </fieldset>
          {row("Largest first by", columnSelect(sort, setSort, () => true, "No sorting"))}
        </>
      )}
      <div className="grid grid-cols-3 gap-2">
        {row("Format", <select className={fieldClass} value={format} onChange={(e) => setFormat(e.target.value as DashboardWidgetConfig["value_format"])}><option value="NUMBER">Number</option><option value="CURRENCY">Money</option><option value="PERCENT">Percent</option></select>)}
        {row("Width", <select className={fieldClass} value={span} onChange={(e) => setSpan(Number(e.target.value))}>{[2, 3, 4, 6, 8, 9, 12].map((n) => <option key={n} value={n}>{n}/12</option>)}</select>)}
        {row("Height", <input className={fieldClass} type="number" min={120} max={700} step={20} value={height} onChange={(e) => setHeight(Math.min(700, Math.max(120, Number(e.target.value))))} />)}
      </div>
      {row("Page (type a new name to add a page)", <><input className={fieldClass} list="bi-pages" value={pageName} onChange={(e) => setPageName(e.target.value)} /><datalist id="bi-pages">{pages.map((p) => <option key={p} value={p} />)}</datalist></>)}
      {isValue && (
        <fieldset className="grid grid-cols-2 gap-2">
          <legend className="text-[11px] font-medium text-muted-foreground mb-1">Traffic-light limits (optional)</legend>
          <input className={fieldClass} type="number" placeholder="Amber at" value={warn} onChange={(e) => setWarn(e.target.value)} />
          <input className={fieldClass} type="number" placeholder="Red at" value={bad} onChange={(e) => setBad(e.target.value)} />
          <label className="col-span-2 flex items-center gap-2"><input type="checkbox" checked={higherIsGood} onChange={(e) => setHigherIsGood(e.target.checked)} />Higher is better</label>
        </fieldset>
      )}
      <Button className="w-full" size="sm" disabled={!ready} onClick={save}>{widget ? "Apply" : "Add to page"}</Button>
    </aside>
  );
}
