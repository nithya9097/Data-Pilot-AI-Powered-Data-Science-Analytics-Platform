# DataPilot AI · Phase 3

## 1. Choose an installation path

**Existing project with local fixes:** use DataPilot-Phase3.patch. This incremental patch starts from stock Phase 2 commit `75136338faab4127d73b9c56f08f2584e8cc66a6`. Only the two Studio integration files receive edits. The new EDA engine reads saved Parquet through the existing store. The patch leaves your existing classic layout, imports, CSV ingestion, data fixtures, deletion, launchers, dependency files and catalog schema alone.

**Independent trial:** extract DataPilot-AI-v2-Phase3.zip into a new empty directory outside your checkout. It contains compiled assets and a reconstruction of the five local integration details below. It cannot contain any other changes made on your computer. Do not copy this tree over your working files. Do not apply the patch a second time. Open the DataPilot-AI folder and double-click Start_DataPilot_v2.bat. The first run installs Python packages. With the old server stopped, browse to http://127.0.0.1:8765/studio/. Classic V1 remains at the root. Start_DataPilot.bat runs Classic on its own.

**Stock Phase 2 users:** applying just the incremental patch retains the original layout and original CSV reader. If that reader produces zero rows on your setup, use your fixed local checkout or the independent ZIP. No fallback to a different CSV reader is introduced by EDA. The standalone ZIP already has the parameterized reader.

## 2. Keep your own changes safe

Run PowerShell at the root of the local Phase 2 Git checkout. Save the patch in Downloads. Do not use a patch from an earlier phase. Run the following commands in order, checking the output at each step.

```powershell
git status --short
git log -3 --oneline
git ls-tree --name-only HEAD -- backend/main.py frontend/main.tsx backend/phase2.py
git diff --stat
git diff --cached --stat
```

Verify that the selected commit contains Phase 2. A worktree starts from the specified commit. It leaves staged files, working edits, untracked files and ignored secrets where they are. If the local fixes exist only in uncommitted files, they will stay safe but will not appear in this worktree. Use a commit that already includes the fixes, or port only those reviewed changes into the new review tree before testing. Keep a backup of the original data directory and database. Never use a live catalog for these checks.

```powershell
$patch = (Resolve-Path "$HOME\Downloads\DataPilot-Phase3.patch" -ErrorAction Stop).Path
$tree = Join-Path (Split-Path (git rev-parse --show-toplevel) -Parent) 'DataPilot-Phase3-review'
git worktree add -b review/datapilot-phase3 "$tree" HEAD
if ($LASTEXITCODE -ne 0) { throw "Choose an unused folder and branch." }
Set-Location -LiteralPath $tree -ErrorAction Stop
git apply --check --index "$patch"
if ($LASTEXITCODE -ne 0) { throw "Stop. See the hunk map before merging." }
git apply --index "$patch"
if ($LASTEXITCODE -ne 0) { throw "Stop and inspect git status." }
git diff --cached --check
git diff --cached --stat
git diff --cached -- backend/main.py frontend/main.tsx
```

A check failure is a reason to review the named hunk. Avoid force, reset, stash, reject files or automatically accepting incoming versions. Leave the original checkout untouched. For a manual merge, add only the new files whose paths are free, then use the map below in your review tree. The incremental patch is plain text. Open it in VS Code to see the exact changes. Recheck the staged diff and rerun the tests.

## 3. Hunk map and local compatibility

There were **zero conflicting hunks** against both the exact Phase 2 base and a test checkout that reproduces the reported fixes. Your actual unshared edits may introduce additional conflicts. The four existing-file hunks refer to stock Phase 2 locations.

| File and original hunk | If Git reports a conflict |
|---|---|
| backend/main.py near 145 | Import the new EDA router and call app.include_router(eda_router) once before the catch-all Classic mount. Retain Phase 2 registration, local API header middleware, trusted hosts, CSP, startup migrations and both mounts. |
| frontend/main.tsx near 17 | Import Eda from ./Eda beside Cleaning. Preserve other imports. |
| frontend/main.tsx near 357 | Add the EDA view state in App or extend your local tab selection state. Keep version selection and persistence. |
| frontend/main.tsx near 513 | Add EDA & charts beside Explore and Clean & profile. Render Eda with key and id set to the selected saved dataset ID, the existing api helper and the AI availability flag. Keep the earlier views and their callbacks. |

The seven new files are PHASE3.md, backend/eda.py, frontend/Eda.tsx, frontend/eda.css, scripts/benchmark_eda.py, scripts/verify_phase3_ui.py and tests/test_phase3.py. If a file already exists, compare it manually. Keep local work and combine only the missing definitions. The patch does not replace generated frontend assets. Rebuild from source.

| Local detail | Required merge decision |
|---|---|
| V1 under backend/app | Retain its modules, relative imports and UI paths. Do not move them back to the repository root. |
| Classic app import | Keep `from backend.app.main import app as classic`. The ZIP uses a small root app.py compatibility launcher. |
| Retail sample | Keep `data/sample/retail_orders.csv` and references in your tests, generator and classic loader. The independent ZIP uses this path. Phase 3 tests create their own data. |
| Deletion | Keep the Studio DELETE route calling `phase2.remove(key)` exactly once. EDA never deletes or writes datasets. |
| DuckDB CSV ingest | Retain parameterized SQL `read_csv(?, header=true, delim=',', strict_mode=true, sample_size=50000)` and pass the server-owned path separately. Do not replace your working SQL with the Python CSV relation. |

## 4. Build and start the source version

Use 64-bit Python 3.12, Git, Node 22.12+ or 24, npm and the existing Phase 2 requirements and lockfile. Work in the new review folder. These environment settings isolate local data in this PowerShell session. Keep the review folder free of copied .env files. If your shell injects other application settings, check those first.

```powershell
$env:DATAPILOT_HOME = Join-Path (Get-Location) '.datapilot'
Remove-Item Env:DATABASE_URL, Env:REDIS_URL, Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
py -3.12 -m venv .venv2
.\.venv2\Scripts\python.exe -m pip install -r backend\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Python setup failed." }
Push-Location frontend
npm ci
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm ci failed." }
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Build failed." }
Pop-Location
.\.venv2\Scripts\python.exe -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Review failing tests before continuing." }
.\.venv2\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8776
```

Visit http://127.0.0.1:8776/studio/. Stop with Ctrl+C. Keep the service on loopback. This is a single-user project. No cloud deployment, Docker, new database or API key is required. A pre-existing Phase 2 dist directory can show the old UI until you rebuild.

## 5. Verify locally

1. Create the million-order demo. Choose **EDA & charts**. Expect 1,000,000 saved rows, 10,000 analysis rows, six fields and zero missing cells. Open sales, region and order_date to compare the histogram, ranked counts and time buckets.
2. Choose a coefficient in the heatmap to open its scatter plot. The coefficient uses all complete pairs in the analysis rows. At most 400 points are drawn. A missing coefficient remains undefined.
3. Save page JSON, reopen the same unmodified version and page, and save again. Compare the reports. The download contains field names and local summary values, including top category labels. Treat it as private.
4. Import the retail sample from your existing path. Verify 1,487 rows and 36 missing cells on the original. Save a new version after removing the 12 duplicate copies using Clean & profile. Check that the new EDA reports 1,475 rows, and that undo and redo return to the correct version. Finish or discard any unsaved cleaning preview before leaving that view.
5. Check Classic at http://127.0.0.1:8776/. The earlier Explore and Clean & profile tabs remain available. A saved original with child versions must still reject deletion. The test suite checks this without altering your data.
6. Try a file containing only text or only constant values. The app should explain when a distribution or correlation has no usable input. Phase 1 rejects empty uploads. The tests also handle a defensive zero-row Parquet case.

Run these optional checks from the review folder in a separate PowerShell window with a fresh test environment. The browser scripts use disposable SQLite catalogs and a separate loopback port.

```powershell
.\.venv2\Scripts\python.exe -m unittest discover -s tests -p test_phase3.py -v
$env:DP_EDA_ROWS = '5000000'
.\.venv2\Scripts\python.exe scripts\benchmark_eda.py
.\.venv2\Scripts\python.exe -m pip install playwright
.\.venv2\Scripts\python.exe -m playwright install chromium
.\.venv2\Scripts\python.exe scripts\verify_phase3_ui.py
.\.venv2\Scripts\python.exe scripts\verify_phase2_ui.py
```

The existing Phase 2 browser script must reference the fixture path in your own tree. In the standalone ZIP this reference is already updated. The benchmark expects at least 8 GiB free, defaults to one million rows, and accepts 10,000 to ten million rows. Keep Docker closed on the 8 GB laptop during the first check. After review, use `git diff --cached --stat` and make a local commit only when satisfied. Your original branch remains independent. There is no Phase 3 schema migration. For rollback, stop the test server and return to your unchanged Phase 2 checkout and data folder.

## 6. Analysis contract

- The saved Parquet version is the only data source. GET /api/eda/{key}?page=0 scans the current 24-field page for exact missing counts and the entire saved row count. Pages are zero-based in the API. No correlation crosses pages. Switching pages uses the same seed and positions.
- Missing includes nulls, nonfinite numbers, nonfinite dates and whitespace-only text. EDA does not parse numeric-looking text or ambiguous dates. Convert a field in Phase 2 and save a version to change its type.
- At most 10,000 rows are sampled without replacement using Python random.Random(42) and a single ordered DuckDB scan of physical Parquet positions. Repeatability is for the same saved file, page and software environment. Reimporting or changing physical order may change the sample. Small groups can be missed. The sample limits returned data, not file scanning or total process memory. The inherited DuckDB settings use a 512 MB memory target and 3 GB spill setting.
- Field counts, moments, quartiles, IQR flags, distinct values, category frequencies, time charts and correlations use the analysis rows except for the full missing and row counts above. Numbers use double precision. Sample SD uses n minus one. Histograms have up to 12 bins, left-inclusive with the final endpoint included. The box covers Q1–Q3 and the line covers min–max. The outlier rule uses 1.5 IQR and removes nothing.
- Up to ten category labels are ranked by descending frequency and then lexical order. Text over 96 characters is excluded from category summaries and is not classified as missing solely due to length. Typed dates and timestamps use calendar days, months or year intervals with at most 36 buckets. The chart measures observations, not sales. Dates outside calendar years 1–9999 are excluded from the timeline.
- Pearson analysis uses at most eight varying numeric fields per page, excluding names ending in an ID, UUID, code or key token. It requires at least three pairwise-complete observations and variation in both columns. GET /api/eda/{key}/points takes page, a and b as indices, and returns at most 400 local points for plotting. A high coefficient is not evidence of causation.
- No new runtime dependencies. The module reuses NumPy, DuckDB, FastAPI, Pydantic, HTTPX, SQLAlchemy through the existing catalog, React, TypeScript, Vite and lucide-react. SVG and CSS are bundled locally. Playwright and Chromium are optional test tools.

## 7. Optional AI and privacy

All EDA views, summaries and JSON downloads work offline after setup. The earlier Live feed tab and earlier AI features retain their existing separate network behavior. The EDA tab makes no automatic remote request.

To try the optional chart selector, configure OPENAI_API_KEY and a compatible OPENAI_MODEL privately in the backend environment and restart. Keep the key out of Git and the browser. Expand **Optional OpenAI chart selection**. Review the displayed data and authorize a single request. The API rejects missing or false consent.

The request sends OpenAI the row and sample counts, ordered field kinds and counts of used, distinct and missing observations, candidate chart types and numeric field indices, and rounded strongest absolute correlation if available. The request also includes the configured model name, fixed instructions, output schema, storage preference and authentication. No row content, category labels, filenames, dataset IDs, local paths, field names or raw scatter points are included. Aggregates can still be sensitive and requests can incur costs.

The response can select only an existing candidate index and provide a short textual explanation. The explanation is untrusted display text. It never becomes code or SQL. AI wording and choices can vary. Failed or malformed responses leave local analysis available.
