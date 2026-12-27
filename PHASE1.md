# DataPilot AI · Phase 1

This preview extends main at 3a5fcd6. The classic app is intact. The new React studio adds disk-backed analysis. Each interface has its own datasets.

## Run on Windows

1. Extract the ZIP into a fresh folder. Keep its files together. Stop the v1 server first if it uses port 8765.
2. Double-click Start_DataPilot_v2.bat. The first run needs internet for packages. It creates .venv2 and prefers 64-bit Python 3.12. The release ZIP includes compiled React files, so Node and Docker are optional for this path.
3. Open http://127.0.0.1:8765/studio/ if the browser did not open. Leave the terminal running. Stop with Ctrl+C.
4. Choose **Create demo dataset**. The expected row count is 1,000,000. The sum of sales is 2,899,500,000. Change the group to category and press Run. Reload and confirm the dataset remains.
5. Import examples/retail_orders.csv. Check for 1,487 rows. The sample includes 12 duplicates and 36 blank values. The raw Sales total rounds to 3,600,436.84.
6. Open **Live feed** to fetch the public NYC Citi Bike station status and information feeds. Updates are snapshots while the tab is open. The app waits at least 60 seconds between upstream checks and shows the source timestamp. No Kafka broker is involved. Source and terms are linked at https://citibikenyc.com/system-data.
7. Open **Classic v1** for the original cleaning, local chat and model comparison tools. Upload small files separately there. Classic retains its original 8 MiB and 50,000 row caps.

## Integrate into the existing Git checkout

The ZIP includes a patch outside the app folder. It adds only Phase 1 changes to the original commit. Do this in a clean clone of your GitHub repository after checking your working tree. If you have local edits, commit them separately first. If a branch or tag already exists, check it instead of overwriting it.

Save the patch in Downloads or adjust its path below. In PowerShell, from your existing Git checkout, run the commands one at a time. Stop if any command fails.

```powershell
git status --short
git rev-parse --short HEAD
# Expect no changes and 3a5fcd6 for the original release
git tag v1.0.0 3a5fcd6
git switch -c develop
$patch = Join-Path $HOME 'Downloads\DataPilot-Phase1.patch'
git apply --check $patch
git apply --index $patch
git diff --cached --stat
git commit -m "Add local DataPilot analytics studio and optional live and AI connectors"
```

The patch excludes generated frontend files. Install Node.js 22.12+ or 24 and npm for a build from source. The Windows launcher runs npm ci and npm run build if the compiled interface is absent. Confirm the app and tests work before publishing. To publish your new branch and original release tag yourself, use `git push -u origin develop` and `git push origin v1.0.0`. Main remains unchanged.

## Developer setup

If needed, read scripts/check_windows.ps1 or run it in PowerShell to list installed tools, RAM and disk space. It makes no configuration changes.

```powershell
py -3.12 -m venv .venv2
.\.venv2\Scripts\python.exe -m pip install -r backend\requirements.txt
Set-Location frontend
npm ci
npm run build
Set-Location ..
.\.venv2\Scripts\python.exe -m unittest discover -s tests -v
.\.venv2\Scripts\python.exe run_v2.py
```

Rebuild the frontend after editing TypeScript. For a different port, run `.\.venv2\Scripts\python.exe -m uvicorn backend.main:app --port 8776` and visit http://127.0.0.1:8776/studio/. On Linux use python3.12 -m venv .venv2 and .venv2/bin/python.

## Optional OpenAI connection

Copy .env.example to .env only if .env does not exist. Edit .env locally and set OPENAI_API_KEY to your own project key. Select a Responses API model that supports strict JSON Schema in OPENAI_MODEL. Restart the server. The key stays in the Python service. Do not paste it in chat, use a frontend variable or commit .env. API billing is separate from ChatGPT.

Try "What are total sales by region?" with the synthetic demo. The API receives the question and field names and types. Check them for confidential content first. Only click Ask OpenAI when you intend to send these. DuckDB calculates the result from an allowlisted plan. Check the operation and fields in the controls. The preview supports count, sum, mean, min and max with one optional grouping. AI can misread a request. Filters, joins, multi-step agents and arbitrary SQL are outside this version. Local controls require no API key. A configured key enables the button but does not verify account access.

## Storage and laptop limits

- Start with 10–100 MB on an 8 GB machine. Keep Docker Desktop closed for normal use. Set aside at least 8 GiB free before imports. The limit is 1 GiB of uploaded bytes, with at most 200 fields. Import trusted flat UTF-8 comma-delimited CSV or flat Parquet. Use typed Parquet for identifiers with leading zeroes or precise types. CSV types are inferred. Keep the original files.
- The server streams into a temporary local file and converts to compressed Parquet. SQLite tracks datasets in .datapilot. Imported working copies persist across restarts. Remove deletes a local copy and its catalog entry. Keep .datapilot private. Back up the entire directory with the app stopped.
- DuckDB uses a 512 MB memory setting, two threads, one analysis at a time and up to 3 GB of spill space. These settings do not cap the entire app's RAM or total disk use. Large groups and high-cardinality text can exceed available resources. Group by category or region before trying unique IDs.
- The optional command `.\.venv2\Scripts\python.exe scripts\benchmark.py` runs a disposable local server on port 8773 and generates about 1 GiB of repetitive CSV data. Use the default SQLite configuration only. The expected sum is 3,975,000,000 across 26,500,000 rows. Compression and performance will differ on real datasets.
- This is a local single-user app. Keep it on loopback. It does not implement hosted authentication or tenant isolation.

## Optional Docker services

SQLite is the default. PostgreSQL is an alternative metadata catalog. Redis only provides a connectivity check in this release. No task queue is required.

1. Install backend/optional.txt in .venv2, and start Docker Desktop.
2. In .env set POSTGRES_PASSWORD to a fresh, long random alphanumeric value. Use the same value in DATABASE_URL=postgresql+psycopg://datapilot:YOUR_PASSWORD@127.0.0.1:55432/datapilot. Optionally set REDIS_URL=redis://127.0.0.1:56379/0.
3. Run `docker compose up -d` and `docker compose ps`. When PostgreSQL is healthy start DataPilot. Migration 001 initializes the catalog on startup. A new database has its own catalog. Datasets are not copied between SQLite and PostgreSQL. Leave the original files in place.
4. To return to lightweight mode, stop the app, clear DATABASE_URL and REDIS_URL, run `docker compose down` and restart the app. Do not delete volumes that hold data you need.

## Verification and scope

The release was exercised on Linux with Python 3.12 and Chromium. Hosting, native Windows launch, optional Compose services and a billed OpenAI call were not tested. The OpenAI adapter uses simulated responses in the tests. The next useful engineering step is persisted cleaning recipes and out-of-sample evaluation for the large-data workflow.
