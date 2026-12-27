import { useEffect, useState } from "react";
import { Database, ShieldCheck, Sparkles } from "lucide-react";
import "./chat.css";

type Props = {
  d: {
    id: string;
    name: string;
    nrows: number;
    fields: { name: string; type: string; numeric: boolean }[];
  };
  api: (path: string, body: object) => Promise<any>;
  ai: boolean;
};
type Disclosure = {
  token: string;
  endpoint: string;
  payload: { model: string; input: string };
};
type Review = {
  token: string;
  sql: string;
  params: string[];
  seconds: number;
  plan: { op: string; metric: string; group: string; limit: number };
};
type Turn = {
  question: string;
  origin: string;
  review: Review;
  result: { rows: (string | number | null)[][]; clipped: boolean };
};

function Statement({ review }: { review: Review }) {
  return (
    <pre className="p4-sql" dir="ltr">
      {review.sql}
      {"\n\n"}Bound parameters in order{"\n"}
      {JSON.stringify(review.params)}
    </pre>
  );
}

function Answer({ turn }: { turn: Turn }) {
  const { question, review, result, origin } = turn;
  const { op, group, metric, limit } = review.plan;
  const heading =
    op === "count"
      ? "Row count"
      : (op === "distinct" ? "Distinct count" : op) + " · " + metric;
  const display = (value: string | number | null) =>
    value === null ? <i>NULL</i> : String(value);
  return (
    <section className="p4-answer">
      <small>{origin} · Computed locally</small>
      <h2>{question}</h2>
      {!result.rows.length ? (
        <p>No matching groups.</p>
      ) : group ? (
        <>
          <p>
            {result.rows.length} groups returned · limit {limit}
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>{group}</th>
                  <th>{heading}</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map(([label, value], i) => (
                  <tr key={i}>
                    <td>{display(label)}</td>
                    <td>{display(value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <>
          <p>{heading}</p>
          <b>{display(result.rows[0][0])}</b>
        </>
      )}
      {result.clipped && (
        <p>Long labels shortened. Different groups may look identical.</p>
      )}
      <details>
        <summary>Approved SQL and parameters</summary>
        <Statement review={review} />
      </details>
    </section>
  );
}

export default function Chat({ d, api, ai }: Props) {
  const [text, edit] = useState(""),
    [disclose, show] = useState<Disclosure>(),
    [review, preview] = useState<Review>();
  const [history, remember] = useState<Turn[]>([]),
    [busy, wait] = useState(""),
    [error, fail] = useState("");
  const [origin, setOrigin] = useState("Local");
  const route = "chat/" + d.id + "/";
  const pending = review || disclose;
  const metric =
    d.fields.find((f) => f.numeric && f.name.toLowerCase() === "sales") ||
    d.fields.find((f) => f.numeric);
  const group = d.fields.find((f) => !f.numeric);
  const example = metric ? "sum " + metric.name : "count rows";
  const samples = Array.from(
    new Set([
      "count rows",
      example + (group ? " by " + group.name : ""),
      "distinct " + (group || d.fields[0]).name,
    ]),
  );
  const disabled = !!busy || !!pending;
  // Changing dataset or leaving the tab discards any outstanding capability.
  useEffect(() => {
    if (!pending) return;
    const token = pending.token;
    return () => {
      void api(route + "cancel", { token }).catch(() => {});
    };
  }, [pending, route, api]);
  function reset() {
    show(undefined);
    preview(undefined);
    fail("");
  }
  async function run(label: string, action: () => Promise<void>) {
    wait(label);
    fail("");
    try {
      await action();
    } catch (e: any) {
      reset();
      fail(e.message);
    } finally {
      wait("");
    }
  }
  function draft(remote: boolean) {
    run("Preparing review…", async () => {
      if (remote) show(await api(route + "disclose", { text }));
      else {
        setOrigin("Local");
        preview(await api(route + "local", { text }));
      }
    });
  }
  function consent() {
    if (!disclose) return;
    run("Waiting for a plan from Groq…", async () => {
      const next = await api(route + "generate", {
        token: disclose.token,
        consent: true,
      });
      setOrigin("Groq");
      show(undefined);
      preview(next);
    });
  }
  function approve() {
    if (!review) return;
    run("Running approved SQL locally…", async () => {
      const result = await api(route + "execute", {
        token: review.token,
        approved: true,
      });
      remember((old) =>
        [{ question: text, review, result, origin }, ...old].slice(0, 10),
      );
      preview(undefined);
      edit("");
    });
  }
  return (
    <div className="p4">
      <section className="p4-compose">
        <small>Chat with data · {d.nrows.toLocaleString()} saved rows</small>
        <h2>
          <Database />
          {d.name}
        </h2>
        <p>
          Ask one question at a time. Each answer uses this saved version.
          Earlier turns stay in this tab.
        </p>
        <details>
          <summary>{d.fields.length} available columns</summary>
          <div className="p4-fields">
            {d.fields.map((f) => (
              <div key={f.name}>
                {f.name} · {f.type}
              </div>
            ))}
          </div>
        </details>
        <textarea
          aria-label="Data question"
          value={text}
          onChange={(e) => edit(e.target.value)}
          maxLength={400}
          disabled={disabled}
          placeholder={samples[1]}
        />
        <div className="row">
          {samples.map((q) => (
            <button disabled={disabled} key={q} onClick={() => edit(q)}>
              {q}
            </button>
          ))}
        </div>
        <p>
          Local mode understands count rows, sum, mean, min, max and distinct.
          Add “by column” or “where column = value” using the exact column
          names.
        </p>
        {!pending && (
          <div className="row">
            <button
              className="primary"
              disabled={disabled || text.trim().length < 2}
              onClick={() => draft(false)}
            >
              Preview local SQL
            </button>
            <button
              disabled={!ai || disabled || text.trim().length < 2}
              onClick={() => draft(true)}
            >
              <Sparkles />
              Review Groq request
            </button>
          </div>
        )}
        {!ai && (
          <p>
            Groq is off. Set GROQ_API_KEY on the server and restart to
            enable the optional planner.
          </p>
        )}
        {disclose && (
          <article>
            <h2>Review what leaves this device</h2>
            <p>
              Sending once shares your question, including any values you typed,
              plus all column names and types with Groq. Names may be
              sensitive. No sample rows, previous answers, filenames or dataset
              IDs are added. Charges may apply.
            </p>
            <p>
              {disclose.endpoint} · {disclose.payload.model} · Groq retention policy applies
            </p>
            <pre>
              {JSON.stringify(JSON.parse(disclose.payload.input), null, 2)}
            </pre>
            <details>
              <summary>Full request body including instructions</summary>
              <pre>{JSON.stringify(disclose.payload, null, 2)}</pre>
            </details>
            <p>
              The server adds the authorization header. Consent expires in 3
              minutes. This step only requests a plan.
            </p>
            <div className="row">
              <button className="primary" disabled={!!busy} onClick={consent}>
                Send once to Groq
              </button>
              <button disabled={!!busy} onClick={reset}>
                Cancel
              </button>
            </div>
          </article>
        )}
        {review && (
          <article>
            <h2>
              <ShieldCheck />
              Review SQL before execution
            </h2>
            <p>
              {origin} plan · dataset = {d.name} · {d.id}
            </p>
            <Statement review={review} />
            <p>
              Check the calculation and every parameter. All matching rows
              contribute. Up to {review.plan.group ? review.plan.limit : 1}{" "}
              result rows, 256 characters per label and 64 KiB total. Local
              worker timeout {review.seconds} seconds. Approval expires in 3
              minutes.
            </p>
            <div className="row">
              <button className="primary" disabled={!!busy} onClick={approve}>
                Approve &amp; run locally
              </button>
              <button disabled={!!busy} onClick={reset}>
                Cancel
              </button>
            </div>
          </article>
        )}
        {busy && <p role="status">{busy}</p>}
        {error && <p role="alert">{error}</p>}
      </section>
      {history.length > 0 && (
        <>
          <div className="row p4-history">
            <h2>Recent answers</h2>
            <button
              disabled={disabled}
              onClick={() => edit(history[0].question)}
            >
              Edit last question
            </button>
            <button disabled={disabled} onClick={() => remember([])}>
              Clear history
            </button>
          </div>
          <p>
            Last 10 only. Changing tabs, datasets or reloading clears these
            answers.
          </p>
          {history.map((turn, i) => (
            <Answer key={turn.review.token} turn={turn} />
          ))}
        </>
      )}
    </div>
  );
}
