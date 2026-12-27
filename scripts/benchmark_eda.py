"""Exercise a repeatable read-only analysis using an isolated synthetic dataset."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        os.environ.update(
            DATAPILOT_HOME=temp, DATABASE_URL="", REDIS_URL="", OPENAI_API_KEY=""
        )
        from backend import eda, store

        store.migrate()
        path = Path(temp) / "orders.parquet"
        n = int(os.getenv("DP_EDA_ROWS", "1000000"))
        if not 10000 <= n <= 10000000:
            raise ValueError("Use 10,000 to 10,000,000 rows.")
        with store.engine() as c:
            c.sql(f"""select i order_id, i%11 region_number, (i*7)%5500 sales,
                case when i%10=0 then null else i%5 end quantity,
                date '2025-01-01' + cast(i%365 as int) order_date,
                ['Web','Store','App'][i%3+1] sales_channel from range({n}) t(i)""").write_parquet(
                str(path)
            )
        key = store.ingest("benchmark", path)["id"]
        try:
            start = time.monotonic()
            result = eda.report(key, 0)
            elapsed = time.monotonic() - start
            assert result == eda.report(key, 0)
            assert result["rows"] == n and result["analyzed"] == 10000
            assert result["missing"] == (n + 9) // 10
            assert len(eda.scatter(key, 1, 2, 0)["points"]) == 400
            print(
                f"PASS: {n:,} rows, {result['missing']:,} actual missing cells, 10,000 sampled rows, 400 plot points."
            )
            print(
                f"Identical reports on repeat. First report {elapsed:.2f}s. {len(json.dumps(result, allow_nan=False)):,} JSON characters."
            )
        finally:
            store.db.dispose()


if __name__ == "__main__":
    main()
