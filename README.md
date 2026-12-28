# DataPilot AI

## V2 Studio (alpha)

DataPilot AI includes a FastAPI backend and React/Vite Studio for persistent datasets, exploration, versioned cleaning, chat, model comparison and reports. Classic v1 is the earlier in-memory CSV workflow described below.

On Windows, run `Start_DataPilot_v2.bat` and open http://127.0.0.1:8765/studio/ when ready. The launcher creates `.venv2` and installs backend dependencies on first run; if the frontend build is missing, it also needs Node.js 22.12+ and npm. See [PHASE1.md](PHASE1.md) for setup details.

V2 stores its local catalog and dataset files under `.datapilot` by default; `DATAPILOT_HOME` changes that location. The default catalog is SQLite; `DATABASE_URL` can select PostgreSQL. See `.env.example` for optional configuration and keep real secrets out of Git. Back up the catalog and dataset files together.

Phase guides: [PHASE1](PHASE1.md), [PHASE2](PHASE2.md), [PHASE3](PHASE3.md), [PHASE4](PHASE4.md), [PHASE6](PHASE6.md), [PHASE7](PHASE7.md) and [PHASE8 deployment status](PHASE8.md).

## Review notes (2026-12-28)

Staging PostgreSQL connectivity remains unresolved: the App Service TCP test to port 5432 timed out again after the approved firewall correction. The actual outbound source IP and database authentication remain unverified. See [PHASE8.md](PHASE8.md) for status and context.

VS Code reports TS2882 on the `./eda.css` import in `frontend/Eda.tsx:8`; the CSS file exists. This is an editor diagnostic, not a confirmed build failure. The local CLI type-check could not run because `node` was not found on the review terminal's PATH.

An attempted `test_phase5.py` run in the existing `.venv` exited with code 1 after OpenBLAS memory allocation errors, before a unittest result was produced. The test uses synthetic temporary data; this does not establish a dataset defect.

Scope: this review sampled the documentation, launcher, storage, frontend configuration and tests. No full test suite, new frontend build or end-to-end staging run was performed in this review.

## Classic v1

A local Python project for exploring a CSV, cleaning a working copy, asking numerical questions and comparing machine learning models. The example asks whether a retailer can anticipate returns after an order is delivered.

### Windows quick start

1. Extract the entire ZIP to a normal folder such as Documents. Keep the files together.
2. Use 64-bit Python. Python 3.12 is the tested interpreter. If you already have a newer version, try it first. The launcher prefers 3.12 if the Windows Python launcher can find it.
3. Double-click **Start_DataPilot.bat**. On first launch it creates a separate environment in this folder and downloads the packages. No paid account, database server or API key is needed for the main workflow.
4. Wait for the dashboard at http://127.0.0.1:8765. If the browser opens before the server starts, refresh it once. Keep the terminal open. Stop the server with Ctrl+C.
5. Subsequent launches use the installed environment. If you move the project, recreate the environment in its new location.

For manual setup in PowerShell, open the extracted folder in VS Code and choose Terminal → New Terminal.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m backend.app.main
```

This avoids PowerShell activation and keeps the packages separate from Anaconda. If a package fails to install on a newer Python version, install 64-bit Python 3.12 alongside it and use a fresh project folder. Use `py -3.12 -m venv .venv` for the first command. If port 8765 is busy, close the earlier server or use `.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --port 8767` and open http://127.0.0.1:8767.

On Linux or macOS run `python3 -m venv .venv`, then `.venv/bin/python -m pip install -r backend/requirements.txt` and `.venv/bin/python -m backend.app.main`.

### A ten-minute walkthrough

1. **Overview** opens 1,487 synthetic order records. Check the 36 blank cells and 12 duplicate rows. The raw sum of Sales is ₹3,600,436.84. Change the grouping field from Region to Category to compare product categories.
2. **Data quality** → select only **Remove exact duplicate rows** → **Apply selected steps**. The row count becomes 1,475. This assumes identical rows are duplicate imports. In a dataset without order IDs two identical rows could represent separate purchases.
3. **Ask DataPilot** → enter `sum Sales by Region`. The overall figure becomes ₹3,573,979.73. The difference of ₹26,457.11 is the amount counted twice in the original. Blank regions stay visible. Try `average Profit by Category`, `count rows by Channel` and `median Delivery days`.
4. **Data quality** → leave duplicate removal checked and select both fill options. Apply the steps again to see zero blanks. Compare the South total with the earlier result. Filling missing regions with the most frequent region assigns extra sales to that region. For reporting, consider leaving those regions unknown instead. **Restore original** reverses the working edits. **Export CSV** saves the current copy.
5. **Model lab** → keep **Returned** as the target and use **Train & compare**. The default features are Region, Category, Channel, Sales and Delivery days. This models return risk at delivery time. To model risk at checkout, remove Delivery days because this value would still be unknown.
6. For a regression exercise choose **Profit** and use **Sales** and **Category** as predictors. Compare the mean absolute error with the median baseline. Avoid predictors that directly encode the answer.
7. **Import CSV** to repeat the analysis on your own data. Export first. Reloading the page resets the view to the sample.

### How the AI works

- The model lab fits real scikit-learn models locally. Classification compares logistic regression and a random forest with a majority-class baseline. Regression compares ridge regression and a random forest with a median baseline.
- Training starts with the original CSV to avoid learning imputation values from the test set. It removes exact duplicates and rows without a target, then uses a fixed random 80/20 split. Classification uses stratification. The training partition supplies medians, modes, scaling and one-hot category mappings.
- The example run used 1,180 training and 295 test records. Balanced accuracy was 76.69% for logistic regression, 72.25% for the random forest and 50% for the majority baseline. Scores can vary with library versions. In this binary example, balanced accuracy averages recall for returned and retained orders. These synthetic results demonstrate a workflow and do not establish business performance.
- Quick queries use a small rule-based grammar. A question requests one aggregation over all rows, with optional grouping. The result shows the interpreted operation. Numeric blanks are excluded. Count counts rows. Filters, joins, forecasts and causal conclusions are outside this version.
- Optional language support uses an installed Ollama model. Start Ollama, run `ollama list` and choose a locally installed text model that supports structured output. Choose **Ask DataPilot → Local Ollama** and type the exact installed name. Try "Which region leads in total sales?" DataPilot sends the question and column names to the local Ollama service on port 11434. Use a local model and avoid sensitive names and questions. Verify the interpretation because the model can misunderstand. Only a validated aggregation plan is accepted. Pandas computes the values. Generated code is never executed.
- The supplied automated Ollama test simulates a response. See [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) for the API pattern.

### Limits and interpretation

- Use trusted UTF-8 comma-separated input with a header, up to 8 MiB, 50,000 rows, 80 columns and 500,000 cells. Only empty or whitespace-only fields count as missing. Columns with leading zero codes stay text. Normalize currency signs and thousands separators before import.
- The line plot shows up to 24 groups in key order. Prefer ISO dates or sortable fields for trends. The ranking shows up to six groups. The question view shows up to ten. Bars encode absolute magnitude and negative values appear in red. Summary values cover the whole working copy. Display values are rounded. Preview text may be truncated.
- Blank columns stay blank. A statistical flag is a reason to investigate, never an automatic deletion. Text beginning with a possible spreadsheet formula receives a leading apostrophe on CSV export.
- Model lab needs at least 40 usable rows, one to 25 predictors and at most 100 training categories per text predictor. Classification needs 2–20 classes with at least five rows each. Above 10,000 usable rows it draws a reproducible sample. Use independent records. Time series and repeated entities need different validation designs. Choosing a winner on this holdout calls for another independent evaluation before deployment.
- Single-user learning project. Keep the server on loopback. It has no accounts or persistent project store. Original data for up to five recent imports stays in memory until replaced or the process stops. Models are discarded after scoring. Private data and virtual environments should stay out of Git.

### Code map

The files below implement Classic v1. V2 uses `backend/main.py`, `backend/store.py` and the Studio in `frontend/`. The synthetic sample is in `data/sample/retail_orders.csv`.

| File | Responsibility |
|---|---|
| backend/app/main.py | FastAPI routes, local launcher and in-memory CSV sessions |
| backend/app/services/analysis.py | Parsing, profiling, reversible transformations, aggregations and exports |
| backend/app/services/questions.py | Rule-based queries and optional constrained Ollama plans |
| backend/app/services/models.py | Train/test split, feature processing, baselines and model evaluation |
| frontend/public/ | Dashboard markup, styling, charts and user interactions |
| scripts/generate.py | Reproducible generator for the bundled synthetic retail dataset |
| tests/integration/test_app.py | Nine automated checks for the API and analysis logic |
| tests/integration/test_layout.py | Dashboard and static asset smoke check |

Run the tests from the project directory using the same virtual environment.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/integration -v
```

### Next engineering milestones

1. Add a transaction-level audit log and per-column cleaning policies. Test whether missing regions affect rankings.
2. Add group and time-aware validation, cross-validation on training data and a separate final test set. Compare classification thresholds using business costs.
3. Add a supervised workflow that proposes a sequence of analysis steps, validates column availability and asks before changing records. Keep calculation code separate from model output.
4. Track reproducible runs, add a read-only database connector and generate a downloadable analysis report.

The current version supports interactive local analysis. Autonomous multi-agent orchestration, live database connectors and production deployment remain future work.

### Column profile

Data quality reports missing counts and percentages. Numeric columns also show min, Q1, median, mean, Q3, max and 1.5-IQR flag counts. Quartiles use pandas' default linear interpolation; flags do not remove values. Blank or nonnumeric columns omit numeric statistics. Scroll the table horizontally to see all columns.