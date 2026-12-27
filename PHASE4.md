# DataPilot AI · Phase 4

## 1. Choose an integration path

**Existing project** — Use `DataPilot-Phase4.patch`. It starts at stock Phase 3 commit `0e619fd770ddd094fe55b1124cfb33e55bed73d5`. The patch adds a local compiler, a short-lived query worker, a consent and approval API, a Chat with data tab, tests and this guide. It contains no generated assets, secrets, saved data or database migrations. Rebuild the frontend even if an older `dist` folder exists.

**Separate trial** — Extract `DataPilot-AI-v2-Phase4.zip` into a new empty directory outside your repository. It includes the Phase 3 ZIP layout with the five known fixes, Phase 4 source and compiled Studio assets. Keep your own edits and data in their original locations. Open the extracted DataPilot-AI folder and start `Start_DataPilot_v2.bat`. The first launch installs Python dependencies. Skip patch application for this copy. Use a blank local configuration as described in step 3 if you have environment variables configured globally.

## 2. Check and apply in an isolated worktree

Stop any running DataPilot process first. Back up your local catalog and saved files together before adopting a new build. In PowerShell at your repository root, check that HEAD already contains Phase 3.

```powershell
git status --short
git log -3 --oneline
git ls-tree -r --name-only HEAD -- backend/eda.py frontend/Eda.tsx tests/test_phase3.py
git diff --stat
git diff --cached --stat
```

Confirm that all three Phase 3 files appear. A worktree begins at the selected commit. Uncommitted changes, ignored files, local credentials and untracked datasets stay in the original folder. If your fixes or Phase 3 only exist in working files, first make a reviewed local commit of the relevant source files on a local branch, or manually bring just those edits into a separate review copy. Never stage the whole project indiscriminately.

```powershell
$patch = (Resolve-Path "$HOME\Downloads\DataPilot-Phase4.patch" -ErrorAction Stop).Path
$root = git rev-parse --show-toplevel
$tree = Join-Path (Split-Path $root -Parent) "DataPilot-Phase4-review"
git worktree add -b review/datapilot-phase4 "$tree" HEAD
if ($LASTEXITCODE -ne 0) { throw "Choose an unused folder and branch." }
Set-Location -LiteralPath $tree -ErrorAction Stop
git apply --check --index "$patch"
if ($LASTEXITCODE -ne 0) { throw "Stop here and use the merge guide below." }
git apply --index "$patch"
if ($LASTEXITCODE -ne 0) { throw "Inspect git status before continuing." }
git diff --cached --check
git diff --cached --stat
git diff --cached -- backend/main.py backend/phase2.py backend/providers.py frontend/main.tsx
```

Expect 14 paths including this document. Git stages only the incremental patch in the new worktree. Review every staged change before committing. If your Phase 3 ZIP is a standalone folder without Git history, make a disposable copy containing only its source files, including the ignored sample CSVs. Initialize a local Git repository and commit that reviewed baseline there before applying. Alternatively use the separate Phase 4 trial.

### Merge guide

If the check fails, inspect `git apply --check --verbose --index "$patch"` and compare the named sections in VS Code. Keep the original checkout intact. Avoid forcing application, resetting changes, using `--reject` or copying the ZIP over the checkout. In the review tree, merge just the new definitions and call sites manually and stage the reviewed files. Do the same for any colliding new path. The hunk positions below refer to the stock base.

| Existing file and original lines | What to merge |
|---|---|
| backend/main.py · 8, 131 | Remove the old immediate AI route and unused Field import. Include chat_router once before the Classic catch-all. Keep trusted hosts, X-DataPilot header, no-store middleware, lifespan, EDA, Phase 2 and both mounts. |
| backend/providers.py · 1 | Remove the obsolete plan function and its unused imports. Keep the existing live feed and any unrelated integrations. The chat router owns the previous /api/ai path. |
| backend/phase2.py · 12, 259 | Add a strict per-request consent field for the existing AI advice action. Preserve cleaning logic, export, versioning and removal. |
| frontend/Cleaning.tsx · 376 | Ask for confirmation before each advice call. Send consent only after confirmation. |
| frontend/main.tsx · 18, 178, 192, 303, 359, 515, 524, 548 | Import Chat. Keep manual Explore summaries. Replace immediate Ask OpenAI with Open chat. Add the chat tab and pass the selected dataset, API function and AI status. Key Chat by dataset ID so switching versions resets state. Preserve Explore, EDA and cleaning navigation. |
| tests/test_phase2.py · 203, 213, 222 | Update the mocked advice calls and test denial before any outbound call. Keep your local fixture path. |
| tests/test_studio.py · 1, 86 | Test the legacy route through disclosure, explicit generation, SQL approval and the original sales total. |

New paths are `backend/chat.py`, `backend/chat_sql.py`, `frontend/Chat.tsx`, `frontend/chat.css`, `tests/test_phase4.py`, `scripts/verify_phase4_ui.py` and `PHASE4.md`.

**Preserve all five local fixes.** Keep V1 under `backend/app` with `from backend.app.main import app as classic`. Keep `data/sample/retail_orders.csv` and its local references. Deletion must still go through `phase2.remove(key)` exactly once. Keep your parameterized DuckDB SQL `read_csv(?, header=true, delim=',', strict_mode=true, sample_size=50000)` with a separately bound path. The patch leaves the CSV reader, Classic files, fixture and deletion code alone. It does not retrofit these differences into stock Phase 3.

## 3. Install and build for Windows

Use Python 3.12 and Node 22.12+ with npm. The existing backend requirements include DuckDB 2.0.1, FastAPI, Pydantic 2, SQLAlchemy, HTTPX, Uvicorn and python-dotenv. The frontend reuses React, TypeScript, Vite and lucide-react. No new runtime packages, service, API key or npm lockfile changes are required. Playwright is optional for browser checks.

In a fresh PowerShell window inside the review folder, avoid inheriting external integrations or a live catalog. The variables below affect only this process and its children. Use a fresh review folder without an existing `.env`. The app automatically loads a project `.env` if present.

```powershell
Remove-Item Env:OPENAI_API_KEY, Env:GROQ_API_KEY, Env:DATABASE_URL, Env:REDIS_URL -ErrorAction SilentlyContinue
$env:DATAPILOT_HOME = Join-Path $PWD.Path ".datapilot"
py -3.12 -m venv .venv2
if ($LASTEXITCODE -ne 0) { throw "Install Python 3.12 with the Windows launcher." }
$python = Join-Path $PWD.Path ".venv2\Scripts\python.exe"
& $python -m pip install -r backend\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
& $python -c "import duckdb; print(duckdb.__version__)"
Push-Location frontend
try {
    npm.cmd ci
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
} finally { Pop-Location }
```

Use the same PowerShell window for the commands below. Keep at least 8 GiB free on the project drive for the earlier import guard. The two existing launchers remain unchanged. The Studio launcher reuses an existing build, which is why a manual rebuild matters for a patched checkout.

## 4. Run tests before opening your data

```powershell
& $python -m unittest discover -s tests -p "test_phase4.py" -v
if ($LASTEXITCODE -ne 0) { throw "Phase 4 checks failed." }
& $python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Regression checks failed." }
```

Expect 16 Phase 4 tests and 57 total. The tests create temporary synthetic catalogs and use mocked model calls. They cover strict schema validation, unsupported SQL, file and network attempts, another saved file, escaped identifiers, bound strings, missing or reused consent, token tampering, deletion, changed versions, expiry, provider failures, worker timeout, result limits and privacy.

Optional Chromium checks use an isolated loopback server and synthetic fixtures. Installation downloads Playwright and Chromium. Run each from the repository root with the frontend already built.

```powershell
& $python -m pip install playwright
& $python -m playwright install chromium
& $python scripts\verify_phase2_ui.py
& $python scripts\verify_phase3_ui.py
& $python scripts\verify_phase4_ui.py
```

## 5. Try a local question

```powershell
& $python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765 --workers 1
```

1. Open [Studio](http://127.0.0.1:8765/studio/) and choose **Create demo dataset**. [Classic](http://127.0.0.1:8765/) remains at the root.
2. Select the saved demo and open **Chat with data**. Enter `sum sales by region where category = Home`.
3. Click **Preview local SQL**. Check the dataset ID, `SUM`, region grouping, `WHERE`, the `?` placeholder and `["Home"]`. Click **Cancel** to verify no answer appears.
4. Preview again and choose **Approve & run locally**. The leading group is East with 159,750,000. Try `count rows` for 1,000,000 or `sum sales` for 2,899,500,000.
5. Edit the last question or choose a new one. Changing tabs or saved versions clears the displayed conversation. Use **Clear history** to clear answers explicitly. Each question stands alone. This keeps prior results out of later model requests.
6. Verify **Explore**, **Clean & profile**, **EDA & charts** and Classic. Press Ctrl+C in PowerShell to stop the server.

## 6. Optional AI and data disclosure

For a real Phase 4 request, use a local, ignored `.env` in the project root. Keep any existing values and first verify `git check-ignore .env`. Set `GROQ_API_KEY` locally and optionally set `GROQ_MODEL` to a Groq model supporting Responses and structured JSON; the default is `openai/gpt-oss-20b`. Restart the loopback server. Keep the key out of browser code, prompts, screenshots, Git and support logs. Phase 2 cleaning and Phase 3 EDA also use `GROQ_API_KEY`.

1. Ask a question such as “Which two regions have the highest total sales for Home orders?”
2. **Review Groq request** prepares the exact JSON locally. Inspect the question, all selected column names and base types, model, instructions and response schema. Names and values typed into the question can be sensitive. Cancel if anything should stay local.
3. **Send once to Groq** authorizes one request to `https://api.groq.com/openai/v1/responses`. The server adds its authorization header. Normal network metadata accompanies the call. No saved rows, samples, results, previous turns, filenames, dataset IDs or paths are automatically added. Groq Responses does not support the `store` option; provider terms and retention policies apply and charges are possible. There is no automatic retry or alternate provider.
4. The response is an untrusted structured plan. Review the locally compiled SQL, parameter order, grouping and limit. Only **Approve & run locally** starts the worker. Verify the interpretation since a valid plan may answer the wrong question. Results remain local. A fresh request needs fresh consent and approval.

**API compatibility.** The old `POST /api/ai/{key}` now aliases the disclosure step. It can no longer contact Groq or return an immediate calculation. Existing direct clients must use the sequence below. Phase 2 AI advice now requires `{"consent":true}` for each call and discloses field names, types, flags and aggregate counts. Phase 3 retains its own opt-in chart suggestions. Classic and manual Explore tools remain separate.

All Studio requests use the existing `X-DataPilot: local` header. Under `POST /api/chat/{key}/` the suffixes are as follows.

| Action | JSON body | Effect |
|---|---|---|
| local | `{"text":"count rows"}` | Create a local SQL review |
| disclose | `{"text":"Which region leads in sales?"}` | Return the exact provider body and a single-use disclosure token |
| generate | `{"token":"<disclosure token>","consent":true}` | Send that body once and return a new SQL review token |
| execute | `{"token":"<review token>","approved":true}` | Execute the reviewed statement against the same saved version |
| cancel | `{"token":"<pending token>"}` | Drop the pending request for this key |

No route accepts SQL, a file path or a replacement plan as an execution input. A token is an opaque local capability. Keep it private. Reissuing a question, switching tabs or closing a browser cannot retract an already sent request.

## 7. Limits and operational boundaries

- One read-only aggregation over all matching rows. No sampling. Supported operations are row count, distinct non-null count and numeric sum, mean, minimum or maximum. One optional group, up to three AND filters, ascending or descending sorting by aggregate and deterministic group tie-breaking. Local patterns allow one equality filter. AI can also propose comparisons and null tests. Multi-table joins, raw SQL, arbitrary functions, CTEs, modifications and forecasts are outside this grammar.
- The model selects typed fields and operations. The server checks exact catalog membership, quotes identifiers and binds values. It parses one SELECT, stores the review in memory, then recompiles and checks the exact statement and parameters again in the worker. The parser alone is insufficient as an access policy. The closed compiler and the single scoped view enforce the boundary.
- Each ticket lasts 180 seconds, is single use and is bound to its stage, dataset ID, schema and file metadata. The server keeps at most 64 pending entries. Expired entries are invalid and cleaned lazily on use or the next issue. Restart clears tickets. Run a single process. A busy, expired, invalid, cancelled or changed review may require a new preview.
- The worker uses an in-memory DuckDB connection, a locked configuration, one thread and a 256 MB DuckDB memory setting. Temp spill, automatic extension loading and installation, Python replacement scans and general external access are disabled. Only the backend-selected saved Parquet path is allowed to load the dataset view. The child receives no API key or database URL. A subprocess deadline of 8 seconds stops slow SQL. A separate 25-second HTTPX timeout applies to individual model network operations.
- Up to 100 grouped rows and two columns. Defaults are 20 groups or one scalar. Group labels longer than 256 characters are visibly shortened after grouping. The worker rejects JSON over 64 KiB and non-finite numeric results. Large integers and decimals can appear as strings for precision. NULL means an undefined value. Count returns zero for no matches. A small output limit does not make a high-cardinality aggregation cheap.
- The DuckDB memory setting does not cap total process RAM. The worker is process isolation, without an OS sandbox. Use trusted local storage and a single-user desktop. Keep the server on loopback. The local header is not user authentication. A hostile process with access to the machine, direct modifications of saved files or public multi-user hosting are outside this design. Do not share a live data directory across processes.

## 8. Adopt or leave the review branch

After verification run `git diff --cached --check` and `git status --short`. Only commit reviewed source, tests and documentation. For example, use `git commit -m "Add reviewed, dataset-scoped Phase 4 data chat"` in the review worktree. Keep working there or merge the reviewed branch into your intended local branch once its working tree is clean. If the original branch still points to the same base, `git merge --ff-only review/datapilot-phase4` will refuse divergent history. Preserve unrelated edits and resolve differences manually if it refuses. No push or deployment is needed.

To abandon the trial, stop its server and return to your original checkout. If already merged, use a reviewed local revert of just the Phase 4 commit on a clean branch and rebuild the frontend. Keep catalogs and saved files intact.
