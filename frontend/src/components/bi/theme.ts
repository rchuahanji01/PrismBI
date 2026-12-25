import type { CSSProperties } from "react";

export type ThemeName = "light" | "dark" | "navy";

const LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];

export interface Theme {
  label: string;
  plane: string;
  surface: string;
  ink: string;
  muted: string;
  grid: string;
  border: string;
  series: string[];
}

export const THEMES: Record<ThemeName, Theme> = {
  light: { label: "Light", plane: "#f3f4f6", surface: "#ffffff", ink: "#191919", muted: "#666666", grid: "#e7e7e7", border: "rgba(11,11,11,0.10)", series: LIGHT },
  dark: { label: "Dark", plane: "#0b0b0b", surface: "#191919", ink: "#efefef", muted: "#9c9c9c", grid: "#303030", border: "rgba(255,255,255,0.10)", series: DARK },
  navy: { label: "Navy", plane: "#0a1428", surface: "#12203a", ink: "#eef3fb", muted: "#9fb0cc", grid: "#24375a", border: "rgba(255,255,255,0.12)", series: DARK },
};

export const STATUS = {
  good: { color: "#0aac23", label: "✓ Within limit" },
  warn: { color: "#fbb315", label: "! Watch" },
  bad: { color: "#dc3c3d", label: "✕ Breached" },
};

export const inputStyle = (theme: Theme): CSSProperties => ({
  background: theme.surface,
  color: theme.ink,
  border: `1px solid ${theme.border}`,
});

const locale = (currency: string) => (currency === "INR" ? "en-IN" : "en-US");

export function formatValue(value: number | null | undefined, format: string, currency = "INR"): string {
  if (value === null || value === undefined) return "—";
  if (format === "PERCENT") return `${value.toFixed(2)}%`;
  // Banks report rupees in lakh and crore.
  if (currency === "INR" && Math.abs(value) >= 100000) {
    const [unit, suffix] = Math.abs(value) >= 1e7 ? [1e7, "Cr"] : [1e5, "L"];
    const scaled = (value / unit).toLocaleString("en-IN", { maximumFractionDigits: 2 });
    return format === "CURRENCY" ? `₹${scaled} ${suffix}` : `${scaled} ${suffix}`;
  }
  const compact = Math.abs(value) >= 100000;
  return new Intl.NumberFormat(locale(currency), {
    ...(format === "CURRENCY" ? { style: "currency", currency } : {}),
    notation: compact ? "compact" : "standard",
    maximumFractionDigits: 2,
  }).format(value);
}

export const axisValue = (value: number, currency: string) =>
  new Intl.NumberFormat(locale(currency), { notation: "compact", maximumFractionDigits: 1 }).format(value);

export const plainNumber = (value: number, currency: string) => value.toLocaleString(locale(currency));
