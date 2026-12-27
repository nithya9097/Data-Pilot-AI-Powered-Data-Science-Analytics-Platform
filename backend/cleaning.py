"""Phase 2 local profiling and typed cleaning. Only validated columns and fixed operations."""

import math
from difflib import SequenceMatcher
from itertools import combinations
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .store import ident


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rule(Strict):
    column: str
    trim: bool = False
    kind: Literal[
        "keep", "text", "integer", "number", "boolean", "iso", "dmy", "mdy"
    ] = "keep"
    fill: Literal["keep", "auto", "median", "mean", "mode", "constant"] = "keep"
    value: str = Field(default="", max_length=256)
    invalid_to_null: bool = False
    replacements: dict[str, str] = Field(default_factory=dict, max_length=50)


class Recipe(Strict):
    rules: list[Rule] = Field(default_factory=list, max_length=200)
    dedup: bool = False


def require(condition, msg):
    if not condition:
        raise HTTPException(422, msg)


def literal(s):
    require("\x00" not in s, "Unexpected null character.")
    return "'" + s.replace("'", "''") + "'"


def isnum(t):
    return t.startswith(
        (
            "DECIMAL",
            "FLOAT",
            "DOUBLE",
            "INT",
            "BIGINT",
            "HUGEINT",
            "SMALLINT",
            "TINYINT",
            "UINT",
            "UBIGINT",
            "USMALLINT",
            "UTINYINT",
            "UHUGEINT",
        )
    )


def schema(con, table):
    return [
        dict(name=name, type=t, numeric=isnum(t))
        for name, t, *_ in con.execute("DESCRIBE " + table).fetchall()
    ]


def empty(col, t):
    if t == "VARCHAR":
        return f"({col} IS NULL OR regexp_full_match({col},'\\s*'))"
    if t in ("DOUBLE", "FLOAT"):
        return f"({col} IS NULL OR NOT isfinite({col}))"
    return f"({col} IS NULL)"


def num(x):
    return float(x) if x is not None and math.isfinite(float(x)) else None


def inspect_table(con, table="src"):
    cols = schema(con, table)
    count = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    require(count > 0, "Dataset is empty.")
    unique = con.execute(
        f"SELECT count(*) FROM (SELECT DISTINCT * FROM {table})"
    ).fetchone()[0]
    tips = []
    missing = flags = 0
    for f in cols:
        name = f["name"]
        c = ident(name)
        invalid = empty(c, f["type"])
        stats = [f"count(*) FILTER (WHERE {invalid})", f"approx_count_distinct({c})"]
        if f["numeric"]:
            # Exact quartiles for small inputs; fixed-memory estimates on large files.
            method = "quantile_cont" if count <= 50000 else "approx_quantile"
            stats.append(
                f"{method}(CAST({c} AS DOUBLE),[0.25,0.5,0.75]) FILTER (WHERE NOT {invalid})"
            )
        if f["type"] == "VARCHAR":
            stats.extend(
                [
                    f"count(*) FILTER (WHERE trim({c}) != {c})",
                    f"count(*) FILTER (WHERE try_cast({c} AS DOUBLE) IS NOT NULL AND isfinite(try_cast({c} AS DOUBLE)))",
                    f"count(*) FILTER (WHERE regexp_matches(trim({c}),'^0[0-9]'))",
                ]
            )
        miss, distinct, *extra = con.execute(
            f"SELECT {','.join(stats)} FROM {table}"
        ).fetchone()
        f.update(missing=miss, distinct=distinct, flags=0)
        missing += miss
        if f["numeric"] and extra[0]:
            q1, mid, q3 = map(num, extra[0])
            low, high = num(q1 - 1.5 * (q3 - q1)), num(q3 + 1.5 * (q3 - q1))
            if low is not None and high is not None:
                outside = f"NOT {invalid} AND ({c} < ? OR {c} > ?)"
                total, lo, hi = con.execute(
                    f"SELECT count(*),min({c}),max({c}) FROM {table} WHERE {outside}",
                    [low, high],
                ).fetchone()
                flags += total
                f.update(flags=total, low=low, high=high, median=mid)
                if total:
                    f.update(extremes=[num(lo), num(hi)])
        if f["type"] == "VARCHAR":
            spaces, numeric, zeros = extra
            if spaces:
                tips.append(
                    f"{name} · outer spaces in {spaces:,} row(s). Review trimming."
                )
            if numeric and numeric == count - miss and not zeros:
                tips.append(
                    f"{name} looks numeric. Confirm it is not an identifier before converting."
                )
        if miss:
            method = (
                "No observed values. Use a constant only with a known default."
                if miss == count
                else (
                    "Consider a median fill for skewed data."
                    if f["numeric"]
                    else "Check whether the most common value would bias group sizes."
                )
            )
            tips.append(f"{name} · missing cells = {miss:,}. {method}")
    if count > unique:
        tips.insert(
            0,
            f"Review {count - unique:,} repeated rows. Remove copies only if each row should be unique.",
        )
    if flags:
        tips.append(
            f"Review {flags:,} IQR flags. Legitimate extremes may be important."
        )
    samples = con.execute(
        "SELECT "
        + ",".join("left(cast(" + ident(f["name"]) + " AS VARCHAR),120)" for f in cols)
        + f" FROM {table} LIMIT 8"
    ).fetchall()
    score = round(
        100 * (0.7 * (1 - missing / (count * len(cols))) + 0.3 * unique / count), 2
    )
    return dict(
        n=count,
        duplicates=count - unique,
        missing=missing,
        flags=flags,
        score=score,
        approximate=count > 50000,
        columns=cols,
        sample=samples,
        tips=tips,
    )


def fuzzy(con, field, threshold):
    require(field["type"] == "VARCHAR", "Choose a text column.")
    c = ident(field["name"])
    rows = con.execute(f"""SELECT {c},count(*) AS n FROM src
        WHERE length(trim({c})) BETWEEN 2 AND 80 GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 251""").fetchall()
    pairs = []
    for (a, na), (b, nb) in combinations(rows[:250], 2):
        left = " ".join(a.casefold().split())
        right = " ".join(b.casefold().split())
        score = SequenceMatcher(None, left, right, autojunk=False).ratio()
        if score >= threshold:
            pairs.append(
                dict(
                    source=b, target=a, fromCount=nb, toCount=na, score=round(score, 3)
                )
            )
    pairs.sort(key=lambda p: -p["score"])
    # Verify near-row matches on a bounded sample. Never infer identity from labels alone.
    if pairs:
        labels = sorted(
            {v for pair in pairs[:40] for v in (pair["source"], pair["target"])}
        )
        others = [
            ident(f["name"]) for f in schema(con, "src") if f["name"] != field["name"]
        ]
        group = " GROUP BY " + ",".join(others) if others else ""
        patterns = con.execute(
            f"""SELECT list(DISTINCT {c}) FROM
            (SELECT * FROM src LIMIT 5000)
            WHERE {c} IN ({",".join(["?"] * len(labels))}) {group}
            HAVING count(DISTINCT {c})>1""",
            labels,
        ).fetchall()
        contexts = [set(record[0]) for record in patterns]
        for pair in pairs[:40]:
            pair["contexts"] = sum(
                pair["source"] in pattern and pair["target"] in pattern
                for pattern in contexts
            )
    return dict(
        pairs=pairs[:40],
        truncated=len(rows) > 250 or len(pairs) > 40,
        compared=min(len(rows), 250),
    )


def anomalies(con, fields, names):
    import numpy as np
    from sklearn.ensemble import IsolationForest

    require(
        1 <= len(names) <= 8
        and len(set(names)) == len(names)
        and set(names) <= {f["name"] for f in fields if f["numeric"]},
        "Select 1–8 different numeric fields.",
    )
    cols = list(map(ident, names))
    where = " AND ".join(f"isfinite({c})" for c in cols)
    con.execute("SET threads=1")
    eligible = con.execute("SELECT count(*) FROM src WHERE " + where).fetchone()[0]
    require(eligible >= 10, "At least 10 complete numeric rows are required.")
    data = con.execute(
        "SELECT "
        + ",".join(cols)
        + " FROM (SELECT * FROM src WHERE "
        + where
        + ") USING SAMPLE reservoir(5000 ROWS) REPEATABLE (42)"
    ).fetchall()
    x = np.asarray(data, dtype=float)
    require(
        np.max(np.abs(x)) < 1e35,
        "Scale very large values before using Isolation Forest.",
    )
    model = IsolationForest(
        n_estimators=80, random_state=42, n_jobs=1, contamination="auto"
    )
    model.fit(x)
    scores = model.decision_function(x)
    flagged = np.flatnonzero(scores < 0)
    ranked = flagged[np.argsort(scores[flagged])][:12]
    return dict(
        eligible=eligible,
        sample=len(data),
        flagged=len(flagged),
        names=names,
        examples=[
            dict(values=x[i].tolist(), score=round(float(scores[i]), 5)) for i in ranked
        ],
    )


def conversion(expr, kind):
    if kind == "keep":
        return expr
    t = f"trim(CAST({expr} AS VARCHAR))"
    if kind == "text":
        return f"CAST({expr} AS VARCHAR)"
    if kind == "integer":
        return f"CASE WHEN regexp_full_match({t},'[+-]?[0-9]+([.]0+)?') THEN try_cast({t} AS BIGINT) END"
    if kind == "number":
        return f"CASE WHEN isfinite(try_cast({t} AS DOUBLE)) THEN try_cast({t} AS DOUBLE) END"
    if kind == "boolean":
        return f"""CASE WHEN lower({t}) IN ('yes','true','1') THEN true
                WHEN lower({t}) IN ('no','false','0') THEN false END"""
    fmt = {"iso": "%Y-%m-%d", "dmy": "%d-%m-%Y", "mdy": "%m-%d-%Y"}[kind]
    return f"try_strptime(replace({t},'/','-'),'{fmt}')::DATE"


def compile_recipe(con, recipe):
    fields = {f["name"]: f for f in schema(con, "src")}
    rules = {r.column: r for r in recipe.rules}
    require(
        len(rules) == len(recipe.rules) and set(rules) <= set(fields),
        "Unknown or repeated column.",
    )
    require(
        recipe.dedup
        or any(
            r.trim or r.kind != "keep" or r.fill != "keep" or r.replacements
            for r in rules.values()
        ),
        "Select a cleaning step first.",
    )
    steps = []
    notes = []

    def stage(name, query):
        statement = "CREATE TEMP VIEW " + name + " AS " + query
        con.execute(statement)
        steps.append(statement)

    exprs = []
    for name, f in fields.items():
        c = ident(name)
        r = rules.get(name)
        if not r:
            exprs.append(c)
            continue
        require(
            f["type"] == "VARCHAR" or not (r.trim or r.replacements),
            f"{name} must be text for trimming or replacements.",
        )
        expr = c
        if r.replacements:
            require(
                not set(r.replacements).intersection(r.replacements.values()),
                f"{name} has overlapping replacements. Resolve chains in separate versions.",
            )
            require(
                all(
                    0 < len(k) <= 100 and 0 < len(v) <= 100
                    for k, v in r.replacements.items()
                ),
                "Replacement values must be 1–100 characters.",
            )
            expr = (
                "CASE "
                + c
                + "".join(
                    " WHEN " + literal(k) + " THEN " + literal(v)
                    for k, v in r.replacements.items()
                )
                + " ELSE "
                + c
                + " END"
            )
        if r.trim:
            expr = f"trim({expr})"
        exprs.append(f"{expr} AS {c}")
    stage("mapped", "SELECT " + ",".join(exprs) + " FROM src")
    exprs = []
    for name, f in fields.items():
        c = ident(name)
        r = rules.get(name)
        if not r or (r.kind == "keep" and r.fill == "keep" and not r.trim):
            exprs.append(c)
            continue
        blank = empty(c, f["type"])
        expr = conversion(c, r.kind)
        if r.kind != "keep":
            bad = con.execute(
                f"SELECT count(*) FROM mapped WHERE NOT {blank} AND ({expr}) IS NULL"
            ).fetchone()[0]
            require(
                not bad or r.invalid_to_null,
                f"{name} · invalid values = {bad:,}. Choose another format or explicitly allow conversion to null.",
            )
            if bad:
                notes.append(
                    f"{name} · invalid values set to null before imputation = {bad:,}."
                )
        exprs.append(f"CASE WHEN {blank} THEN NULL ELSE {expr} END AS {c}")
    stage("typed", "SELECT " + ",".join(exprs) + " FROM mapped")
    stage(
        "distinct_rows",
        "SELECT " + ("DISTINCT " if recipe.dedup else "") + "* FROM typed",
    )
    exprs = []
    for f in schema(con, "distinct_rows"):
        name = f["name"]
        c = ident(name)
        r = rules.get(name)
        if not r or r.fill == "keep":
            exprs.append(c)
            continue
        method = r.fill
        if method == "auto":
            method = "median" if f["numeric"] else "mode"
            require(
                not name.lower().endswith(("_id", " id")) and name.lower() != "id",
                f"{name} looks like an ID. Auto-fill disabled.",
            )
        if method in ("mean", "median"):
            require(f["numeric"], f"{name} must be numeric for {method}.")
            val = con.execute(f"SELECT {method}({c}) FROM distinct_rows").fetchone()[0]
            require(
                num(val) is not None, f"{name} has no finite center. Use a constant."
            )
            val = str(val)
            fallback = literal(val) + "::DOUBLE"
            require(
                not con.execute(
                    f"SELECT count(*) FROM distinct_rows WHERE abs(cast({c} AS DOUBLE)) > 9007199254740991"
                ).fetchone()[0],
                f"{name} exceeds safe precision for a double fill. Use a typed constant or mode.",
            )
        else:
            if method == "mode":
                row = con.execute(
                    f"SELECT {c} FROM distinct_rows WHERE {c} IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC,1 LIMIT 1"
                ).fetchone()
                require(
                    row is not None, f"{name} has no usable mode. Choose a constant."
                )
                val = str(row[0])
            else:
                val = r.value
                require(val.strip(), f"{name} needs a nonblank constant.")
            # typeof via cast_to_type keeps all type expressions out of generated SQL.
            fallback = f"cast_to_type({literal(val)}, {c})"
            if method == "constant" and f["numeric"]:
                try:
                    from decimal import Decimal, InvalidOperation

                    v = Decimal(val)
                    require(
                        v.is_finite()
                        and (not "INT" in f["type"] or v == v.to_integral_value()),
                        f"Invalid constant for {name}.",
                    )
                except InvalidOperation:
                    require(False, f"Invalid numeric constant for {name}.")
        notes.append(f"{name} · {method} fill using {val[:100]}")
        exprs.append(f"coalesce({c},{fallback}) AS {c}")
    stage("cleaned", "SELECT " + ",".join(exprs) + " FROM distinct_rows")
    return steps, notes
