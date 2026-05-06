/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * NewslettersTable — sortable HTML table with progress-bar columns.
 *
 * Renders the All Newsletters list. Replacement for the stock
 * `type: table` panel so we can render Open rate + CTOR
 * (click-to-open rate) as inline horizontal bars instead of bare
 * percentages — operator can scan the column and spot under/over-
 * performers without reading every number.
 *
 * Click-to-drill drawer is held for v0.3.0; row click is a no-op for
 * v0.2.0.
 *
 * Dashboard YAML config consumed:
 *   query     : SQL string returning rows
 *   title     : optional panel title
 *   engine    : "postgres"
 *   columns   : Array<ColumnConfig> — per-column rendering metadata
 *   page_size : optional, default 50
 *
 * ColumnConfig:
 *   field   : column name in the SQL output
 *   label   : header text
 *   display : "text" | "number" | "progress_bar" (default "text")
 *   max     : numeric max for progress_bar scale (default 100)
 *   format  : "percent" | "compact" | "integer" (default "integer" for
 *             numeric; "text" leaves untouched)
 *   align   : "left" | "right" | "center" (default "left" for text,
 *             "right" for numeric/progress)
 *
 * Reference: docs/05-widgets-custom-react.md in the parent SDK guide.
 */

import { useEffect, useMemo, useState } from "react";

interface ColumnConfig {
  field: string;
  label: string;
  display?: "text" | "number" | "progress_bar";
  max?: number;
  format?: "percent" | "compact" | "integer";
  align?: "left" | "right" | "center";
}

interface Config {
  query: string;
  title?: string;
  engine?: string;
  columns: ColumnConfig[];
  page_size?: number;
}

interface Row {
  [key: string]: unknown;
}

type SortDir = "asc" | "desc";

function asNumber(x: unknown): number | null {
  if (x === null || x === undefined) return null;
  if (typeof x === "number" && Number.isFinite(x)) return x;
  if (typeof x === "string") {
    const n = Number(x);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

function asString(x: unknown): string {
  return x === null || x === undefined ? "" : String(x);
}

function fmtNumber(n: number | null, format: ColumnConfig["format"]): string {
  if (n === null) return "—";
  const fmt = window.NousViz.widgets.formatNumber;
  if (format === "percent") return `${n.toFixed(1)}%`;
  if (format === "compact") {
    if (Math.abs(n) >= 1000) return `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k`;
    return Math.round(n).toString();
  }
  return fmt(n);
}

/**
 * Inline horizontal progress bar. Color shades from low (red-ish) to
 * high (green-ish) along the value/max ratio so the operator can spot
 * outliers visually. Width capped at 80px so the column doesn't get
 * too fat in narrow panels.
 */
function ProgressBar({ value, max }: { value: number | null; max: number }) {
  if (value === null) {
    return <span style={{ color: "#71717a", fontVariantNumeric: "tabular-nums" }}>—</span>;
  }
  const ratio = Math.max(0, Math.min(1, value / max));
  // Hue: 5 (red) at 0, 142 (green) at max. Saturation/lightness held
  // for readability against dark backgrounds.
  const hue = Math.round(5 + (142 - 5) * ratio);
  const fill = `hsl(${hue}, 60%, 50%)`;
  return (
    <div
      style={{
        display: "inline-block",
        width: 80,
        height: 6,
        background: "#27272a",   // zinc-800
        borderRadius: 3,
        overflow: "hidden",
        verticalAlign: "middle",
      }}
      aria-label={`${value.toFixed(1)} of ${max}`}
    >
      <div
        style={{
          width: `${ratio * 100}%`,
          height: "100%",
          background: fill,
        }}
      />
    </div>
  );
}

function ProgressCell({ value, max, format }: { value: number | null; max: number; format: ColumnConfig["format"] }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, justifyContent: "flex-end" }}>
      <span style={{
        fontVariantNumeric: "tabular-nums",
        minWidth: 38,
        textAlign: "right",
        color: value === null ? "#71717a" : "#fafafa",
      }}>
        {fmtNumber(value, format)}
      </span>
      <ProgressBar value={value} max={max} />
    </div>
  );
}

function SortIndicator({ active, dir }: { active: boolean; dir: SortDir }) {
  if (!active) {
    return <span style={{ color: "#52525b", marginLeft: 4 }}>↕</span>;
  }
  return (
    <span style={{ color: "#a1a1aa", marginLeft: 4 }}>
      {dir === "asc" ? "↑" : "↓"}
    </span>
  );
}

export default function NewslettersTable(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;
  const {
    query,
    title,
    engine = "postgres",
    columns = [],
    page_size = 50,
  } = config;

  const [rows, setRows] = useState<Row[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [sortField, setSortField] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<SortDir>("desc");
  const [page, setPage] = useState(0);

  useEffect(() => {
    let cancelled = false;
    if (!query) {
      setError("No query configured");
      setLoaded(true);
      return;
    }
    window.NousViz.widgets
      .apiFetch("/api/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sql: query, engine }),
      })
      .then(async (r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data: unknown) => {
        if (cancelled) return;
        const dataRows =
          (data as { rows?: Row[] })?.rows ??
          (Array.isArray(data) ? (data as Row[]) : []);
        setRows(dataRows);
        setLoaded(true);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, [query, engine]);

  const sortedRows = useMemo(() => {
    if (!sortField) return rows;
    const copy = [...rows];
    copy.sort((a, b) => {
      const av = a[sortField];
      const bv = b[sortField];
      // Nulls sort last regardless of direction.
      if (av === null || av === undefined) return 1;
      if (bv === null || bv === undefined) return -1;
      const an = asNumber(av);
      const bn = asNumber(bv);
      let cmp: number;
      if (an !== null && bn !== null) cmp = an - bn;
      else cmp = asString(av).localeCompare(asString(bv));
      return sortDir === "asc" ? cmp : -cmp;
    });
    return copy;
  }, [rows, sortField, sortDir]);

  const pageRows = useMemo(() => {
    const start = page * page_size;
    return sortedRows.slice(start, start + page_size);
  }, [sortedRows, page, page_size]);

  const totalPages = Math.max(1, Math.ceil(sortedRows.length / page_size));

  function toggleSort(field: string) {
    if (sortField === field) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortField(field);
      setSortDir("desc");
    }
    setPage(0);
  }

  if (!loaded) {
    return (
      <div className="bg-card border border-border rounded-lg p-4">
        {title && <div className="text-sm font-medium mb-2">{title}</div>}
        <div className="text-xs text-muted-foreground">Loading…</div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-card border border-border rounded-lg p-4">
        {title && <div className="text-sm font-medium mb-2">{title}</div>}
        <div className="text-xs" style={{ color: "#f87171" }}>Query failed: {error}</div>
      </div>
    );
  }

  if (rows.length === 0) {
    return (
      <div className="bg-card border border-border rounded-lg p-4">
        {title && <div className="text-sm font-medium mb-2">{title}</div>}
        <div className="text-xs text-muted-foreground">No newsletters yet.</div>
      </div>
    );
  }

  function alignFor(col: ColumnConfig): "left" | "right" | "center" {
    if (col.align) return col.align;
    if (col.display === "progress_bar") return "right";
    if (col.display === "number") return "right";
    return "left";
  }

  function renderCell(row: Row, col: ColumnConfig) {
    const raw = row[col.field];
    if (col.display === "progress_bar") {
      return <ProgressCell value={asNumber(raw)} max={col.max ?? 100} format={col.format} />;
    }
    if (col.display === "number") {
      return (
        <span style={{ fontVariantNumeric: "tabular-nums" }}>
          {fmtNumber(asNumber(raw), col.format)}
        </span>
      );
    }
    return <span>{asString(raw)}</span>;
  }

  return (
    <div className="bg-card border border-border rounded-lg p-4 overflow-x-auto">
      {title && (
        <div className="text-sm font-medium mb-3 text-foreground" style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
          <span>{title}</span>
          <span style={{ fontSize: 11, color: "#71717a", fontWeight: 400 }}>
            {sortedRows.length} {sortedRows.length === 1 ? "newsletter" : "newsletters"}
          </span>
        </div>
      )}
      <table className="text-xs border-collapse" style={{ width: "100%" }}>
        <thead>
          <tr>
            {columns.map((col) => (
              <th
                key={col.field}
                onClick={() => toggleSort(col.field)}
                className="px-2 py-2 text-muted-foreground font-medium border-b border-border whitespace-nowrap"
                style={{
                  textAlign: alignFor(col),
                  cursor: "pointer",
                  userSelect: "none",
                }}
                title={`Sort by ${col.label}`}
              >
                {col.label}
                <SortIndicator active={sortField === col.field} dir={sortDir} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {pageRows.map((row, idx) => (
            <tr key={idx} className="border-b border-border">
              {columns.map((col) => (
                <td
                  key={col.field}
                  className="px-2 py-1.5 whitespace-nowrap"
                  style={{ textAlign: alignFor(col) }}
                >
                  {renderCell(row, col)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {totalPages > 1 && (
        <div style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginTop: 12,
          fontSize: 11,
          color: "#a1a1aa",
        }}>
          <span>
            Showing {page * page_size + 1}-{Math.min((page + 1) * page_size, sortedRows.length)} of {sortedRows.length}
          </span>
          <div style={{ display: "flex", gap: 6 }}>
            <button
              type="button"
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0}
              style={{
                padding: "2px 10px",
                fontSize: 11,
                border: "1px solid rgba(255,255,255,0.15)",
                background: "transparent",
                color: page === 0 ? "#52525b" : "#a1a1aa",
                cursor: page === 0 ? "default" : "pointer",
                borderRadius: 4,
              }}
            >
              Prev
            </button>
            <span style={{ padding: "2px 6px" }}>{page + 1} / {totalPages}</span>
            <button
              type="button"
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              disabled={page >= totalPages - 1}
              style={{
                padding: "2px 10px",
                fontSize: 11,
                border: "1px solid rgba(255,255,255,0.15)",
                background: "transparent",
                color: page >= totalPages - 1 ? "#52525b" : "#a1a1aa",
                cursor: page >= totalPages - 1 ? "default" : "pointer",
                borderRadius: 4,
              }}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
