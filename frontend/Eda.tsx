import { useEffect, useState } from "react";
import {
  Sparkles,
  Download,
  ChartNoAxesCombined,
  Lightbulb,
} from "lucide-react";
import "./eda.css";

type Count = [string, number];
type Stats = {
  min: number;
  q1: number;
  median: number;
  q3: number;
  max: number;
  mean: number;
  std: number | null;
  outliers: number;
};
type Field = {
  name: string;
  type: string;
  kind: "numeric" | "date" | "category";
  missing: number;
  used: number;
  distinct: number;
  identifier: boolean;
  stats?: Stats;
  bins?: [number, number, number][];
  top?: Count[];
  other?: number;
  periods?: Count[];
  unit?: string;
  dateOmitted?: number;
};
type Pair = { a: number; b: number; n: number; r: number | null };
type Plan = {
  chart: "missing" | "histogram" | "timeline" | "categories" | "scatter";
  field?: number;
  second?: number;
};
type Report = {
  fields: Field[];
  rows: number;
  analyzed: number;
  missing: number;
  axes: number[];
  pairs: Pair[];
  insights: string[];
  pages: number;
  page: number;
  aiInput: unknown;
  suggestions: Plan[];
  limits: {
    rows: number;
    width: number;
    axes: number;
    dots: number;
    top: number;
    seed: number;
  };
};
type Api = (path: string, body?: object) => Promise<any>;
const fmt = (x?: number | null) =>
  x == null ? "—" : x.toLocaleString("en-US", { maximumSignificantDigits: 8 });
const short = (v: number) =>
  Math.abs(v) >= 1e6 || (v !== 0 && Math.abs(v) < 0.001)
    ? v.toExponential(2)
    : v.toLocaleString("en-US", { maximumSignificantDigits: 4 });
const labels = {
  missing: "Missing cells",
  histogram: "Distribution",
  categories: "Category counts",
  timeline: "Rows over time",
  scatter: "Scatter plot",
};
function Bars({ values, base }: { values: Count[]; base: number }) {
  return (
    <div className="eda-bars">
      {values.map(([k, n], i) => (
        <div key={i}>
          <span title={k}>{k}</span>
          <div>
            <div style={{ width: (base ? (100 * n) / base : 0) + "%" }} />
          </div>
          <strong>{fmt(n)}</strong>
        </div>
      ))}
    </div>
  );
}
function Histogram({ f }: { f: Field }) {
  const bins = f.bins || [],
    s = f.stats;
  if (!s || !bins.length)
    return (
      <p>
        {s
          ? "One value across usable rows. A histogram would have just one bar."
          : "No valid numbers."}
      </p>
    );
  const max = Math.max(...bins.map((b) => b[2])),
    w = 510 / bins.length;
  const scale = Math.max(Math.abs(s.min), Math.abs(s.max)) || 1;
  const x = (v: number) =>
    55 + ((v / scale - s.min / scale) * 510) / (s.max / scale - s.min / scale);
  return (
    <>
      <svg
        viewBox="0 0 620 278"
        role="img"
        aria-label={"Histogram and five-number summary for " + f.name}
      >
        {[0, 0.5, 1].map((v) => (
          <g key={v}>
            <path d={"M55 " + (190 - 162 * v) + "h510"} className="grid" />
            <text x="47" y={195 - 162 * v} textAnchor="end">
              {fmt(max * v)}
            </text>
          </g>
        ))}
        {bins.map(([l, r, n], i) => (
          <rect
            key={i}
            x={56 + i * w}
            y={190 - (162 * n) / max}
            width={w - 2}
            height={(162 * n) / max}
            rx="3"
            fill="#7354da"
          >
            <title>
              {fmt(l)} to {fmt(r)} · {fmt(n)} rows
            </title>
          </rect>
        ))}
        <path
          d="M55 222H565M55 216v12M565 216v12"
          stroke="#107469"
          strokeWidth="2"
        />
        <rect
          x={x(s.q1)}
          y="210"
          width={Math.max(1, x(s.q3) - x(s.q1))}
          height="24"
          fill="#acf0dd"
          stroke="#107469"
        />
        <path
          d={"M" + x(s.median) + " 207v30"}
          stroke="#107469"
          strokeWidth="3"
        >
          <title>Median {fmt(s.median)}</title>
        </path>
        {[s.min, s.min / 2 + s.max / 2, s.max].map((n, i) => (
          <text key={i} x={55 + i * 255} y="259" textAnchor="middle">
            {short(n)}
          </text>
        ))}
      </svg>
      <p>
        Bar height counts rows. The line spans the minimum to maximum. The box
        covers the middle 50%, with the median marked.
      </p>
      <details>
        <summary>Bin counts</summary>
        {bins.map(([l, r, n], i) => (
          <p key={i}>
            [{fmt(l)}, {fmt(r)}
            {i === bins.length - 1 ? "]" : ")"} · {fmt(n)}
          </p>
        ))}
      </details>
    </>
  );
}
function Trend({ f }: { f: Field }) {
  const v = f.periods || [];
  if (v.length < 2)
    return <p>At least two date periods are needed to show a trend.</p>;
  const max = Math.max(...v.map((p) => p[1])),
    width = 510 / v.length;
  return (
    <>
      <svg
        viewBox="0 0 620 242"
        role="img"
        aria-label={"Row counts by " + f.unit}
      >
        {[0, 0.5, 1].map((r) => (
          <g key={r}>
            <path className="grid" d={"M55 " + (198 - 170 * r) + "H565"} />
            <text x="46" y={202 - 170 * r} textAnchor="end">
              {fmt(max * r)}
            </text>
          </g>
        ))}
        {v.map(([k, n], i) => (
          <rect
            key={k}
            x={56 + i * width}
            y={198 - (170 * n) / max}
            width={width - 2}
            height={(170 * n) / max}
            fill="#14877e"
            rx="2"
          >
            <title>
              {k} · {fmt(n)} rows
            </title>
          </rect>
        ))}
        <text x="55" y="224">
          {v[0][0]}
        </text>
        <text x="565" y="224" textAnchor="end">
          {v.at(-1)?.[0]}
        </text>
      </svg>
      <p>
        Row counts by {f.unit}. Empty intervals have zero observations in this
        analysis. Partial periods can affect comparisons.
      </p>
      <details>
        <summary>Period counts</summary>
        {v.map(([k, n]) => (
          <p key={k}>
            {k} · {fmt(n)}
          </p>
        ))}
      </details>
    </>
  );
}
function FieldView({ f }: { f: Field }) {
  if (!f.used)
    return <p>No usable values for this field in the analysis rows.</p>;
  if (f.kind === "numeric") return <Histogram f={f} />;
  if (f.kind === "date") return <Trend f={f} />;
  if (f.distinct === f.used && f.used > 10)
    return (
      <p>
        Each usable label occurs once. There is no frequency ranking to show.
      </p>
    );
  return (
    <>
      <Bars values={f.top || []} base={f.top?.[0]?.[1] || 1} />
      <p>
        Up to ten frequent labels by count. {fmt(f.other)} rows fall outside
        these labels. Text longer than 96 characters is excluded from label
        analysis.
      </p>
    </>
  );
}
function Scatter({
  api,
  route,
  a,
  b,
  p,
}: {
  api: Api;
  route: string;
  a: number;
  b: number;
  p: Report;
}) {
  const [data, set] = useState<{
      points: [number, number][];
      paired: number;
    }>(),
    [error, fail] = useState("");
  useEffect(() => {
    let ok = true;
    api(route + "/points?page=" + p.page + "&a=" + a + "&b=" + b)
      .then((v) => {
        if (ok) set(v);
      })
      .catch((e) => {
        if (ok) fail(e.message);
      });
    return () => {
      ok = false;
    };
  }, [route, a, b, p.page]);
  if (!data) return <p>{error || "Loading points…"}</p>;
  const pair = p.pairs.find(
    (v) => (v.a === a && v.b === b) || (v.a === b && v.b === a),
  );
  if (pair?.r == null)
    return (
      <p>
        No Pearson coefficient. This pair needs at least three complete rows
        with variation on both axes.
      </p>
    );
  const sx = p.fields[a].stats!,
    sy = p.fields[b].stats!;
  const pos = (v: number, s: Stats) => {
    const m = Math.max(Math.abs(s.min), Math.abs(s.max)) || 1;
    return (v / m - s.min / m) / (s.max / m - s.min / m);
  };
  return (
    <>
      <p>Vertical axis · {p.fields[b].name}</p>
      <svg
        role="img"
        aria-label={
          "Scatter plot of " + p.fields[b].name + " against " + p.fields[a].name
        }
        viewBox="0 0 620 280"
      >
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <path className="grid" d={"M90 " + (242 - t * 213) + "H566"} />
            <text x="81" y={247 - t * 213} textAnchor="end">
              {short(sy.min * (1 - t) + sy.max * t)}
            </text>
            <text x={90 + t * 476} y="266" textAnchor="middle">
              {short(sx.min * (1 - t) + sx.max * t)}
            </text>
          </g>
        ))}
        {data.points.map(([x, y], i) => (
          <circle
            key={i}
            r="3.6"
            fill="#6742d3"
            fillOpacity=".45"
            cx={90 + pos(x, sx) * 476}
            cy={242 - pos(y, sy) * 213}
          >
            <title>
              {fmt(x)} · {fmt(y)}
            </title>
          </circle>
        ))}
      </svg>
      <p>Horizontal axis · {p.fields[a].name}</p>
      <p>
        r = {pair.r.toFixed(3)} across {fmt(data.paired)} complete pairs. Plot
        shows {fmt(data.points.length)} points, capped at {p.limits.dots} with
        seed {p.limits.seed}.
      </p>
    </>
  );
}
function Heat({ p, show }: { p: Report; show: (v: Plan) => void }) {
  const axes = p.axes;
  if (axes.length < 2)
    return (
      <p>
        Two varying numeric fields are needed. ID-like names and constant
        columns are excluded.
      </p>
    );
  return (
    <>
      <div className="scroll">
        <table className="matrix">
          <thead>
            <tr>
              <th>Pearson r</th>
              {axes.map((i) => (
                <th key={i}>{p.fields[i].name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {axes.map((i) => (
              <tr key={i}>
                <th>{p.fields[i].name}</th>
                {axes.map((j) => {
                  const pair = p.pairs.find(
                      (v) => v.a === Math.min(i, j) && v.b === Math.max(i, j),
                    ),
                    r = pair?.r;
                  return (
                    <td key={j}>
                      {i === j ? (
                        "•"
                      ) : r == null ? (
                        "—"
                      ) : (
                        <button
                          title={
                            p.fields[i].name +
                            " × " +
                            p.fields[j].name +
                            " · " +
                            pair?.n +
                            " pairs"
                          }
                          style={{
                            background:
                              r >= 0
                                ? "rgba(32,175,152," + Math.abs(r) * 0.58 + ")"
                                : "rgba(240,132,75," + Math.abs(r) * 0.6 + ")",
                          }}
                          onClick={() =>
                            show({ chart: "scatter", field: i, second: j })
                          }
                        >
                          {r.toFixed(2)}
                        </button>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Select a coefficient to plot it. Teal is positive, orange negative. A
        dash means fewer than three complete pairs or no variation. Uses the
        first {p.limits.axes} varying non-ID numeric fields on this page.
      </p>
    </>
  );
}
function kind(f: Field): Plan["chart"] {
  return f.kind === "date"
    ? "timeline"
    : f.kind === "numeric"
      ? "histogram"
      : "categories";
}
function Dashboard({
  p,
  id,
  api,
  ai,
}: {
  p: Report;
  id: string;
  api: Api;
  ai: boolean;
}) {
  const initial =
    p.suggestions.find((x) => x.chart === "histogram") || p.suggestions[0];
  const [plan, choose] = useState<Plan>(initial),
    [why, explain] = useState(""),
    [consent, accept] = useState(false),
    [loading, wait] = useState(false);
  const path = "eda/" + id,
    fields = p.fields,
    active = plan.field == null ? null : fields[plan.field],
    s = active?.stats;
  function show(next: Plan) {
    choose(next);
    document.getElementById("eda-figure")?.scrollIntoView({ block: "start" });
  }
  function title(v: Plan) {
    return (
      labels[v.chart] +
      (v.field != null ? " · " + fields[v.field].name : "") +
      (v.second != null ? " × " + fields[v.second].name : "")
    );
  }
  function download() {
    const blob = new Blob([JSON.stringify(p, null, 2)], {
      type: "application/json",
    });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "eda-" + id.slice(0, 8) + "-page-" + (p.page + 1) + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  async function recommend() {
    if (!consent) return;
    wait(true);
    accept(false);
    explain("");
    try {
      const v = await api(path + "/suggest", { consent: true, page: p.page });
      explain("AI suggestion · " + title(v.chart) + " — " + v.why);
      show(v.chart);
    } catch (e: any) {
      explain(e.message);
    } finally {
      wait(false);
    }
  }
  const misses = fields
    .map((f, i) => ({ i, n: f.missing }))
    .filter((f) => f.n > 0)
    .sort((a, b) => b.n - a.n);
  const sample = p.analyzed < p.rows;
  return (
    <>
      <div className="row">
        <h2>
          <ChartNoAxesCombined />
          Exploratory analysis
        </h2>
        <button onClick={download}>
          <Download />
          Save page JSON
        </button>
      </div>
      <div className="edaStats">
        {[
          ["Saved rows", p.rows],
          ["Analysis rows", p.analyzed],
          ["Fields on page", fields.length],
          ["Missing cells · page", p.missing],
        ].map(([k, v]) => (
          <div key={k}>
            <span>{k}</span>
            <strong>{fmt(v as number)}</strong>
          </div>
        ))}
      </div>
      <div className="scope">
        <strong>{sample ? "Seeded sample" : "All rows included"}</strong> ·{" "}
        {fmt(p.analyzed)} of {fmt(p.rows)} rows for summaries and plots. Missing
        counts use all saved rows.{" "}
        {sample
          ? "Uniform sample without replacement, seed " + p.limits.seed + ". "
          : ""}
        Limit {fmt(p.limits.rows)} rows and {p.limits.width} fields per page.
      </div>
      <section className="edaInsights">
        <h2>
          <Lightbulb />
          Local findings
        </h2>
        <ul>
          {p.insights.map((v, i) => (
            <li key={i}>{v}</li>
          ))}
        </ul>
      </section>
      {p.rows > 0 && (
        <>
          <div className="edaGrid" id="eda-figure">
            <section>
              <div className="row">
                <h2>{title(plan)}</h2>
                <select
                  aria-label="Chart selection"
                  value={
                    plan.chart === "scatter" ? "pair" : (plan.field ?? "miss")
                  }
                  onChange={(e) => {
                    const v = e.target.value;
                    choose(
                      v === "miss"
                        ? { chart: "missing" }
                        : { chart: kind(fields[+v]), field: +v },
                    );
                  }}
                >
                  {plan.chart === "scatter" && (
                    <option value="pair">Selected pair</option>
                  )}
                  <option value="miss">Missing cells</option>
                  {fields.map((f, i) => (
                    <option key={i} value={i}>
                      {f.name}
                    </option>
                  ))}
                </select>
              </div>
              {plan.chart === "scatter" ? (
                <Scatter
                  api={api}
                  route={path}
                  a={plan.field!}
                  b={plan.second!}
                  p={p}
                  key={plan.field + "-" + plan.second}
                />
              ) : active ? (
                <>
                  <p>
                    {fmt(active.used)} usable values · {fmt(active.distinct)}{" "}
                    distinct · {active.type}
                  </p>
                  <FieldView f={active} />
                </>
              ) : misses.length ? (
                <>
                  <Bars
                    base={p.rows}
                    values={misses.map((v) => [fields[v.i].name, v.n])}
                  />
                  <p>
                    Counts of missing cells by field. Full tracks represent
                    every saved row.
                  </p>
                </>
              ) : (
                <p>No missing cells on this page.</p>
              )}
            </section>
            <section>
              <h2>Suggested views</h2>
              <p>Choose a local chart or select a field in the table.</p>
              <div className="choices">
                {p.suggestions.map((v, i) => (
                  <button
                    key={i}
                    aria-pressed={title(v) === title(plan)}
                    onClick={() => choose(v)}
                  >
                    {title(v)}
                  </button>
                ))}
              </div>
              {s && plan.chart === "histogram" && (
                <dl>
                  {(
                    [
                      ["Mean", s.mean],
                      ["Median", s.median],
                      ["Sample SD", s.std],
                      ["IQR flags", s.outliers],
                    ] as const
                  ).map(([k, v]) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>{fmt(v)}</dd>
                    </div>
                  ))}
                </dl>
              )}
            </section>
          </div>
          <section>
            <h2>Relationships</h2>
            <Heat p={p} show={show} />
          </section>
          <section>
            <h2>Field summary</h2>
            <p>
              Missing counts cover every saved row. Other statistics use the
              analysis rows. Numeric values use double precision. SD uses n − 1.
              IQR flags fall outside the 1.5 × IQR fences.
            </p>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {[
                      "Field",
                      "Type",
                      "Missing",
                      "Used",
                      "Distinct",
                      "Mean",
                      "SD",
                      "Min",
                      "Q1",
                      "Median",
                      "Q3",
                      "Max",
                      "IQR flags",
                    ].map((k) => (
                      <th key={k}>{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {fields.map((f, i) => (
                    <tr key={i}>
                      <td>
                        <button
                          onClick={() => show({ chart: kind(f), field: i })}
                        >
                          {f.name}
                        </button>
                      </td>
                      <td>
                        {f.type}
                        {f.identifier ? " · ID-like" : ""}
                      </td>
                      {[
                        f.missing,
                        f.used,
                        f.distinct,
                        f.stats?.mean,
                        f.stats?.std,
                        f.stats?.min,
                        f.stats?.q1,
                        f.stats?.median,
                        f.stats?.q3,
                        f.stats?.max,
                        f.stats?.outliers,
                      ].map((n, j) => (
                        <td key={j}>{fmt(n)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Long labels over 96 characters and dates outside years 0001–9999
              are omitted from their charts. Text with mixed values stays
              categorical.
            </p>
          </section>
          <section>
            <details>
              <summary>
                <Sparkles /> Optional Groq chart selection
              </summary>
              <p>
                Provider terms and retention policies apply. This sends the following aggregate data to Groq with
                chart-selection instructions. It includes row counts, field
                types and counts, chart indices and the strongest absolute
                correlation. No field names, labels, file paths or rows are
                included. Charges may apply. Local charts work without it.
              </p>
              <pre>{JSON.stringify(p.aiInput, null, 2)}</pre>
              {ai ? (
                <>
                  <label>
                    <input
                      type="checkbox"
                      checked={consent}
                      disabled={loading}
                      onChange={(e) => accept(e.target.checked)}
                    />{" "}
                    Allow this one request to Groq
                  </label>
                  <button
                    className="primary"
                    disabled={!consent || loading}
                    onClick={recommend}
                  >
                    {loading
                      ? "Requesting…"
                      : "Send summary and select a chart"}
                  </button>
                </>
              ) : (
                <p>
                  No key configured. Set GROQ_API_KEY in your local backend
                  environment only if you want this option.
                </p>
              )}
            </details>
            {why && <p role="status">{why}</p>}
          </section>
        </>
      )}
    </>
  );
}
export default function Eda({
  id,
  api,
  ai,
}: {
  id: string;
  api: Api;
  ai: boolean;
}) {
  const [p, set] = useState<Report>(),
    [page, go] = useState(0),
    [error, fail] = useState(""),
    [retry, refresh] = useState(0);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  async function downloadReport(format: "pdf" | "xlsx") {
    setExporting(true);
    setExportError("");
    try {
      const response = await fetch(
        "/api/reports/" + encodeURIComponent(id) + "/" + format + "?page=" + page,
        { headers: { "X-DataPilot": "local" } },
      );
      if (!response.ok) throw new Error("Report download failed");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await response.blob());
      a.download = "eda-page-" + (page + 1) + "." + format;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    } catch {
      setExportError("Report download failed. Please retry.");
    } finally {
      setExporting(false);
    }
  }

  useEffect(() => {
    let live = true;
    set(undefined);
    fail("");
    api("eda/" + id + "?page=" + page)
      .then((data) => {
        if (live) set(data);
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [id, page, retry]);
  return (
    <div className="eda">
      {error ? (
        <aside role="alert">
          {error}
          <button onClick={() => refresh(retry + 1)}>Retry</button>
        </aside>
      ) : !p ? (
        <section role="status">Analyzing this saved version locally…</section>
      ) : (
        <>
          <div className="row">
            <span>Export current field page (sampled)</span>
            <button type="button" disabled={exporting} onClick={() => downloadReport("pdf")}>Download PDF</button>
            <button type="button" disabled={exporting} onClick={() => downloadReport("xlsx")}>Download Excel</button>
          </div>
          {exporting && <p role="status">Preparing report...</p>}
          {exportError && <p role="alert">{exportError}</p>}
          {p.pages > 1 && (
            <div className="row">
              <button disabled={!page} onClick={() => go(page - 1)}>
                Previous fields
              </button>
              Field page {page + 1} of {p.pages}
              <button
                disabled={page + 1 === p.pages}
                onClick={() => go(page + 1)}
              >
                Next fields
              </button>
            </div>
          )}
          <Dashboard p={p} id={id} api={api} ai={ai} key={p.page} />
        </>
      )}
    </div>
  );
}
