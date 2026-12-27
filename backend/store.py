"""One concurrent query per local process. App-generated filenames only."""

import json
import os
import shutil
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import duckdb
import sqlalchemy as sa
from dotenv import load_dotenv
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
HOME = Path(os.getenv("DATAPILOT_HOME") or ROOT / ".datapilot").resolve()
HOME.mkdir(exist_ok=True, parents=True)
db = sa.create_engine(
    os.getenv("DATABASE_URL") or "sqlite:///" + (HOME / "catalog.sqlite").as_posix()
)
meta = sa.MetaData()
catalog = sa.Table(
    "datasets",
    meta,
    sa.Column("id", sa.String(32), primary_key=True),
    sa.Column("name", sa.String(240), nullable=False),
    sa.Column("created", sa.Float, nullable=False),
    sa.Column("nrows", sa.BigInteger, nullable=False),
    sa.Column("size", sa.BigInteger, nullable=False),
    sa.Column("fields", sa.Text, nullable=False),
)
gate = threading.Lock()
MAX = 1024**3


def migrate():
    """Migration 001 creates the persistent dataset catalog on either SQL dialect."""
    with db.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS dp_schema (revision INTEGER PRIMARY KEY)"
        )
        if not conn.exec_driver_sql(
            "SELECT revision FROM dp_schema WHERE revision=1"
        ).first():
            meta.create_all(conn)
            conn.exec_driver_sql("INSERT INTO dp_schema (revision) VALUES (1)")


def check_space():
    if shutil.disk_usage(HOME).free < 8 * MAX:
        raise HTTPException(
            507, "Keep at least 8 GiB free on the project drive before importing."
        )


def rows():
    with db.connect() as conn:
        return [
            dict(r, fields=json.loads(r["fields"]))
            for r in conn.execute(
                sa.select(catalog).order_by(catalog.c.created.desc())
            ).mappings()
        ]


def file_for(key):
    if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
        raise HTTPException(404, "Unknown dataset.")
    return HOME / (key + ".parquet")


def get(key):
    path = file_for(key)
    with db.connect() as conn:
        item = (
            conn.execute(sa.select(catalog).where(catalog.c.id == key))
            .mappings()
            .first()
        )
    if not item or not path.exists():
        raise HTTPException(404, "Dataset unavailable. Reimport the source file.")
    return dict(item, fields=json.loads(item["fields"]))


@contextmanager
def engine():
    with (
        gate,
        duckdb.connect(
            config={
                "memory_limit": "512MB",
                "threads": "2",
                "temp_directory": str(HOME / "spill"),
                "max_temp_directory_size": "3GB",
                "preserve_insertion_order": "false",
                "autoinstall_known_extensions": "false",
                "autoload_known_extensions": "false",
            }
        ) as con,
    ):
        yield con


def ingest(name, path=None):
    check_space()
    key = uuid.uuid4().hex
    dest = file_for(key)
    try:
        with engine() as con:
            if path is None:
                src = con.sql("""SELECT i+1 AS order_id,
                    ['South','West','North','East'][1+i%4] AS region,
                    ['Home','Electronics','Sports','Apparel','Beauty'][1+i%5] AS category,
                    DATE '2025-01-01' + cast(i%365 as INTEGER) AS order_date,
                    100+((i*7919)%5000)+((i%4)*200) AS sales,
                    round((100+(i*7919)%5000)*0.18,2) AS profit
                    FROM range(1000000) AS t(i)""")
            elif path.suffix == ".csv":
                src = con.sql("SELECT * FROM read_csv(?, header=true, strict_mode=true, delim=',', sample_size=50000)", params=[str(path)])
            else:
                src = con.read_parquet(str(path))
            if len(src.columns) > 200 or any(len(c) > 120 for c in src.columns):
                raise HTTPException(
                    400, "Use up to 200 columns with names up to 120 characters."
                )
            if any(
                str(t).startswith(("STRUCT", "MAP", "UNION", "BLOB")) or "[" in str(t)
                for t in src.types
            ):
                raise HTTPException(400, "Only flat tabular files are supported.")
            fields = [
                {
                    "name": k,
                    "type": str(t),
                    "numeric": str(t).startswith(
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
                        )
                    ),
                }
                for k, t in zip(src.columns, src.types)
            ]
            src.write_parquet(str(dest), compression="zstd", row_group_size=65536)
            n = con.read_parquet(str(dest)).count("*").fetchall()[0][0]
            if n == 0:
                raise HTTPException(400, "This dataset has no rows.")
        item = dict(
            id=key,
            name=name[:240],
            created=time.time(),
            nrows=n,
            size=dest.stat().st_size,
            fields=fields,
        )
        with db.begin() as conn:
            conn.execute(
                catalog.insert().values(**dict(item, fields=json.dumps(fields)))
            )
        return item
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def remove(key):
    with gate:
        get(key)
        with db.begin() as conn:
            conn.execute(catalog.delete().where(catalog.c.id == key))
        file_for(key).unlink(missing_ok=True)


def ident(s):
    return '"' + s.replace('"', '""') + '"'


def preview(key):
    entry = get(key)
    with engine() as con:
        fields = ",".join(
            "left(cast(" + ident(f["name"]) + " as varchar),100)"
            for f in entry["fields"]
        )
        con.read_parquet(str(file_for(key))).create_view("dp_source")
        return con.execute("select " + fields + " from dp_source limit 10").fetchall()


def summary(key, op, metric, group):
    import math

    info = get(key)
    names = {f["name"]: f["numeric"] for f in info["fields"]}
    funcs = {"sum": "sum", "mean": "avg", "min": "min", "max": "max", "count": "count"}
    if (
        op not in funcs
        or (group and group not in names)
        or (op != "count" and not names.get(metric))
        or (op == "count" and metric)
    ):
        raise HTTPException(
            400, "Choose an existing group and a numeric measure, or count rows."
        )
    expr = funcs[op] + "(" + ("*" if op == "count" else ident(metric)) + ")"
    with engine() as con:
        con.read_parquet(str(file_for(key))).create_view("dp_source")
        total = con.execute(f"SELECT {expr} FROM dp_source").fetchone()[0]
        chart = []
        if group:
            axis = ident(group)
            chart = con.execute(f"""SELECT left(cast({axis} as varchar),100), {expr}
                FROM dp_source GROUP BY {axis} ORDER BY 2 DESC NULLS LAST, 1 LIMIT 8""").fetchall()

        def number(n):
            if n is None or not math.isfinite(float(n)):
                return None
            return n if isinstance(n, int) else float(n)

        return dict(
            op=op,
            metric=metric,
            group=group,
            total=number(total),
            points=[["(missing)" if k is None else k, number(n)] for k, n in chart],
        )
