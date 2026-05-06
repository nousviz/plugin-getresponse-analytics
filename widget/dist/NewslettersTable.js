// NewslettersTable.tsx
import { useEffect, useMemo, useState } from "/api/widget-runtime/react.js";
import { jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
function asNumber(x) {
  if (x === null || x === void 0) return null;
  if (typeof x === "number" && Number.isFinite(x)) return x;
  if (typeof x === "string") {
    const n = Number(x);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}
function asString(x) {
  return x === null || x === void 0 ? "" : String(x);
}
function fmtNumber(n, format) {
  if (n === null) return "\u2014";
  const fmt = window.NousViz.widgets.formatNumber;
  if (format === "percent") return `${n.toFixed(1)}%`;
  if (format === "compact") {
    if (Math.abs(n) >= 1e3) return `${(n / 1e3).toFixed(n >= 1e4 ? 0 : 1)}k`;
    return Math.round(n).toString();
  }
  return fmt(n);
}
function ProgressBar({ value, max }) {
  if (value === null) {
    return /* @__PURE__ */ jsx("span", { style: { color: "#71717a", fontVariantNumeric: "tabular-nums" }, children: "\u2014" });
  }
  const ratio = Math.max(0, Math.min(1, value / max));
  const hue = Math.round(5 + (142 - 5) * ratio);
  const fill = `hsl(${hue}, 60%, 50%)`;
  return /* @__PURE__ */ jsx(
    "div",
    {
      style: {
        display: "inline-block",
        width: 80,
        height: 6,
        background: "#27272a",
        // zinc-800
        borderRadius: 3,
        overflow: "hidden",
        verticalAlign: "middle"
      },
      "aria-label": `${value.toFixed(1)} of ${max}`,
      children: /* @__PURE__ */ jsx(
        "div",
        {
          style: {
            width: `${ratio * 100}%`,
            height: "100%",
            background: fill
          }
        }
      )
    }
  );
}
function ProgressCell({ value, max, format }) {
  return /* @__PURE__ */ jsxs("div", { style: { display: "flex", alignItems: "center", gap: 8, justifyContent: "flex-end" }, children: [
    /* @__PURE__ */ jsx("span", { style: {
      fontVariantNumeric: "tabular-nums",
      minWidth: 38,
      textAlign: "right",
      color: value === null ? "#71717a" : "#fafafa"
    }, children: fmtNumber(value, format) }),
    /* @__PURE__ */ jsx(ProgressBar, { value, max })
  ] });
}
function SortIndicator({ active, dir }) {
  if (!active) {
    return /* @__PURE__ */ jsx("span", { style: { color: "#52525b", marginLeft: 4 }, children: "\u2195" });
  }
  return /* @__PURE__ */ jsx("span", { style: { color: "#a1a1aa", marginLeft: 4 }, children: dir === "asc" ? "\u2191" : "\u2193" });
}
function NewslettersTable(props) {
  const config = props.config;
  const {
    query,
    title,
    engine = "postgres",
    columns = [],
    page_size = 50
  } = config;
  const [rows, setRows] = useState([]);
  const [error, setError] = useState(null);
  const [loaded, setLoaded] = useState(false);
  const [sortField, setSortField] = useState(null);
  const [sortDir, setSortDir] = useState("desc");
  const [page, setPage] = useState(0);
  useEffect(() => {
    let cancelled = false;
    if (!query) {
      setError("No query configured");
      setLoaded(true);
      return;
    }
    window.NousViz.widgets.apiFetch("/api/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql: query, engine })
    }).then(async (r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    }).then((data) => {
      if (cancelled) return;
      const dataRows = data?.rows ?? (Array.isArray(data) ? data : []);
      setRows(dataRows);
      setLoaded(true);
    }).catch((e) => {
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
      if (av === null || av === void 0) return 1;
      if (bv === null || bv === void 0) return -1;
      const an = asNumber(av);
      const bn = asNumber(bv);
      let cmp;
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
  function toggleSort(field) {
    if (sortField === field) {
      setSortDir((d) => d === "asc" ? "desc" : "asc");
    } else {
      setSortField(field);
      setSortDir("desc");
    }
    setPage(0);
  }
  if (!loaded) {
    return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4", children: [
      title && /* @__PURE__ */ jsx("div", { className: "text-sm font-medium mb-2", children: title }),
      /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground", children: "Loading\u2026" })
    ] });
  }
  if (error) {
    return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4", children: [
      title && /* @__PURE__ */ jsx("div", { className: "text-sm font-medium mb-2", children: title }),
      /* @__PURE__ */ jsxs("div", { className: "text-xs", style: { color: "#f87171" }, children: [
        "Query failed: ",
        error
      ] })
    ] });
  }
  if (rows.length === 0) {
    return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4", children: [
      title && /* @__PURE__ */ jsx("div", { className: "text-sm font-medium mb-2", children: title }),
      /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground", children: "No newsletters yet." })
    ] });
  }
  function alignFor(col) {
    if (col.align) return col.align;
    if (col.display === "progress_bar") return "right";
    if (col.display === "number") return "right";
    return "left";
  }
  function renderCell(row, col) {
    const raw = row[col.field];
    if (col.display === "progress_bar") {
      return /* @__PURE__ */ jsx(ProgressCell, { value: asNumber(raw), max: col.max ?? 100, format: col.format });
    }
    if (col.display === "number") {
      return /* @__PURE__ */ jsx("span", { style: { fontVariantNumeric: "tabular-nums" }, children: fmtNumber(asNumber(raw), col.format) });
    }
    return /* @__PURE__ */ jsx("span", { children: asString(raw) });
  }
  return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4 overflow-x-auto", children: [
    title && /* @__PURE__ */ jsxs("div", { className: "text-sm font-medium mb-3 text-foreground", style: { display: "flex", justifyContent: "space-between", alignItems: "baseline" }, children: [
      /* @__PURE__ */ jsx("span", { children: title }),
      /* @__PURE__ */ jsxs("span", { style: { fontSize: 11, color: "#71717a", fontWeight: 400 }, children: [
        sortedRows.length,
        " ",
        sortedRows.length === 1 ? "newsletter" : "newsletters"
      ] })
    ] }),
    /* @__PURE__ */ jsxs("table", { className: "text-xs border-collapse", style: { width: "100%" }, children: [
      /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsx("tr", { children: columns.map((col) => /* @__PURE__ */ jsxs(
        "th",
        {
          onClick: () => toggleSort(col.field),
          className: "px-2 py-2 text-muted-foreground font-medium border-b border-border whitespace-nowrap",
          style: {
            textAlign: alignFor(col),
            cursor: "pointer",
            userSelect: "none"
          },
          title: `Sort by ${col.label}`,
          children: [
            col.label,
            /* @__PURE__ */ jsx(SortIndicator, { active: sortField === col.field, dir: sortDir })
          ]
        },
        col.field
      )) }) }),
      /* @__PURE__ */ jsx("tbody", { children: pageRows.map((row, idx) => /* @__PURE__ */ jsx("tr", { className: "border-b border-border", children: columns.map((col) => /* @__PURE__ */ jsx(
        "td",
        {
          className: "px-2 py-1.5 whitespace-nowrap",
          style: { textAlign: alignFor(col) },
          children: renderCell(row, col)
        },
        col.field
      )) }, idx)) })
    ] }),
    totalPages > 1 && /* @__PURE__ */ jsxs("div", { style: {
      display: "flex",
      justifyContent: "space-between",
      alignItems: "center",
      marginTop: 12,
      fontSize: 11,
      color: "#a1a1aa"
    }, children: [
      /* @__PURE__ */ jsxs("span", { children: [
        "Showing ",
        page * page_size + 1,
        "-",
        Math.min((page + 1) * page_size, sortedRows.length),
        " of ",
        sortedRows.length
      ] }),
      /* @__PURE__ */ jsxs("div", { style: { display: "flex", gap: 6 }, children: [
        /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            onClick: () => setPage((p) => Math.max(0, p - 1)),
            disabled: page === 0,
            style: {
              padding: "2px 10px",
              fontSize: 11,
              border: "1px solid rgba(255,255,255,0.15)",
              background: "transparent",
              color: page === 0 ? "#52525b" : "#a1a1aa",
              cursor: page === 0 ? "default" : "pointer",
              borderRadius: 4
            },
            children: "Prev"
          }
        ),
        /* @__PURE__ */ jsxs("span", { style: { padding: "2px 6px" }, children: [
          page + 1,
          " / ",
          totalPages
        ] }),
        /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            onClick: () => setPage((p) => Math.min(totalPages - 1, p + 1)),
            disabled: page >= totalPages - 1,
            style: {
              padding: "2px 10px",
              fontSize: 11,
              border: "1px solid rgba(255,255,255,0.15)",
              background: "transparent",
              color: page >= totalPages - 1 ? "#52525b" : "#a1a1aa",
              cursor: page >= totalPages - 1 ? "default" : "pointer",
              borderRadius: 4
            },
            children: "Next"
          }
        )
      ] })
    ] })
  ] });
}
export {
  NewslettersTable as default
};
