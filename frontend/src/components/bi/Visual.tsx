import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Scatter, ScatterChart, Tooltip, Treemap, XAxis, YAxis, ZAxis,
} from "recharts";
import type { DashboardWidgetConfig } from "@/types";
import { axisValue, formatValue, plainNumber, STATUS, type Theme } from "./theme";

export interface Payload {
  columns: { name: string; type: string }[];
  rows: Record<string, unknown>[];
  row_count: number;
  kpi_value: number | null;
  status: "good" | "warn" | "bad" | null;
  trend?: { label: string; value: number | null }[];
  delta_pct?: number;
  delta_label?: string;
  series?: string[];
  x_key?: string;
  y_key?: string;
  group_field?: string;
  series_field?: string;
  bucket?: string | null;
  ignored_filters?: string[];
  error: string | null;
}

interface Props {
  widget: DashboardWidgetConfig;
  payload: Payload;
  theme: Theme;
  /** Stable colour per category, so a filter never repaints what stays on screen. */
  colorOf: (field: string | undefined, value: string, index: number) => string;
  onPick: (field: string, value: unknown, bucket?: string | null) => void;
}

const measureName = (widget: DashboardWidgetConfig, key: "measure" | "measure2") => {
  const measure = (widget.query as Record<string, { field?: string; agg?: string }> | null | undefined)?.[key];
  if (!measure) return widget.y_key ?? "Value";
  return (measure.field ?? measure.agg ?? "Value").replace(/_/g, " ");
};

export function Visual({ widget, payload, theme, colorOf, onPick }: Props) {
  const currency = widget.currency ?? "INR";
  const format = widget.value_format;
  const kind = widget.widget_type;
  const height = widget.height_px || 240;
  const show = (v: unknown) => formatValue(v === null || v === undefined ? null : Number(v), format, currency);
  const x = payload.x_key ?? "label";
  const y = payload.y_key ?? "value";
  // Ranges such as Current, 1-30, 31-60, 90+ read in their own order, not by size.
  const rangeStart = (label: unknown) => (/^current$/i.test(String(label)) ? 0 : parseInt(String(label), 10));
  const isRange = payload.rows.length > 1 && payload.rows.every((r) => /^(current|\d+\s*(-\s*\d+|\+))$/i.test(String(r[x])));
  const rows = isRange ? [...payload.rows].sort((a, b) => rangeStart(a[x]) - rangeStart(b[x])) : payload.rows;
  // Narrow cards with many categories get slanted labels so they do not run together.
  const crowded = rows.length > 4 && widget.col_span <= 4;
  const tick = { fontSize: 10, fill: theme.muted };
  const tooltip = (
    <Tooltip
      formatter={(v) => show(v)}
      cursor={{ fill: theme.grid, fillOpacity: 0.35 }}
      contentStyle={{ background: theme.surface, border: `1px solid ${theme.border}`, color: theme.ink, fontSize: 11 }}
      itemStyle={{ color: theme.ink }}
      labelStyle={{ color: theme.muted }}
    />
  );
  const grid = <CartesianGrid stroke={theme.grid} vertical={false} />;
  const legend = <Legend wrapperStyle={{ fontSize: 11 }} formatter={(v) => <span style={{ color: theme.muted }}>{v}</span>} />;
  const pick = (value: unknown) => {
    const field = payload.group_field ?? x;
    if (value !== undefined && value !== "Other") onPick(field, value, payload.bucket);
  };
  const byName = (entry: Record<string, unknown>) => pick(entry?.[x] ?? (entry?.payload as Record<string, unknown>)?.[x]);
  const yAxis = <YAxis tick={tick} width={48} axisLine={false} tickLine={false} tickFormatter={(v) => axisValue(v, currency)} />;
  const xAxis = (
    <XAxis
      dataKey={x}
      tick={tick}
      tickLine={false}
      stroke={theme.grid}
      interval={rows.length <= 10 ? 0 : "preserveStartEnd"}
      {...(crowded ? { angle: -35, textAnchor: "end" as const, height: 56 } : {})}
    />
  );

  if (kind === "KPI_CARD") {
    const tone = payload.status ? STATUS[payload.status] : null;
    const delta = payload.delta_pct;
    return (
      <div className="flex flex-col justify-between h-full">
        <div>
          <div className="text-[26px] leading-tight font-bold">{show(payload.kpi_value)}</div>
          {tone && <div className="text-[11px] font-semibold" style={{ color: tone.color }}>{tone.label}</div>}
          {delta !== undefined && (
            <div className="text-[11px]" style={{ color: theme.muted }} title={payload.delta_label}>
              {delta >= 0 ? "▲" : "▼"} {Math.abs(delta)}% on previous month
            </div>
          )}
        </div>
        {payload.trend && payload.trend.length > 1 ? (
          <div style={{ height: 36 }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={payload.trend}>
                <XAxis dataKey="label" hide />
                {tooltip}
                <Area dataKey="value" type="linear" stroke={theme.series[0]} fill={theme.series[0]} fillOpacity={0.15} strokeWidth={2} isAnimationActive={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div className="text-[11px]" style={{ color: theme.muted }}>{plainNumber(payload.row_count, currency)} rows</div>
        )}
      </div>
    );
  }

  if (kind === "GAUGE") {
    const tone = payload.status ? STATUS[payload.status] : null;
    const value = payload.kpi_value ?? 0;
    // Percentages under 10 would be a sliver on a 0-100 dial, so the dial adapts and says so.
    const max = value <= 10 ? 10 : 100;
    const filled = Math.max(0, Math.min(value, max));
    return (
      <div className="relative h-full" style={{ minHeight: 96 }}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={[{ v: filled }, { v: max - filled }]} dataKey="v" startAngle={180} endAngle={0} cy="85%" innerRadius="105%" outerRadius="150%" stroke="none" isAnimationActive={false}>
              <Cell fill={tone?.color ?? theme.series[0]} />
              <Cell fill={theme.grid} />
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="absolute inset-x-0 bottom-0 text-center">
          <div className="text-xl font-bold leading-tight">{show(payload.kpi_value)}</div>
          <div className="text-[10px]" style={{ color: tone?.color ?? theme.muted }}>{tone ? tone.label : ""} · dial 0–{max}%</div>
        </div>
      </div>
    );
  }

  if (!rows.length) return <div className="text-xs" style={{ color: theme.muted }}>No rows match.</div>;

  if (kind === "DATA_TABLE") {
    const columns = payload.columns.map((c) => c.name);
    return (
      <div className="overflow-auto" style={{ maxHeight: height }}>
        <table className="w-full text-[11px]">
          <thead className="sticky top-0 text-left" style={{ background: theme.surface, color: theme.muted }}>
            <tr>{columns.map((c) => <th key={c} className="px-2 py-1.5 font-medium whitespace-nowrap">{c.replace(/_/g, " ")}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} style={{ borderTop: `1px solid ${theme.grid}` }}>
                {columns.map((c) => (
                  <td key={c} className="px-2 py-1 whitespace-nowrap tabular-nums">
                    {row[c] === null || row[c] === undefined ? "—" : typeof row[c] === "number" ? plainNumber(row[c] as number, currency) : String(row[c])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (kind === "MATRIX") {
    const series = payload.series ?? [];
    const peak = Math.max(1, ...rows.flatMap((r) => series.map((s) => Math.abs(Number(r[s] ?? 0)))));
    return (
      <div className="overflow-auto" style={{ maxHeight: height }}>
        <table className="w-full text-[11px]">
          <thead style={{ color: theme.muted }}>
            <tr>
              <th className="px-2 py-1 text-left font-medium">{payload.group_field?.replace(/_/g, " ")}</th>
              {series.map((s) => <th key={s} className="px-2 py-1 text-right font-medium whitespace-nowrap">{s}</th>)}
              <th className="px-2 py-1 text-right font-semibold">Total</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={String(row.label)} style={{ borderTop: `1px solid ${theme.grid}` }}>
                <td className="px-2 py-1 whitespace-nowrap cursor-pointer" onClick={() => pick(row.label)}>{String(row.label)}</td>
                {series.map((s) => (
                  <td key={s} className="px-2 py-1 text-right tabular-nums" style={{ background: `rgba(51,140,237,${(Math.abs(Number(row[s] ?? 0)) / peak) * 0.45})` }}>
                    {show(row[s])}
                  </td>
                ))}
                {/* Adding percentages or averages across a row would be meaningless. */}
                <td className="px-2 py-1 text-right font-semibold tabular-nums">
                  {format === "PERCENT" || !isAdditive(widget) ? "—" : show(series.reduce((sum, s) => sum + Number(row[s] ?? 0), 0))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (kind === "TREEMAP") {
    const data = rows.filter((r) => Number(r[y]) > 0).map((r) => ({ name: String(r[x]), size: Number(r[y]) }));
    return (
      <div style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <Treemap data={data} dataKey="size" isAnimationActive={false} content={<TreeCell theme={theme} onPick={pick} />}>
            {tooltip}
          </Treemap>
        </ResponsiveContainer>
      </div>
    );
  }

  let chart: JSX.Element;
  if (kind === "STACKED_BAR") {
    chart = (
      <BarChart data={rows}>
        {grid}
        <XAxis dataKey="label" tick={tick} tickLine={false} stroke={theme.grid} />
        {yAxis}
        {tooltip}
        {legend}
        {(payload.series ?? []).map((s, i) => (
          <Bar key={s} dataKey={s} stackId="a" fill={colorOf(payload.series_field, s, i)} stroke={theme.surface} strokeWidth={1} maxBarSize={56} isAnimationActive={false} className="cursor-pointer" onClick={(e) => pick(e?.label)} />
        ))}
      </BarChart>
    );
  } else if (kind === "COMBO") {
    chart = (
      <ComposedChart data={rows}>
        {grid}
        {xAxis}
        {yAxis}
        {tooltip}
        {legend}
        <Bar dataKey="value" name={measureName(widget, "measure")} fill={theme.series[0]} radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={false} onClick={byName} />
        <Bar dataKey="value2" name={measureName(widget, "measure2")} fill={theme.series[1]} radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={false} onClick={byName} />
      </ComposedChart>
    );
  } else if (kind === "SCATTER") {
    chart = (
      <ScatterChart>
        <CartesianGrid stroke={theme.grid} />
        <XAxis type="number" dataKey="value" name={measureName(widget, "measure")} tick={tick} stroke={theme.grid} tickFormatter={(v) => axisValue(v, currency)} />
        <YAxis type="number" dataKey="value2" name={measureName(widget, "measure2")} tick={tick} width={48} stroke={theme.grid} tickFormatter={(v) => axisValue(v, currency)} />
        <ZAxis range={[70, 70]} />
        <Tooltip
          content={({ payload: items }) => {
            const point = items?.[0]?.payload as Record<string, unknown> | undefined;
            return point ? (
              <div className="rounded px-2 py-1 text-[11px]" style={{ background: theme.surface, border: `1px solid ${theme.border}`, color: theme.ink }}>
                <div className="font-semibold">{String(point.label)}</div>
                <div>{measureName(widget, "measure")}: {show(point.value)}</div>
                <div>{measureName(widget, "measure2")}: {show(point.value2)}</div>
              </div>
            ) : null;
          }}
        />
        <Scatter data={rows} fill={theme.series[0]} isAnimationActive={false} onClick={(e) => pick((e as { label?: unknown })?.label)} />
      </ScatterChart>
    );
  } else if (kind === "WATERFALL") {
    let running = 0;
    const steps = rows.map((r) => {
      const value = Number(r[y] ?? 0);
      const step = { name: String(r[x]), base: running, value, total: false };
      running += value;
      return step;
    });
    steps.push({ name: "Total", base: 0, value: running, total: true });
    chart = (
      <BarChart data={steps}>
        {grid}
        <XAxis dataKey="name" tick={tick} tickLine={false} stroke={theme.grid} />
        {yAxis}
        <Tooltip
          cursor={{ fill: theme.grid, fillOpacity: 0.35 }}
          content={({ payload: items }) => {
            const step = items?.[0]?.payload as { name: string; value: number } | undefined;
            return step ? (
              <div className="rounded px-2 py-1 text-[11px]" style={{ background: theme.surface, border: `1px solid ${theme.border}`, color: theme.ink }}>
                {step.name}: {show(step.value)}
              </div>
            ) : null;
          }}
        />
        <Bar dataKey="base" stackId="w" fill="transparent" isAnimationActive={false} />
        <Bar dataKey="value" stackId="w" maxBarSize={56} isAnimationActive={false} onClick={(e) => e?.name !== "Total" && pick(e?.name)}>
          {steps.map((s) => <Cell key={s.name} fill={s.total ? theme.muted : theme.series[0]} />)}
        </Bar>
      </BarChart>
    );
  } else if (kind === "HBAR_CHART") {
    const top = rows.slice(0, 10);
    chart = (
      <BarChart data={top} layout="vertical" margin={{ left: 8 }}>
        <CartesianGrid stroke={theme.grid} horizontal={false} />
        <XAxis type="number" tick={tick} stroke={theme.grid} tickFormatter={(v) => axisValue(v, currency)} />
        <YAxis type="category" dataKey={x} tick={tick} width={110} axisLine={false} tickLine={false} interval={0} />
        {tooltip}
        <Bar dataKey={y} name={measureName(widget, "measure")} fill={theme.series[0]} radius={[0, 4, 4, 0]} maxBarSize={22} isAnimationActive={false} onClick={byName} />
      </BarChart>
    );
  } else if (kind === "LINE_CHART") {
    chart = (
      <LineChart data={rows}>
        {grid}{xAxis}{yAxis}{tooltip}
        <Line dataKey={y} name={measureName(widget, "measure")} type="linear" stroke={theme.series[0]} strokeWidth={2} dot={false} isAnimationActive={false} />
      </LineChart>
    );
  } else if (kind === "AREA_CHART") {
    chart = (
      <AreaChart data={rows}>
        {grid}{xAxis}{yAxis}{tooltip}
        <Area dataKey={y} name={measureName(widget, "measure")} type="linear" stroke={theme.series[0]} strokeWidth={2} fill={theme.series[0]} fillOpacity={0.15} isAnimationActive={false} />
      </AreaChart>
    );
  } else if (kind === "PIE_CHART" || kind === "DONUT_CHART") {
    // At most eight slices; the tail is folded together when the figures can be added.
    let slices = rows.slice(0, 8);
    if (rows.length > 8 && isAdditive(widget)) {
      const rest = rows.slice(7).reduce((sum, r) => sum + Number(r[y] ?? 0), 0);
      slices = [...rows.slice(0, 7), { [x]: "Other", [y]: rest }];
    }
    chart = (
      <PieChart>
        {tooltip}
        {legend}
        <Pie data={slices} dataKey={y} nameKey={x} innerRadius={kind === "DONUT_CHART" ? "55%" : 0} outerRadius="85%" stroke={theme.surface} strokeWidth={2} isAnimationActive={false} className="cursor-pointer" onClick={byName}>
          {slices.map((r, i) => <Cell key={String(r[x])} fill={colorOf(payload.group_field, String(r[x]), i)} />)}
        </Pie>
      </PieChart>
    );
  } else {
    chart = (
      <BarChart data={rows}>
        {grid}{xAxis}{yAxis}{tooltip}
        <Bar dataKey={y} name={measureName(widget, "measure")} fill={theme.series[0]} radius={[4, 4, 0, 0]} maxBarSize={56} isAnimationActive={false} className="cursor-pointer" onClick={byName} />
      </BarChart>
    );
  }
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">{chart}</ResponsiveContainer>
    </div>
  );
}

function isAdditive(widget: DashboardWidgetConfig): boolean {
  const agg = (widget.query as { measure?: { agg?: string } } | null | undefined)?.measure?.agg ?? widget.aggregation;
  return ["sum", "count"].includes(String(agg).toLowerCase());
}

interface TreeCellProps {
  theme: Theme;
  onPick: (value: unknown) => void;
  x?: number;
  y?: number;
  width?: number;
  height?: number;
  name?: string;
  index?: number;
  depth?: number;
}

function TreeCell({ theme, onPick, x = 0, y = 0, width = 0, height = 0, name, index = 0, depth }: TreeCellProps) {
  if (depth === 0) return <g />;
  return (
    <g className="cursor-pointer" onClick={() => onPick(name)}>
      <rect x={x} y={y} width={width} height={height} fill={theme.series[0]} fillOpacity={Math.max(0.35, 1 - index * 0.06)} stroke={theme.surface} strokeWidth={2} />
      {width > 60 && height > 20 && (
        <text x={x + 6} y={y + 15} fontSize={10} fill="#ffffff" stroke="none">
          {String(name).slice(0, Math.floor(width / 6))}
        </text>
      )}
    </g>
  );
}
