# DataPilot AI · Phase 2 integration and verification

**Base:** the supplied DataPilot-AI-v2-Phase1.zip, source revision `778dd1deefb5cb577e5773388f9c94a286f61c90`. A local commit made from the Phase 1 patch may have a different ID. Use the commit containing your Phase 1 files. A V1-only checkout needs Phase 1 first.

## Choose a safe installation path

**Try the prebuilt ZIP.** Extract the entire archive into an empty folder outside your repository. Stop the previous server using port 8765. Open DataPilot-AI and double-click Start_DataPilot_v2.bat. The first run downloads Python packages. Open http://127.0.0.1:8765/studio/. This copy includes a production frontend build. It does not include a virtual environment, private .env, catalog or API key. The original Start_DataPilot.bat still opens Classic V1.

**Integrate the patch.** Use the procedure below from a PowerShell window in your existing Git repository. The isolated worktree starts from a *committed* Phase 1 snapshot. Staged, unstaged, ignored and untracked work stays in the original folder. No force, stash, reset, automatic merge or publication is needed.

### 1. Check the base and create a separate worktree

Save DataPilot-Phase2.patch in Downloads. Check your current commit first.

```powershell
git status --short
git log -4 --oneline
git ls-tree --name-only HEAD -- backend/main.py frontend/main.tsx PHASE1.md
```

The last command should list all three files. If Phase 1 exists only as uncommitted files, use a fresh copy of the Phase 1 ZIP as described below, or finish a reviewed Phase 1 commit first. If your Phase 1 commit is on a different branch, substitute its branch or commit for HEAD in the next block. Choose unused worktree and branch names.

```powershell
$patch = (Resolve-Path "$HOME\Downloads\DataPilot-Phase2.patch" -ErrorAction Stop).Path
$work = Join-Path (Split-Path (git rev-parse --show-toplevel) -Parent) 'DataPilot-Phase2-review'
git worktree add -b feature/phase2-review "$work" HEAD
if ($LASTEXITCODE -ne 0) { throw "Choose a new branch and empty path." }
Set-Location -LiteralPath $work -ErrorAction Stop
git apply --check --index "$patch"
if ($LASTEXITCODE -ne 0) { throw "Stop. Review the conflicting Phase 1 files." }
git apply --index "$patch"
if ($LASTEXITCODE -ne 0) { throw "Stop. Check git status." }
git diff --cached --check
git diff --cached --stat
git diff --cached -- backend/main.py frontend/main.tsx
```

Only backend/main.py and frontend/main.tsx receive edits. All other changes add new files. Git checks all hunks and existing-path collisions before applying. If a check fails, leave the original folder intact. Compare the two integration files with their counterparts in the standalone ZIP and port only the needed hooks to a fresh review branch. Never extract the ZIP over local changes.

**Starting with an unpacked Phase 1 release outside Git:** extract a second clean Phase 1 copy to a new folder, enter its DataPilot-AI folder, and use `git apply --check "$patch"` followed only on success by `git apply "$patch"`. Omit --index outside a Git checkout. Rebuild the frontend even if frontend/dist already exists.

### 2. Build and test the patched source

Use 64-bit Python 3.12, Node.js 22.12+ or 24, npm and Git. Phase 2 uses existing dependencies. React assets are generated locally from the existing lockfile. Run one block at a time and stop on any error.

```powershell
py -3.12 -m venv .venv2
.\.venv2\Scripts\python.exe -m pip install -r backend\requirements.txt
Push-Location frontend
npm ci
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm install failed" }
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Build failed" }
Pop-Location
.\.venv2\Scripts\python.exe -m unittest discover -s tests -v
.\.venv2\Scripts\python.exe run_v2.py
```

A fresh worktree normally uses its own .datapilot folder. Make sure DATABASE_URL and DATAPILOT_HOME do not point to your real catalog during testing. To isolate them in the current PowerShell session before launching, use the following commands.

```powershell
$env:DATAPILOT_HOME = Join-Path (Get-Location) '.datapilot'
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
```

Leave .env absent in the review copy. Test with local SQLite and Docker closed. A port conflict can be avoided with `.\.venv2\Scripts\python.exe -m uvicorn backend.main:app --port 8776` and http://127.0.0.1:8776/studio/.

### 3. Verify by hand

1. Import examples/phase2_practice.csv and open **Clean & profile**. Expect 16 rows, three missing cells, one duplicate copy and a 95.5 score.
2. Tick **Remove exact duplicate rows**. In City choose **Trim**, **Constant** and enter Unknown. Set Quantity to **Auto** and Sales to **Median**.
3. Set OrderDate to **Date · D-M-Y**. Preview first with invalid conversion disabled. Expect a refusal for one invalid value. Check **Invalid → null** only after reviewing this.
4. Under **Fuzzy duplicate review** choose City and **Find similar values**. Select only Hyderbad → Hyderabad. It has one matching row pattern. Run Isolation Forest on Quantity and Sales. Inspect flagged values.
5. Choose **Preview changes**. The preview has 14 rows, one missing date, zero duplicate copies and a score of 99. The 95,000 sale stays in the data. Choose **Save as new version**.
6. Check **Undo** returns 16 rows, **Redo** returns 14, and **Explore** queries the chosen version. Reload, reopen cleaning and inspect the saved recipe. Starting again from a previous version creates a branch. The history menu lists all saved branches.
7. Download CSV, Parquet and the Python recipe from the cleaned version. Choose **Original** and download its Parquet too. Rename the downloaded script and original file to recipe.py and original.parquet in a separate working directory. From the project folder use the appropriate paths, for example:

```powershell
.\.venv2\Scripts\python.exe "$HOME\Downloads\recipe.py" "$HOME\Downloads\original.parquet" "$HOME\Downloads\replayed.parquet"
```

Use a new output path. The generated script needs DuckDB 2.0.1 and includes all fitted steps from the original to the selected version. It needs no running server. Review the script before running it, keep it private, and compare values and types without relying on row order. Use the exact original Parquet exported by Studio.

### 4. Optional automated checks

```powershell
.\.venv2\Scripts\python.exe scripts\benchmark_cleaning.py
.\.venv2\Scripts\python.exe -m pip install playwright
.\.venv2\Scripts\python.exe -m playwright install chromium
.\.venv2\Scripts\python.exe scripts\verify_phase2_ui.py
```

The benchmark uses one million synthetic rows by default. For five million run `$env:DP_BENCH_ROWS='5000000'` before the benchmark. Keep at least 8 GiB free. Both scripts use isolated temporary catalogs. The optional browser test opens its own loopback port.

### 5. Review, commit and recover

In the review worktree run `git diff --cached --stat`, inspect the staged files and run `git commit -m "Add Phase 2 profiling and versioned cleaning"` when satisfied. Run `git rev-parse HEAD` to record the commit. Publishing and merging are separate decisions. Keep using the review worktree until the original folder is clean and your own changes are safely committed. Resolve any later integration conflicts through normal Git review.

Before using real data, stop all servers and back up the whole original .datapilot directory, including Parquet files, plus the database separately if using PostgreSQL. Migration 002 adds a clean_versions table and a schema revision. Existing imports stay readable. Every saved copy also appears as an ordinary Phase 1 dataset. Run one server per data directory. Avoid opening a migrated catalog in an older build that lacks version deletion protection. To roll back, reopen the untouched Phase 1 worktree with its untouched catalog or a **separate** restored copy of the pre-upgrade backup. Keep the newer directory for recovery.

## Methods and limits

- The score is 100 × (0.70 × complete cell fraction + 0.30 × distinct row fraction). It does not measure business accuracy. Missing includes nulls, whitespace-only text and nonfinite floating point values. Distinct counts per column are estimates. IQR flags use 1.5 times the interquartile range past either quartile. Quartiles are approximate above 50,000 rows.
- Explicit label replacements precede trimming, type conversion, optional full-row deduplication and imputation. Filling can create new duplicates. Recheck the comparison. Mean and median produce double values, mode ties use the lowest sorted value, and Auto selects median for numeric columns or mode otherwise. Entirely missing columns need an explicit constant. Date formats accept slashes or hyphens. A failed conversion requires explicit permission to introduce nulls. Phase 1 type inference may already have lost leading zeroes. Use typed Parquet for identifiers.
- Fuzzy matching is a review aid for one text field. It ranks normalized Python SequenceMatcher similarities among up to 250 frequent labels and shows up to 40 pairs. Matching contexts check up to 5,000 rows for identical other fields. An accepted replacement applies to the whole column. The operation never automatically deletes fuzzy pairs. Avoid merging by name alone.
- Isolation Forest uses at most 5,000 complete numeric rows across one to eight fields, 80 trees and seed 42. Negative decision scores are flagged for review. The UI shows up to 12 examples. Neither detector removes data.
- A temporary preview expires after 20 minutes. Preview changes are discarded when navigating away. The saved version uses the exact preview file. Parents cannot be deleted while child versions exist. Each version consumes disk. Download links expire after three minutes and are single-use. CSV export prefixes apostrophes on formula-like strings. Use Parquet for typed and lossless values. Local storage, the catalog and recipes can contain sensitive values.
- Local recommendations use deterministic checks. Optional **Get AI advice** requires OPENAI_API_KEY in the backend's private .env and a model available to your account. Only clicking that button sends column names, types and aggregate statistics for cleaning recommendations. No sample rows, values or file paths are included in that request. AI advice is displayed as text and never runs a transformation. Use nonsensitive column names. Keep .env out of Git. API usage may incur charges.
- DuckDB retains the 512 MB setting, two threads and 3 GB spill setting. These are not whole-process limits. Profile and exact duplicate scans can be expensive for wide or high-cardinality tables. Tests use synthetic data. This is a local, single-user application.
