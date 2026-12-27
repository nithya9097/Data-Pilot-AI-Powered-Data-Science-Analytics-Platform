"""Phase 3. Read one immutable Studio version, with a bounded deterministic sample."""

import json
import math
import os
import random
import re
from collections import Counter
from datetime import date
from itertools import combinations

import httpx
import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from . import store

router = APIRouter(prefix="/api/eda")
ROWS, WIDTH, CORR, DOTS, TOP, SEED = 10000, 24, 8, 400, 10, 42


def number(x):
    return float(x) if x is not None and math.isfinite(x) else None


def read_block(con, key, block, reject_long_fields=()):
    """Fix scan order before sampling physical row positions. No user SQL or paths."""
    store.get(key)
    path = str(store.file_for(key))
    con.execute("SET threads=1")
    con.execute("SET preserve_insertion_order=true")
    con.read_parquet(path).create_view("eda_input")
    schema = con.execute("DESCRIBE eda_input").fetchall()
    pages = max(1, math.ceil(len(schema) / WIDTH))
    if block < 0 or block >= pages:
        raise HTTPException(422, "Field page outside this dataset.")
    rows = con.execute("SELECT count(*) FROM eda_input").fetchone()[0]
    fields = []
    projected = []
    counts = []
    long_checks = []
    for i, (name, t, *_) in enumerate(schema[block * WIDTH : (block + 1) * WIDTH]):
        c = store.ident(name)
        if t.startswith(
            (
                "INTEGER",
                "UINT",
                "BIGINT",
                "UBIGINT",
                "HUGEINT",
                "UHUGEINT",
                "SMALLINT",
                "USMALLINT",
                "TINYINT",
                "UTINYINT",
                "FLOAT",
                "DOUBLE",
                "DECIMAL",
            )
        ):
            kind = "numeric"
            x = f"cast({c} as double)"
            valid = f"isfinite({x})"
        elif t == "DATE" or t.startswith("TIMESTAMP"):
            kind = "date"
            x = f"strftime({c},'%Y-%m-%d')"
            valid = f"isfinite({c})"
        else:
            kind = "category"
            v = f"cast({c} as varchar)"
            valid = f"{c} is not null and not regexp_full_match({v},'\\s*')"
            # Avoid copying long text into the Python sample or disclosing fragments in the UI.
            x = f"case when length({v})>96 then NULL else {v} end"
            if name in reject_long_fields:
                long_checks.append(f"({valid} and length({v})>96)")
        fields.append(dict(name=name, type=t, kind=kind))
        counts.append(f"count(*) filter(where {valid})")
        projected.append(f"case when {valid} then {x} end as c{i}")
    if long_checks:
        projected.append(f"({' or '.join(long_checks)}) as long_value")
    if not fields:
        return rows, pages, [], []
    totals = con.execute("SELECT " + ",".join(counts) + " FROM eda_input").fetchone()
    # The position filter uses a bounded list, independent of file size.
    args = []
    where = ""
    if rows > ROWS:
        where = "where pos in (select unnest(?::BIGINT[]))"
        args = [random.Random(SEED).sample(range(rows), ROWS)]
    sql = f"""select * exclude(pos) from
        (select row_number() over () - 1 as pos,{",".join(projected)} from eda_input)
        {where} order by pos"""
    data = con.execute(sql, args).fetchall()
    if long_checks:
        if any(row[-1] for row in data):
            raise HTTPException(422, "Selected categorical fields contain values longer than 96 characters in the sample. Clean or choose different fields.")
        data = [row[:-1] for row in data]
    for f, n in zip(fields, totals):
        f["missing"] = rows - n
    return rows, pages, fields, data


def numeric(values):
    if not values:
        return {}
    x = np.asarray(values, dtype=float)
    # Scaling avoids overflow on extreme inputs. Null represents an undefined statistic.
    scale = max(abs(min(values)), abs(max(values))) or 1.0
    z = x / scale
    q1, mid, q3 = np.quantile(z, [0.25, 0.50, 0.75])
    with np.errstate(over="ignore", invalid="ignore"):
        stats = dict(
            min=min(values),
            max=max(values),
            mean=number(z.mean() * scale),
            std=number(z.std(ddof=1) * scale) if len(x) > 1 else None,
            q1=number(q1 * scale),
            median=number(mid * scale),
            q3=number(q3 * scale),
            outliers=int(
                np.sum((z < q1 - 1.5 * (q3 - q1)) | (z > q3 + 1.5 * (q3 - q1)))
            ),
        )
    if stats["min"] == stats["max"]:
        return dict(stats=stats, bins=[])
    edges = np.unique(
        np.linspace(z.min(), z.max(), min(12, math.ceil(math.sqrt(len(x)))) + 1)
    )
    hist = np.histogram(z, bins=edges)[0]
    return dict(
        stats=stats,
        bins=[
            [float(a * scale), float(b * scale), int(n)]
            for a, b, n in zip(edges, edges[1:], hist)
        ],
    )


def timeline(values):
    valid = [
        s
        for s in values
        if re.fullmatch(r"\d{4}-\d\d-\d\d", s) and not s.startswith("0000")
    ]
    if not valid:
        return dict(periods=[], dateOmitted=len(values))
    start, end = map(date.fromisoformat, (min(valid), max(valid)))
    months = (end.year - start.year) * 12 + end.month - start.month
    if (end - start).days <= 31:
        unit = "day"
        index = lambda s: date.fromisoformat(s).toordinal()
        label = lambda k: date.fromordinal(k).isoformat()
    elif months < 36:
        unit = "month"
        index = lambda s: int(s[:4]) * 12 + int(s[5:7]) - 1
        label = lambda k: f"{k // 12:04}-{k % 12 + 1:02}"
    else:
        span = math.ceil((end.year - start.year + 1) / 36)
        unit = "year" if span == 1 else f"{span}-year interval"
        index = lambda s: (int(s[:4]) - start.year) // span
        label = lambda k: str(start.year + k * span)
    bins = Counter(map(index, valid))
    return dict(
        unit=unit,
        periods=[[label(k), bins[k]] for k in range(min(bins), max(bins) + 1)],
        dateOmitted=len(values) - len(valid),
    )


def pair_summary(a, b, i, j):
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    r = None
    if len(pairs) >= 3:
        x, y = np.asarray(pairs, dtype=float).T
        if x.min() != x.max() and y.min() != y.max():
            x = x / abs(x).max()
            y = y / abs(y).max()
            with np.errstate(invalid="ignore", divide="ignore"):
                r = number(np.corrcoef(x, y)[0, 1])
    return dict(a=i, b=j, n=len(pairs), r=r)


def summarize(con, key, block):
    rows, pages, fields, data = read_block(con, key, block)
    cols = list(zip(*data)) if data else [() for _ in fields]
    candidates = []
    for i, (f, values) in enumerate(zip(fields, cols)):
        vals = [v for v in values if v is not None]
        n = len(vals)
        distinct = len(set(vals))
        f.update(used=n, distinct=distinct)
        f["identifier"] = bool(
            re.search(r"(^|[ _-])(id|uuid|code|key)$", f["name"], re.I)
        )
        if f["kind"] == "numeric":
            f.update(numeric(vals))
            if distinct > 1 and not f["identifier"]:
                candidates.append(dict(chart="histogram", field=i))
        elif f["kind"] == "date":
            f.update(timeline(vals))
            if len(f["periods"]) > 1:
                candidates.append(dict(chart="timeline", field=i))
        else:
            top = sorted(Counter(vals).items(), key=lambda p: (-p[1], p[0]))[:TOP]
            f.update(top=top, other=n - sum(v for _, v in top))
            if 1 < distinct and (distinct < n or n <= TOP) and not f["identifier"]:
                candidates.append(dict(chart="categories", field=i))
    axes = [
        i
        for i, f in enumerate(fields)
        if f["kind"] == "numeric" and f["distinct"] > 1 and not f["identifier"]
    ][:CORR]
    pairs = [pair_summary(cols[i], cols[j], i, j) for i, j in combinations(axes, 2)]
    good = sorted([p for p in pairs if p["r"] is not None], key=lambda p: -abs(p["r"]))
    if good:
        candidates.insert(
            0, dict(chart="scatter", field=good[0]["a"], second=good[0]["b"])
        )
    missing = sum(f["missing"] for f in fields)
    if missing or not candidates:
        candidates.append(dict(chart="missing"))
    facts = []
    if not rows:
        facts.append("No observations. Import data rows to see distributions.")
    elif fields:
        worst = max(fields, key=lambda f: f["missing"])
        if missing:
            facts.append(
                f"{worst['name']} has the most missing cells on this page ({worst['missing']:,} of {rows:,} rows)."
            )
        else:
            facts.append(
                "All fields on this page are complete across the saved version."
            )
        constants = sum(f["distinct"] == 1 for f in fields)
        if constants:
            facts.append(
                f"Fields with just one observed value in the analysis rows: {constants}."
            )
        flags = [
            f
            for f in fields
            if f.get("stats", {}).get("outliers") and not f["identifier"]
        ]
        if flags:
            f = max(flags, key=lambda f: f["stats"]["outliers"])
            facts.append(
                f"{f['name']} has {f['stats']['outliers']:,} possible outliers among {f['used']:,} numeric observations using 1.5 × IQR. Review them before cleaning."
            )
        categories = [
            f
            for f in fields
            if f.get("top")
            and f["top"][0][1] > 1
            and f["distinct"] > 1
            and not f["identifier"]
        ]
        if categories:
            f = max(categories, key=lambda f: f["top"][0][1] / f["used"])
            facts.append(
                f"The most frequent label in {f['name']} accounts for {f['top'][0][1] / f['used']:.1%} of {f['used']:,} usable observations."
            )
        if good:
            p = good[0]
            facts.append(
                f"Strongest absolute Pearson correlation here: {fields[p['a']]['name']} and {fields[p['b']]['name']} (r = {p['r']:.3f}, {p['n']:,} complete pairs). Correlation alone cannot establish a cause."
            )
        else:
            facts.append(
                "No eligible pair for a correlation. Explore individual fields and missingness."
            )
    # Only this name-free object can become AI input, after explicit confirmation.
    payload = dict(
        rows=rows,
        analyzed=len(data),
        fields=[
            {k: f[k] for k in ("kind", "used", "distinct", "missing")} for f in fields
        ],
        charts=candidates,
        strongest_abs_r=round(abs(good[0]["r"]), 3) if good else None,
    )
    return dict(
        rows=rows,
        pages=pages,
        page=block,
        analyzed=len(data),
        fields=fields,
        axes=axes,
        pairs=pairs,
        missing=missing,
        insights=facts,
        suggestions=candidates,
        aiInput=payload,
        limits=dict(rows=ROWS, width=WIDTH, axes=CORR, dots=DOTS, top=TOP, seed=SEED),
    )


@router.get("/{key}")
def report(key: str, page: int = Query(default=0, ge=0)):
    with store.engine() as con:
        return summarize(con, key, page)


@router.get("/{key}/points")
def scatter(key: str, a: int, b: int, page: int = Query(default=0, ge=0)):
    with store.engine() as con:
        _, _, fields, data = read_block(con, key, page)
    if a == b or not all(
        0 <= i < len(fields) and fields[i]["kind"] == "numeric" for i in (a, b)
    ):
        raise HTTPException(422, "Choose two different numeric fields.")
    valid = [
        (row[a], row[b]) for row in data if row[a] is not None and row[b] is not None
    ]
    return dict(
        paired=len(valid),
        points=random.Random(SEED).sample(valid, DOTS) if len(valid) > DOTS else valid,
    )


class OptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: StrictBool
    page: int = Field(ge=0)


@router.post("/{key}/suggest")
def suggest(key: str, request: OptIn):
    if not request.consent:
        raise HTTPException(403, "Explicit consent required for this request.")
    secret = os.getenv("GROQ_API_KEY")
    if not secret:
        raise HTTPException(409, "Groq is disabled. Local charts remain available.")
    with store.engine() as con:
        result = summarize(con, key, request.page)
    if not result["analyzed"]:
        raise HTTPException(422, "There are no rows to analyze.")
    payload = result["aiInput"]
    schema = {
        "type": "object",
        "properties": {
            "choice": {"type": "integer", "enum": list(range(len(payload["charts"])))},
            "why": {"type": "string"},
        },
        "required": ["choice", "why"],
        "additionalProperties": False,
    }
    body = {
        "model": os.getenv("GROQ_MODEL") or "openai/gpt-oss-20b",
        "instructions": "Choose a useful chart from the zero-based charts array. Explain briefly using only these counts and types. Fields are zero-based. Do not claim causes or invent values. No code.",
        "input": json.dumps(payload),
        "max_output_tokens": 1200,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "chart_choice",
                "strict": True,
                "schema": schema,
            }
        },
    }
    try:
        with httpx.Client(
            timeout=30, trust_env=False, follow_redirects=False
        ) as client:
            r = client.post(
                "https://api.groq.com/openai/v1/responses",
                headers={"Authorization": "Bearer " + secret},
                json=body,
            )
            r.raise_for_status()
            text = next(
                c["text"]
                for x in r.json()["output"]
                for c in x.get("content", [])
                if c.get("type") == "output_text"
            )
            answer = json.loads(text)
        if (
            not isinstance(answer, dict)
            or set(answer) != {"choice", "why"}
            or type(answer["choice"]) is not int
            or not 0 <= answer["choice"] < len(payload["charts"])
            or not isinstance(answer["why"], str)
            or not answer["why"].strip()
        ):
            raise ValueError()
        return dict(chart=payload["charts"][answer["choice"]], why=answer["why"][:550])
    except (
        httpx.HTTPError,
        KeyError,
        ValueError,
        TypeError,
        StopIteration,
        AttributeError,
    ):
        raise HTTPException(
            502, "No valid Groq recommendation. Local charts remain available."
        )
