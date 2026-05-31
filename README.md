# BPMM Project — Travel Declaration Process Mining

Process mining analysis of **domestic** and **international** travel expense declaration event logs from the [BPI Challenge 2020](https://icpmconference.org/2020/bpi-challenge/) (Eindhoven University of Technology).

Designed for the **KLU BPMM course assignment** (2026): analyze both XES logs, compare processes, and produce reports and interactive dashboards.

---

## Clone & replicate (GitHub)

Follow these steps after cloning the repository to reproduce all results on a new machine.

### 1. Clone the repository

```bash
git clone https://github.com/<your-username>/<your-repo>.git
cd <your-repo>
```

**Windows (PowerShell):**

```powershell
git clone https://github.com/<your-username>/<your-repo>.git
cd <your-repo>
```

### 2. Install Python

- **Python 3.10 or newer** (tested on 3.12 and 3.14)
- [Download Python](https://www.python.org/downloads/) if needed
- On Windows, enable **“Add Python to PATH”** during installation

Verify:

```bash
python --version
# or
python3 --version
```

### 3. Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Your prompt should show `(.venv)`.

### 4. Install dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

| Package | Purpose |
|---------|---------|
| `pandas` | Event log analysis |
| `plotly` | Interactive HTML dashboards |
| `matplotlib` | Static PNG charts |

No **pm4py** is required — XES files are parsed with Python’s built-in `xml.etree` module.

### 5. Add the event log files

The `.xes` files are **large (~130k events)** and may not be included in the Git repository. Place both files in the **project root**:

| File | Cases | Events |
|------|-------|--------|
| `DomesticDeclarations.xes` | 10,500 | 56,437 |
| `InternationalDeclarations.xes` | 6,449 | 72,151 |

**Download sources:**

- [BPI Challenge 2020 — full dataset (4TU)](https://data.4tu.nl/articles/dataset/BPI_Challenge_2020/12698448)
- Domestic: `DomesticDeclarations.xes` (or `.xes.gz` — extract first)
- International: `InternationalDeclarations.xes` (or `.xes.gz` — extract first)

Expected layout after download:

```
<repo-root>/
├── DomesticDeclarations.xes
├── InternationalDeclarations.xes
├── analyze_logs.py
├── ...
```

### 6. Run the analysis pipeline

Run all scripts from the project root (with the virtual environment active):

```bash
python analyze_logs.py
python generate_duration_pattern_graphs.py
python generate_bottleneck_graphs.py
```

**Windows (PowerShell) — one-liner:**

```powershell
python analyze_logs.py; python generate_duration_pattern_graphs.py; python generate_bottleneck_graphs.py
```

**Expected runtime:** ~1–2 minutes total on a typical laptop (first run loads and parses both XES files).

### 7. View the outputs

Open the HTML dashboards in any web browser (double-click or drag into Chrome/Edge/Firefox):

| File | Description |
|------|-------------|
| [`output/duration_patterns_dashboard.html`](output/duration_patterns_dashboard.html) | Duration & pattern comparison (6 panels) |
| [`output/bottlenecks_dashboard.html`](output/bottlenecks_dashboard.html) | Bottleneck comparison — domestic, international, combined |

Static PNG charts and CSV tables are written to the `output/` folder (see [Outputs](#outputs) below).

### 8. Verify replication succeeded

Check that these files exist after running the pipeline:

```bash
# JSON / CSV
ls analysis_results.json
ls output/assignment_kpis.csv          # if present from prior runs
ls output/bottleneck_edges_domestic.csv

# Interactive dashboards
ls output/duration_patterns_dashboard.html
ls output/bottlenecks_dashboard.html

# Static charts
ls output/duration_patterns_summary.png
ls output/bottlenecks_combined.png
```

**Windows:**

```powershell
Test-Path analysis_results.json
Test-Path output\duration_patterns_dashboard.html
Test-Path output\bottlenecks_dashboard.html
```

---

## Project structure

```
<repo-root>/
├── DomesticDeclarations.xes              # Input — download separately (see step 5)
├── InternationalDeclarations.xes         # Input — download separately
├── analyze_logs.py                       # Core metrics → analysis_results.json
├── generate_duration_pattern_graphs.py   # Duration & pattern charts
├── generate_bottleneck_graphs.py         # Bottleneck charts (domestic / intl / combined)
├── dashboard_style.py                    # Shared Plotly layout helpers
├── requirements.txt                      # Python dependencies
├── README.md                             # This file
└── output/                               # Generated (created by scripts)
    ├── duration_patterns_dashboard.html
    ├── duration_patterns_*.png
    ├── bottlenecks_dashboard.html
    ├── bottlenecks_*.png
    ├── bottleneck_edges_*.csv
    └── assignment_kpis.csv               # Optional legacy output
```

---

## Scripts & outputs

### `analyze_logs.py`

BPI Challenge throughput analysis (domestic and international separately).

```bash
python analyze_logs.py
```

**Output:** `analysis_results.json`

### `generate_duration_pattern_graphs.py`

Case duration, rejection patterns, complexity, and monthly volume.

```bash
python generate_duration_pattern_graphs.py
```

**Outputs:**

- `output/duration_patterns_dashboard.html` — interactive dashboard
- `output/duration_patterns_summary.png`
- `output/duration_patterns_notable.png`
- `output/duration_patterns_throughput.png`

### `generate_bottleneck_graphs.py`

Handover and activity sojourn bottlenecks — domestic, international, and shared edges.

```bash
python generate_bottleneck_graphs.py
```

**Outputs:**

- `output/bottlenecks_dashboard.html` — interactive dashboard
- `output/bottlenecks_domestic.png`
- `output/bottlenecks_international.png`
- `output/bottlenecks_combined.png`
- `output/bottleneck_edges_domestic.csv`
- `output/bottleneck_edges_international.csv`
- `output/bottleneck_edges_combined.csv`

---

## What the analysis covers

Aligned with the [BPI Challenge 2020 questions](https://icpmconference.org/2020/bpi-challenge/) and the **KLU 2026 BPMM assignment**:

| Topic | Domestic | International |
|-------|----------|---------------|
| Throughput (submit → payment) | ✓ | ✓ |
| Case duration & patterns | ✓ | ✓ |
| Bottlenecks | ✓ | ✓ |
| Rejections & rework | ✓ | ✓ |
| Permit subprocess | — | ✓ |
| Domestic vs international comparison | ✓ | ✓ |

---

## Recommended `.gitignore` (for maintainers)

If you publish this repo on GitHub, add a `.gitignore` so clones stay small and reproducible:

```gitignore
# Virtual environment
.venv/
venv/

# Python cache
__pycache__/
*.py[cod]

# Large input logs (users download separately)
*.xes
*.xes.gz

# Regenerated outputs (optional — omit if you want to ship pre-built dashboards)
output/

# OS / editor
.DS_Store
Thumbs.db
.idea/
.vscode/
```

Commit **scripts**, `requirements.txt`, and `README.md`. Either commit `output/*.html` as examples or let users regenerate with step 6.

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `FileNotFoundError: DomesticDeclarations.xes` | Download both `.xes` files into the project root (step 5) |
| `ModuleNotFoundError: pandas` / `plotly` | Activate `.venv` and run `pip install -r requirements.txt` |
| `python` not found (Windows) | Use `py -3` or reinstall Python with PATH enabled |
| PowerShell blocks venv activation | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again |
| Slow parsing | Normal — ~130k events take 20–40 s per script |
| Overlapping dashboard labels | Regenerate with latest scripts; hover for full details |
| Out of memory | Close other apps; allow ~1–2 GB RAM while parsing |

---

## Dataset reference

- **Source:** Eindhoven University of Technology travel expenses (2017–2018)
- **Format:** XES 1.0 (OpenXES 1.0RC7)
- **Domestic:** No travel permit; post-trip declaration and reimbursement
- **International:** Permit approval → travel → declaration → payment

**Case attributes (domestic):** `BudgetNumber`, `DeclarationNumber`, `Amount`

**Additional (international):** `Permit ID`, `Permit ProjectNumber`, `Permit OrganizationalEntity`, `OriginalAmount`, `AdjustedAmount`, etc.

---

## Optional tools

- **[Disco](https://fluxicon.com/disco/)** or **[ProM](https://promtools.org/)** — import the same `.xes` files for visual process maps (assignment: compare with Python results)
- **Celonis** — Alternative process mining tool

---

## License & citations

- **Code in this repository:** use and adapt for course work as required.
- **BPI Challenge 2020 data:** research and education use — see [4TU dataset terms](https://data.4tu.nl/articles/dataset/BPI_Challenge_2020/12698448).

**References:**

- BPI Challenge 2020: https://icpmconference.org/2020/bpi-challenge/
- XES standard: http://www.xes-standard.org/
