import { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Send,
  Database,
  Upload,
  Radio,
  ArrowUpRight,
  Sparkles,
  Trash2,
  HardDrive,
  Table2,
  Columns3,
  Bike,
  MapPin,
  RefreshCw,
} from "lucide-react";
import "./style.css";
import Cleaning from "./Cleaning";
import Eda from "./Eda";

type Dataset = {
  id: string;
  name: string;
  nrows: number;
  size: number;
  fields: { name: string; type: string; numeric: boolean }[];
};
type Point = [string, number | null];
type Answer = {
  op: string;
  metric: string;
  group: string;
  total: number | null;
  points: Point[];
};
type Status = { catalog: string; ai: boolean; redis: string };
type Live = {
  updated: number;
  stations: number;
  bikes: number;
  empty: number;
  points: Point[];
};
async function api(
  path: string,
  body?: object,
  method = body ? "POST" : "GET",
) {
  const r = await fetch("/api/" + path, {
    method,
    headers: {
      "X-DataPilot": "local",
      "Content-Type":
        body instanceof File ? "application/octet-stream" : "application/json",
    },
    body: body instanceof File ? body : JSON.stringify(body),
  });
  const data = await r.json().catch(() => null);
  if (!r.ok)
    throw Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Request failed. Check the server terminal.",
    );
  return data;
}
function fmt(n: number | null) {
  return n == null
    ? "—"
    : n.toLocaleString("en-US", { maximumFractionDigits: 3 });
}
function Bars({ points }: { points: Point[] }) {
  const peak = Math.max(0.00001, ...points.map(([, v]) => Math.abs(v ?? 0)));
  return (
    <div>
      {points.map(([k, v], i) => (
        <div className="bar" key={i}>
          <span title={k}>{k}</span>
          <div className="track">
            <div
              style={{
                width: (100 * Math.abs(v ?? 0)) / peak + "%",
                background: (v ?? 0) < 0 ? "#e16b73" : undefined,
              }}
            />
          </div>
          <strong>{fmt(v)}</strong>
        </div>
      ))}
    </div>
  );
}
function LiveView() {
  const [s, set] = useState<Live>(),
    [error, fail] = useState(""),
    [refresh, again] = useState(0),
    [loading, wait] = useState(true);
  useEffect(() => {
    let ok = true,
      t: number;
    async function update() {
      wait(true);
      try {
        const snapshot = await api("live");
        if (ok) {
          set(snapshot);
          fail("");
        }
      } catch (e: any) {
        if (ok) fail(e.message);
      } finally {
        if (ok) {
          wait(false);
          t = window.setTimeout(update, 61000);
        }
      }
    }
    update();
    return () => {
      ok = false;
      clearTimeout(t);
    };
  }, [refresh]);
  return (
    <>
      <div className="row">
        <h1>New York · Citi Bike</h1>
        <button disabled={loading} onClick={() => again(refresh + 1)}>
          <RefreshCw />
          {loading ? "Checking feed…" : "Refresh"}
        </button>
      </div>
      <p>
        Public station availability · checks about once a minute while open.
        Source time shown in your time zone.
      </p>
      {error && (
        <aside>
          {error} {s ? "Displaying the last available snapshot." : ""}
        </aside>
      )}
      {s && (
        <>
          <div className="stats">
            <section>
              <MapPin />
              Renting stations<b>{fmt(s.stations)}</b>
            </section>
            <section>
              <Bike />
              Bikes available<b>{fmt(s.bikes)}</b>
            </section>
            <section>
              <Radio />
              Empty stations<b>{fmt(s.empty)}</b>
            </section>
          </div>
          <section>
            <h2>Stations with the most bikes</h2>
            <p>
              {Date.now() / 1000 - s.updated > 300 ? "Stale snapshot · " : ""}
              {new Date(s.updated * 1000).toLocaleString()}
            </p>
            <Bars points={s.points} />
          </section>
        </>
      )}
      <p>
        <a
          href="https://citibikenyc.com/system-data"
          target="_blank"
          rel="noreferrer"
        >
          Source · Citi Bike GBFS ↗
        </a>
      </p>
    </>
  );
}
function Analysis({ d, ai }: { d: Dataset; ai: boolean }) {
  const nums = d.fields.filter((c) => c.numeric).map((c) => c.name),
    names = d.fields.map((c) => c.name);
  const [op, setOp] = useState(nums.length ? "sum" : "count"),
    [metric, setMetric] = useState(
      nums.find((n) => n.toLowerCase() === "sales") || nums[0] || "",
    ),
    [group, setGroup] = useState(
      names.find((n) => n.toLowerCase() === "region") ||
        d.fields.find((c) => !c.numeric)?.name ||
        "",
    );
  const [res, setRes] = useState<Answer>(),
    [preview, show] = useState<(string | null)[][]>([]),
    [q, question] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  async function query(ask = false) {
    wait(true);
    fail("");
    setRes(undefined);
    try {
      const result = await api(
        (ask ? "ai/" : "summary/") + d.id,
        ask ? { text: q } : { op, metric: op === "count" ? "" : metric, group },
      );
      if (ask) {
        setOp(result.op);
        setGroup(result.group);
        if (result.metric) setMetric(result.metric);
      }
      setRes(result);
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    query();
    api("preview/" + d.id)
      .then(show)
      .catch((e) => fail(e.message));
  }, []);
  return (
    <>
      <div className="stats">
        <section>
          <Table2 />
          Rows<b>{fmt(d.nrows)}</b>
        </section>
        <section>
          <Columns3 />
          Columns<b>{d.fields.length}</b>
        </section>
        <section>
          <HardDrive />
          Parquet size<b>{fmt(d.size / 1048576)} MiB</b>
        </section>
      </div>
      <div className="split">
        <section>
          <h2>Explore the dataset</h2>
          <div className="controls">
            <label>
              Operation
              <select value={op} onChange={(e) => setOp(e.target.value)}>
                {(nums.length
                  ? ["sum", "mean", "min", "max", "count"]
                  : ["count"]
                ).map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            {op !== "count" && (
              <label>
                Measure
                <select
                  value={metric}
                  onChange={(e) => setMetric(e.target.value)}
                >
                  {nums.map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </label>
            )}
            <label>
              Group by
              <select value={group} onChange={(e) => setGroup(e.target.value)}>
                <option value="">All rows</option>
                {names.map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <button disabled={busy} onClick={() => query()}>
              Run
            </button>
          </div>
          {error && <aside>{error}</aside>}
          {busy && <p>Calculating…</p>}
          {res && (
            <>
              <p>
                Overall {res.op} {res.metric} · all rows
              </p>
              <b>{fmt(res.total)}</b>
              {res.group && (
                <>
                  <p>
                    Top {res.points.length} by {res.group} · bars show magnitude
                  </p>
                  <Bars points={res.points} />
                </>
              )}
            </>
          )}
        </section>
        <section className="ask">
          <h2>
            <Sparkles /> Ask DataPilot
          </h2>
          <p>
            Ask for one calculation across all rows. Filters and forecasts are
            unavailable here.
          </p>
          <textarea
            maxLength={400}
            value={q}
            onChange={(e) => question(e.target.value)}
            placeholder="What are total sales by region?"
          />
          <button
            className="primary"
            disabled={!ai || busy || q.trim().length < 2}
            onClick={() => query(true)}
          >
            <Send />
            Ask OpenAI
          </button>
          <p>
            {ai
              ? "Sends your question and column names and types to OpenAI. API charges may apply. Verify the selected operation."
              : "Optional · Set OPENAI_API_KEY in .env and restart to enable. Local calculations work without a key."}
          </p>
        </section>
      </div>
      <section>
        <h2>Data preview</h2>
        <p>Up to 10 sample rows · inferred column types</p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {d.fields.map((f) => (
                  <th key={f.name}>
                    {f.name}
                    <small>{f.type}</small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {preview.map((r, i) => (
                <tr key={i}>
                  {r.map((v, j) => (
                    <td key={j}>{v ?? "—"}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
function App() {
  const [eda, setEda] = useState(false);
  const [cleaning, setCleaning] = useState(false);
  function chooseVersion(key: string) {
    window.localStorage.setItem("dp-phase2-version", key);
    pick(key);
  }
  function saved(next: Dataset) {
    set((old) => [next, ...old]);
    chooseVersion(next.id);
  }
  const [datasets, set] = useState<Dataset[]>([]),
    [id, pick] = useState(""),
    [status, stat] = useState<Status>(),
    [live, change] = useState(false),
    [busy, wait] = useState("Connecting…"),
    [error, fail] = useState("");
  const file = useRef<HTMLInputElement>(null),
    d = datasets.find((d) => d.id === id);
  async function sync() {
    const [s, list] = await Promise.all([api("status"), api("datasets")]);
    stat(s);
    set(list);
    const previous = window.localStorage.getItem("dp-phase2-version");
    pick(
      list.find((row: Dataset) => row.id === previous)?.id || list[0]?.id || "",
    );
  }
  async function run(task: () => Promise<void>, msg: string) {
    wait(msg);
    fail("");
    try {
      await task();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait("");
    }
  }
  useEffect(() => {
    run(sync, "Connecting…");
  }, []);
  function add(f?: File) {
    if (f && f.size > 1073741824) {
      fail("Select a file no larger than 1 GiB.");
      return;
    }
    run(async () => {
      const next = await api(
        f ? "upload?name=" + encodeURIComponent(f.name) : "demo",
        f || {},
      );
      set([next, ...datasets]);
      chooseVersion(next.id);
    }, "Preparing Parquet…");
  }
  function remove() {
    if (
      d &&
      confirm(
        "Permanently delete the local Parquet copy of " +
          d.name +
          "? The original file stays on disk.",
      )
    )
      run(async () => {
        await api("datasets/" + id, undefined, "DELETE");
        await sync();
      }, "Removing…");
  }
  return (
    <>
      <header>
        <nav>
          <strong>
            <Send />
            DataPilot <em>AI</em>
          </strong>
          <button
            className={!live ? "active" : ""}
            onClick={() => change(false)}
          >
            <Database />
            Datasets
          </button>
          <button className={live ? "active" : ""} onClick={() => change(true)}>
            <Radio />
            Live feed
          </button>
          <a href="/" target="_blank" rel="noreferrer">
            Classic v1 <ArrowUpRight />
          </a>
        </nav>
      </header>
      <main>
        {live ? (
          <LiveView />
        ) : (
          <>
            <div className="row">
              <div>
                <small>LOCAL WORKSPACE &nbsp; / &nbsp; V2 PREVIEW</small>
                <h1>Dataset studio</h1>
              </div>
              <div className="row">
                {d && (
                  <button disabled={!!busy} onClick={() => add()}>
                    New demo
                  </button>
                )}
                <button
                  className="primary"
                  disabled={!!busy}
                  onClick={() => file.current?.click()}
                >
                  <Upload />
                  Import file
                </button>
              </div>
            </div>
            <input
              hidden
              ref={file}
              type="file"
              accept=".parquet,.csv"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) add(f);
                e.target.value = "";
              }}
            />
            <p>
              CSV or Parquet up to 1 GiB · stored on this computer until removed
            </p>
            {error && <aside role="alert">{error}</aside>}
            {busy && <p role="status">{busy}</p>}
            {d ? (
              <>
                <div className="row choose">
                  <select
                    aria-label="Current dataset"
                    disabled={!!busy}
                    value={id}
                    onChange={(e) => chooseVersion(e.target.value)}
                  >
                    {datasets.map((x) => (
                      <option value={x.id} key={x.id}>
                        {x.name} · {x.id.slice(0, 5)}
                      </option>
                    ))}
                  </select>
                  <button disabled={!!busy} onClick={remove}>
                    <Trash2 />
                    Remove
                  </button>
                </div>
                <div className="p2-tabs">
                  <button
                    aria-pressed={!cleaning && !eda}
                    onClick={() => {
                      setEda(false);
                      setCleaning(false);
                    }}
                  >
                    Explore
                  </button>
                  <button
                    aria-pressed={cleaning && !eda}
                    onClick={() => {
                      setEda(false);
                      setCleaning(true);
                    }}
                  >
                    Clean & profile
                  </button>
                  <button aria-pressed={eda} onClick={() => setEda(true)}>
                    EDA & charts
                  </button>
                </div>
                {eda ? (
                  <Eda key={id} id={id} api={api} ai={!!status?.ai} />
                ) : cleaning ? (
                  <Cleaning
                    key={id}
                    id={id}
                    ai={!!status?.ai}
                    api={api}
                    choose={chooseVersion}
                    saved={saved}
                  />
                ) : (
                  <Analysis d={d} key={id} ai={!!status?.ai} />
                )}
              </>
            ) : (
              !busy && (
                <section className="welcome">
                  <div>
                    <small>RETAIL ANALYTICS</small>
                    <h1>Explore a million orders</h1>
                    <p>
                      Generate a synthetic dataset locally, then compare sales
                      by region or product category.
                    </p>
                    <button disabled={!!busy} onClick={() => add()}>
                      Create demo dataset <ArrowUpRight />
                    </button>
                  </div>
                  <div className="art">
                    {[30, 54, 44, 72, 59, 95, 83].map((v) => (
                      <i key={v} style={{ height: v + "%" }} />
                    ))}
                  </div>
                </section>
              )
            )}
          </>
        )}
        <footer>
          DataPilot AI · {status?.catalog} catalog · Redis {status?.redis} ·
          DuckDB memory setting 512 MB · 2 threads
        </footer>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
