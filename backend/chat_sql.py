"""Finite aggregate grammar. This module doubles as the short-lived query worker."""

import json
import math
import sys
from pathlib import Path
from typing import Literal

if __name__ == "__main__":
    # Isolated Python ignores PYTHONPATH. Add only the parent's installed packages.
    sys.path[:0] = sys.argv[1:]

import duckdb
from pydantic import BaseModel, ConfigDict, Field

MAX_ROWS = 100
MAX_BYTES = 65536
SECONDS = 8
COMPARISONS = {
    "eq": "=",
    "ne": "<>",
    "lt": "<",
    "le": "<=",
    "gt": ">",
    "ge": ">=",
    "is_null": "IS NULL",
    "not_null": "IS NOT NULL",
}
AGGREGATES = {"sum": "SUM", "mean": "AVG", "min": "MIN", "max": "MAX"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Predicate(Strict):
    field: str = Field(min_length=1, max_length=120)
    op: Literal["eq", "ne", "lt", "le", "gt", "ge", "is_null", "not_null"]
    value: str = Field(max_length=160)


class Plan(Strict):
    op: Literal["count", "distinct", "sum", "mean", "min", "max", "unsupported"]
    metric: str = Field(max_length=120)
    group: str = Field(max_length=120)
    filters: list[Predicate] = Field(max_length=3)
    order: Literal["asc", "desc"]
    limit: int = Field(ge=1, le=MAX_ROWS)


def check_select(con, sql):
    statements = con.extract_statements(sql)
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise ValueError("Expected one SELECT")


def compile_query(plan: Plan, fields):
    """Only catalog identifiers and constant grammar enter SQL. Values stay bound."""
    columns = {f["name"]: f["numeric"] for f in fields}

    def column(name):
        if not name or name not in columns or not name.isprintable():
            raise ValueError("Unknown or unsafe column")
        return 'd."' + name.replace('"', '""') + '"'

    if plan.op == "count" and not plan.metric:
        expr = "COUNT(*)"
    elif plan.op == "distinct":
        expr = "COUNT(DISTINCT " + column(plan.metric) + ")"
    elif plan.op in AGGREGATES and columns.get(plan.metric):
        expr = AGGREGATES[plan.op] + "(" + column(plan.metric) + ")"
    else:
        raise ValueError("Unsupported aggregate")
    group = column(plan.group) if plan.group else None
    projection = (
        f'left(CAST({group} AS VARCHAR), 257) AS "group_value", ' if group else ""
    )
    sql = f'SELECT {projection}{expr} AS "value"\nFROM dataset AS d'
    conditions, args = [], []
    for f in plan.filters:
        term = column(f.field) + " " + COMPARISONS[f.op]
        if f.op in ("is_null", "not_null"):
            if f.value:
                raise ValueError("Unexpected null argument")
        else:
            if not f.value.isprintable():
                raise ValueError("Invalid parameter")
            term += " ?"
            args.append(f.value)
        conditions.append(term)
    if conditions:
        sql += "\nWHERE " + " AND ".join(conditions)
    if group:
        direction = {"asc": "ASC", "desc": "DESC"}[plan.order]
        sql += f"\nGROUP BY {group}\nORDER BY 2 {direction} NULLS LAST, {group} ASC NULLS LAST"
    sql += "\nLIMIT " + str(plan.limit if group else 1)
    return {"sql": sql, "params": args}


def connection():
    return duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "256MB",
            "temp_directory": "",
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "python_enable_replacements": False,
        }
    )


def fingerprint(path):
    s = path.stat()
    if path.is_symlink() or not path.is_file() or s.st_nlink != 1:
        raise ValueError("Expected one regular file")
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def restrict(con, path):
    # The sole file capability belongs to the backend's fixed view loader.
    con.execute("SET allowed_paths = ?", [[str(path)]])
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")


def run(job):
    path = Path(job["path"])
    plan = Plan.model_validate(job["plan"])
    query = compile_query(plan, job["fields"])
    if query != job["query"] or fingerprint(path) != job["version"]:
        raise ValueError("Review expired")
    with connection() as con:
        restrict(con, path)
        check_select(con, query["sql"])
        relation = con.read_parquet(str(path))
        if relation.columns != [f["name"] for f in job["fields"]]:
            raise ValueError("Schema changed")
        relation.create_view("dataset")
        result = con.execute(query["sql"], query["params"])
        rows = result.fetchmany(MAX_ROWS + 1)
    if len(rows) > MAX_ROWS or fingerprint(path) != job["version"]:
        raise ValueError("Unexpected result")
    clipped = False
    data = []
    for row in rows:
        cells = []
        for value in row:
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError("Non-finite result")
            if isinstance(value, str) and len(value) > 256:
                clipped = True
                value = value[:255] + "…"
            if isinstance(value, int) and abs(value) > 2**53 - 1:
                value = str(value)
            cells.append(value)
        data.append(cells)
    payload = json.dumps(
        {"rows": data, "clipped": clipped}, default=str, allow_nan=False
    ).encode()
    if len(payload) > MAX_BYTES:
        raise ValueError("Result too large")
    return payload


if __name__ == "__main__":
    sys.stdout.buffer.write(run(json.load(sys.stdin.buffer)))
