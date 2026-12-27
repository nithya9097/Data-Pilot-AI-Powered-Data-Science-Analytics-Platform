import { useState, useEffect, useRef } from "react";
import {
  Undo2,
  Redo2,
  Sparkles,
  ArrowRight,
  History,
  Download,
} from "lucide-react";
import "./cleaning.css";

type Column = {
  name: string;
  type: string;
  numeric: boolean;
  missing: number;
  flags: number;
  distinct: number;
  low?: number;
  high?: number;
  extremes?: number[];
};
type Rule = {
  column: string;
  trim?: boolean;
  kind?: string;
  fill?: string;
  value?: string;
  invalid_to_null?: boolean;
  replacements?: Record<string, string>;
};
type Stats = {
  n: number;
  duplicates: number;
  missing: number;
  flags: number;
  score: number;
};
type Version = {
  id: string;
  parent: string | null;
  created: number;
  details?: { before: Stats; after: Stats; notes: string[] };
  recipe?: { rules: Rule[]; dedup: boolean };
};
type Profile = Stats & {
  sample: (string | null)[][];
  columns: Column[];
  tips: string[];
  approximate: boolean;
  history: Version[];
};
type Draft = { token: string; after: Profile; notes: string[] };
type Pair = {
  source: string;
  target: string;
  contexts: number;
  fromCount: number;
  toCount: number;
  score: number;
};
type Forest = {
  sample: number;
  eligible: number;
  flagged: number;
  names: string[];
  examples: { score: number; values: number[] }[];
};
type Props = {
  id: string;
  ai: boolean;
  api: (path: string, body?: object) => Promise<any>;
  choose: (id: string) => void;
  saved: (item: any) => void;
};

const statNames: [keyof Stats, string][] = [
  ["score", "Quality / 100"],
  ["n", "Rows"],
  ["missing", "Missing cells"],
  ["duplicates", "Extra copies"],
  ["flags", "IQR flags"],
];
const fmt = (v: number) =>
  v.toLocaleString("en-US", { maximumFractionDigits: 3 });
function StatsLine({ before, after }: { before: Stats; after?: Stats }) {
  return (
    <div className="p2stats">
      {statNames.map(([k, label]) => (
        <div key={k}>
          <span>{label}</span>
          <b>
            {fmt(before[k])}
            {after && (
              <>
                <ArrowRight />
                {fmt(after[k])}
              </>
            )}
          </b>
        </div>
      ))}
    </div>
  );
}
function Sample({ p, title }: { p: Profile; title: string }) {
  return (
    <details>
      <summary>{title} · up to 8 rows</summary>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {p.columns.map((c) => (
                <th key={c.name}>{c.name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {p.sample.map((row, i) => (
              <tr key={i}>
                {row.map((v, j) => (
                  <td key={j}>{v ?? "∅"}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
const kinds = {
  keep: "Keep type",
  text: "Text",
  integer: "Integer",
  number: "Decimal (double)",
  boolean: "Boolean",
  iso: "Date · Y-M-D",
  dmy: "Date · D-M-Y",
  mdy: "Date · M-D-Y",
};
const fills = {
  keep: "Leave missing",
  auto: "Auto",
  median: "Median",
  mean: "Mean",
  mode: "Most frequent",
  constant: "Constant",
};
export default function Cleaning({ id, ai, api, choose, saved }: Props) {
  const [p, set] = useState<Profile>(),
    [draft, review] = useState<Draft>(),
    [rules, edit] = useState<Rule[]>([]),
    [dedup, drop] = useState(false);
  const [message, fail] = useState(""),
    [busy, wait] = useState("Profiling…"),
    [advice, tips] = useState("");
  const [col, select] = useState(""),
    [threshold, cut] = useState(0.84),
    [matches, matched] = useState<{
      pairs: Pair[];
      truncated: boolean;
      compared: number;
    }>();
  const [nums, pick] = useState<string[]>([]),
    [forest, detect] = useState<Forest>();
  const route = "clean/" + id + "/";
  const anchor = useRef<HTMLDivElement>(null),
    pending = useRef(""),
    mounted = useRef(true);
  async function work(label: string, action: () => Promise<void>) {
    fail("");
    wait(label);
    try {
      await action();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait("");
    }
  }
  useEffect(() => {
    mounted.current = true;
    work("Profiling the saved version…", async () => {
      const info: Profile = await api(route + "profile");
      set(info);
      select(info.columns.find((c) => c.type === "VARCHAR")?.name || "");
      pick(
        info.columns
          .filter((c) => c.numeric && !/id$/i.test(c.name))
          .slice(0, 3)
          .map((c) => c.name),
      );
    });
    return () => {
      mounted.current = false;
      if (pending.current)
        api(route + "discard", { token: pending.current }).catch(() => {});
    };
  }, []);
  const rule = (name: string): Rule =>
    rules.find((r) => r.column === name) ?? { column: name };
  function update(name: string, patch: Partial<Rule>) {
    const next = { ...rule(name), ...patch };
    edit(
      [...rules.filter((r) => r.column !== name), next].filter(
        (r) =>
          r.trim ||
          (r.kind && r.kind !== "keep") ||
          (r.fill && r.fill !== "keep") ||
          Object.keys(r.replacements || {}).length,
      ),
    );
  }
  async function preview() {
    const result: Draft = await api(route + "preview", { rules, dedup });
    if (!mounted.current) {
      await api(route + "discard", { token: result.token });
      return;
    }
    pending.current = result.token;
    review(result);
    anchor.current?.scrollIntoView({ block: "start" });
  }
  async function discard() {
    const token = pending.current;
    pending.current = "";
    review(undefined);
    await api(route + "discard", { token });
  }
  async function save() {
    const item = await api(route + "save", { token: pending.current });
    pending.current = "";
    if (mounted.current) saved(item);
  }
  function download(kind: string) {
    work("Preparing download…", async () => {
      const { url } = await api(route + "download/" + kind, {});
      const a = document.createElement("a");
      a.href = url;
      a.download = "";
      a.click();
    });
  }
  if (!p)
    return (
      <section className="p2" role="status">
        {message || busy}
      </section>
    );
  const v = p.history.find((v) => v.id === id)!,
    children = p.history.filter((h) => h.parent === id),
    parent = v?.parent;
  const redo =
    children.find((c) => c.id === localStorage.getItem("dp-child-" + id)) ||
    children.at(-1);
  function move(to: string) {
    if (
      (draft || rules.length || dedup) &&
      !confirm("Leave this version and discard unsaved changes?")
    )
      return;
    if (parent === to) localStorage.setItem("dp-child-" + to, id);
    choose(to);
  }
  return (
    <div className="p2" ref={anchor}>
      <div className="row p2toolbar">
        <h2>{draft ? "Preview · before → after" : "Quality overview"}</h2>
        <div className="row">
          <button disabled={!parent || !!busy} onClick={() => move(parent!)}>
            <Undo2 />
            Undo
          </button>
          <button disabled={!redo || !!busy} onClick={() => move(redo!.id)}>
            <Redo2 />
            Redo
          </button>
          <select
            aria-label="Version history"
            disabled={!!busy}
            value={id}
            onChange={(e) => move(e.target.value)}
          >
            {p.history.map((h, i) => (
              <option key={h.id} value={h.id}>
                {i ? "Version " + (i + 1) : "Original"} · {h.id.slice(0, 6)}
              </option>
            ))}
          </select>
        </div>
      </div>
      <StatsLine before={p} after={draft?.after} />
      <p>
        Quality combines 70% completeness and 30% unique rows. Outliers are
        review flags only. Column distinct counts are estimates.
      </p>
      {(busy || message) && (
        <div className="p2alert" role="alert">
          {busy || message}
          <button onClick={() => fail("")} disabled={!!busy}>
            Dismiss
          </button>
        </div>
      )}
      {draft ? (
        <section>
          <div className="row">
            <h2>Review the cleaned copy</h2>
            <div className="row">
              <button
                disabled={!!busy}
                onClick={() => work("Discarding…", discard)}
              >
                Back to editing
              </button>
              <button
                disabled={!!busy}
                className="primary"
                onClick={() => work("Saving version…", save)}
              >
                Save as new version
              </button>
            </div>
          </div>
          <p>
            This preview expires after 20 minutes. Saving keeps the original and
            every earlier version.
          </p>
          <ul>
            {draft.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Type</th>
                  <th>Missing</th>
                  <th>IQR flags</th>
                </tr>
              </thead>
              <tbody>
                {draft.after.columns.map((f, i) => (
                  <tr key={i}>
                    <td>{f.name}</td>
                    <td>
                      {p.columns[i].type} → {f.type}
                    </td>
                    <td>
                      {p.columns[i].missing} → {f.missing}
                    </td>
                    <td>
                      {p.columns[i].flags} → {f.flags}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>Samples can appear in a different order after cleaning.</p>
          <Sample p={p} title="Before" />
          <Sample p={draft.after} title="After" />
        </section>
      ) : (
        <>
          <section className="p2tips">
            <div className="row">
              <h2>
                <Sparkles />
                Recommendations
              </h2>
              <button
                disabled={!ai || !!busy}
                onClick={() =>
                  window.confirm(
                    "Send column names, types, flags and aggregate counts to Groq once for cleaning advice? Provider terms and retention policies apply. Charges may apply.",
                  ) &&
                  work("Asking Groq…", async () =>
                    tips((await api(route + "advice", { consent: true })).text),
                  )
                }
              >
                Get AI advice
              </button>
            </div>
            <ul>
              {(p.tips.length
                ? p.tips
                : [
                    "No obvious issues found. Check the data against your business rules.",
                  ]
              ).map((t, i) => (
                <li key={i}>{t}</li>
              ))}
            </ul>
            <p>
              {ai
                ? "Optional AI advice sends column names, types and aggregate counts to Groq. Provider terms and retention policies apply. Charges may apply. Advice is read-only."
                : "Local checks are active. Set GROQ_API_KEY locally to enable optional AI advice."}
            </p>
            {advice && <div className="p2ai">{advice}</div>}
          </section>
          <fieldset disabled={!!busy}>
            <section>
              <div className="row">
                <h2>Cleaning recipe</h2>
                <button
                  onClick={() => {
                    edit([]);
                    drop(false);
                  }}
                >
                  Reset steps
                </button>
              </div>
              <label className="box">
                <input
                  type="checkbox"
                  checked={dedup}
                  onChange={(e) => drop(e.target.checked)}
                />
                Remove exact duplicate rows after replacements and type
                conversion, before filling blanks
              </label>
              <p>
                Auto uses the median for numbers and the most frequent value for
                other fields. Date conversions produce ISO dates. Invalid
                conversions block preview unless you allow nulls for that field.
              </p>
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Field</th>
                      <th>Missing</th>
                      <th>Distinct ≈</th>
                      <th>IQR flags</th>
                      <th>Convert to</th>
                      <th>Imputation</th>
                      <th>Trim</th>
                    </tr>
                  </thead>
                  <tbody>
                    {p.columns.map((c) => {
                      const r = rule(c.name),
                        props = (k: string) => ({
                          value: (k === "kind" ? r.kind : r.fill) || "keep",
                          "aria-label": c.name + " " + k,
                          onChange: (e: React.ChangeEvent<HTMLSelectElement>) =>
                            update(c.name, {
                              [k]: e.target.value,
                              invalid_to_null:
                                k === "kind" ? false : r.invalid_to_null,
                            }),
                        });
                      return (
                        <tr key={c.name}>
                          <td>
                            {c.name}
                            <small>{c.type}</small>
                            {r.replacements &&
                              Object.entries(r.replacements).map(([a, b]) => (
                                <small key={a}>
                                  {a} → {b}
                                </small>
                              ))}
                          </td>
                          <td>{fmt(c.missing)}</td>
                          <td>{fmt(c.distinct)}</td>
                          <td>
                            {c.numeric ? fmt(c.flags) : "—"}
                            {c.low != null && (
                              <small>
                                {fmt(c.low)} to {fmt(c.high!)}
                              </small>
                            )}
                            {c.extremes && (
                              <small>
                                Flagged {c.extremes.map(fmt).join(" … ")}
                              </small>
                            )}
                          </td>
                          <td>
                            <select {...props("kind")}>
                              {Object.entries(kinds).map(([v, t]) => (
                                <option key={v} value={v}>
                                  {t}
                                </option>
                              ))}
                            </select>
                            {r.kind &&
                              r.kind !== "keep" &&
                              r.kind !== "text" && (
                                <label className="box">
                                  <input
                                    type="checkbox"
                                    checked={!!r.invalid_to_null}
                                    onChange={(e) =>
                                      update(c.name, {
                                        invalid_to_null: e.target.checked,
                                      })
                                    }
                                  />
                                  Invalid → null
                                </label>
                              )}
                          </td>
                          <td>
                            <select {...props("fill")}>
                              {Object.entries(fills).map(([v, t]) => (
                                <option key={v} value={v}>
                                  {t}
                                </option>
                              ))}
                            </select>
                            {r.fill === "constant" && (
                              <input
                                type="text"
                                aria-label={c.name + " constant"}
                                maxLength={256}
                                placeholder="Fill value"
                                value={r.value || ""}
                                onChange={(e) =>
                                  update(c.name, { value: e.target.value })
                                }
                              />
                            )}
                          </td>
                          <td>
                            {c.type === "VARCHAR" ? (
                              <input
                                type="checkbox"
                                aria-label={c.name + " trim"}
                                checked={!!r.trim}
                                onChange={(e) =>
                                  update(c.name, { trim: e.target.checked })
                                }
                              />
                            ) : (
                              "—"
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <p>
                {p.approximate ? "Approximate" : "Exact"} quartiles · the range
                under each flag count uses 1.5 × IQR. Extreme values stay in the
                data.
              </p>
              <Sample p={p} title="Saved sample" />
            </section>
            <section>
              <h2>Fuzzy duplicate review</h2>
              <p>
                Matching patterns count groups with identical values in every
                other field within up to 5,000 rows. Review the label and the
                other fields before merging.
              </p>
              <p>
                Compare up to 250 frequent text labels, 2–80 characters long.
                Check a pair to replace the left value everywhere. No rows are
                deleted by this step.
              </p>
              {col ? (
                <>
                  <div className="controls">
                    <label>
                      Text field
                      <select
                        aria-label="Fuzzy field"
                        value={col}
                        onChange={(e) => {
                          select(e.target.value);
                          matched(undefined);
                        }}
                      >
                        {p.columns
                          .filter((c) => c.type === "VARCHAR")
                          .map((c) => (
                            <option key={c.name}>{c.name}</option>
                          ))}
                      </select>
                    </label>
                    <label>
                      Similarity ≥ {Math.round(threshold * 100)}%
                      <input
                        type="range"
                        min=".6"
                        max="1"
                        step=".01"
                        value={threshold}
                        onChange={(e) => {
                          cut(+e.target.value);
                          matched(undefined);
                        }}
                      />
                    </label>
                    <button
                      onClick={() =>
                        work("Comparing text…", async () =>
                          matched(
                            await api(route + "fuzzy", {
                              column: col,
                              threshold,
                            }),
                          ),
                        )
                      }
                    >
                      Find similar values
                    </button>
                  </div>
                  {matches && (
                    <>
                      <p>
                        Compared {matches.compared} labels ·{" "}
                        {matches.pairs.length} suggestions{" "}
                        {matches.truncated ? "(limited results)" : ""}
                      </p>
                      {matches.pairs.map((x, i) => {
                        const reps = new Map(
                          Object.entries(rule(col).replacements || {}),
                        );
                        return (
                          <label className="box" key={i}>
                            <input
                              type="checkbox"
                              checked={reps.get(x.source) === x.target}
                              onChange={(e) => {
                                if (e.target.checked)
                                  reps.set(x.source, x.target);
                                else reps.delete(x.source);
                                update(col, {
                                  replacements: Object.fromEntries(reps),
                                });
                              }}
                            />
                            {JSON.stringify(x.source)} ({x.fromCount}) →{" "}
                            {JSON.stringify(x.target)} ({x.toCount}) ·{" "}
                            {Math.round(x.score * 100)}% · {x.contexts} matching
                            row patterns
                          </label>
                        );
                      })}
                    </>
                  )}
                </>
              ) : (
                <p>No text columns available.</p>
              )}
            </section>
            <section>
              <h2>Isolation Forest</h2>
              <p>
                Choose up to eight numeric fields. The model checks up to 5,000
                complete rows for unusual combinations and keeps every row.
              </p>
              <div className="p2checks">
                {p.columns
                  .filter((c) => c.numeric)
                  .map((c) => (
                    <label className="box" key={c.name}>
                      <input
                        type="checkbox"
                        checked={nums.includes(c.name)}
                        disabled={!nums.includes(c.name) && nums.length >= 8}
                        onChange={(e) => {
                          pick(
                            e.target.checked
                              ? [...nums, c.name]
                              : nums.filter((n) => n !== c.name),
                          );
                          detect(undefined);
                        }}
                      />
                      {c.name}
                    </label>
                  ))}
              </div>
              <button
                disabled={!nums.length}
                onClick={() =>
                  work("Checking for anomalies…", async () =>
                    detect(await api(route + "forest", { columns: nums })),
                  )
                }
              >
                Run Isolation Forest
              </button>
              {forest && (
                <>
                  <p>
                    {forest.flagged} flagged in {fmt(forest.sample)} sampled
                    rows out of {fmt(forest.eligible)} eligible rows. Most
                    unusual first, up to 12.
                  </p>
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          {forest.names.map((n) => (
                            <th key={n}>{n}</th>
                          ))}
                          <th>Decision score</th>
                        </tr>
                      </thead>
                      <tbody>
                        {forest.examples.map((x, i) => (
                          <tr key={i}>
                            {x.values.map((v, j) => (
                              <td key={j}>{fmt(v)}</td>
                            ))}
                            <td>{x.score}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </section>
          </fieldset>
          <div className="row p2action">
            <strong>
              {rules.length} field rules{dedup ? " + remove copies" : ""}
            </strong>
            <button
              className="primary"
              disabled={!!busy || (!rules.length && !dedup)}
              onClick={() => work("Preparing the comparison…", preview)}
            >
              Preview changes <ArrowRight />
            </button>
          </div>
        </>
      )}
      <section>
        <div className="row">
          <h2>
            <History />
            Saved version
          </h2>
          <div className="row">
            {(["csv", "parquet", "python"] as const).map((k) => (
              <button
                key={k}
                disabled={!!busy || (!parent && k === "python")}
                onClick={() => download(k)}
              >
                <Download />
                {k === "python" ? "Python recipe" : k.toUpperCase()}
              </button>
            ))}
          </div>
        </div>
        <p>
          Exports use the selected saved version. Run the Python recipe on the
          original Parquet export. Use Parquet for exact values and types.
        </p>
        {v?.details && (
          <details>
            <summary>
              Saved comparison and recipe ·{" "}
              {new Date(v.created * 1000).toLocaleString()}
            </summary>
            <StatsLine before={v.details.before} after={v.details.after} />
            <p>Parent {v.parent?.slice(0, 6)}</p>
            <pre>{JSON.stringify(v.recipe, null, 2)}</pre>
          </details>
        )}
      </section>
    </div>
  );
}
