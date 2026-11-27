# CoalReport AI

**Turning Mining Data into Meaningful Insights.**

CoalReport AI is a Django-based analytical and reporting workspace for geological, mining and operational spreadsheets. Users upload CSV/XLSX datasets, the platform computes statistics and data-quality checks, Google Gemini (when configured) interprets the computed facts, and a professional PDF report can be downloaded.

> This is an independent analytical aid. It does **not** claim affiliation with, endorsement by, or access to datasets of the Ministry of Coal or CMPDI. Findings must be verified against source records and are not a substitute for expert review.

---

## 1. Problem statement

Mining and geological teams routinely work with large Excel/CSV datasets — production records, coal quality results, equipment logs and borehole observations. Manual analysis and report preparation are repetitive, error-prone and time-consuming.

## 2. Proposed solution

A single workflow — **Upload Data → Analyze Data → Generate AI Insights → Download Reports** — implemented as a secure, multi-user Django MVT application with:

- automatic file validation and preview,
- schema-agnostic statistical analysis (Pandas/NumPy),
- explainable data-quality checks (IQR outliers, missing values, duplicates),
- mining-specific intelligence *only* when relevant columns exist,
- dynamic Chart.js visualisations using real values,
- Gemini insights with a reliable statistical fallback,
- a dataset-specific AI assistant,
- ReportLab PDF reports with charts, tables, page numbers and headers/footers.

## 3. Features

- Registration, login, logout, password validation and password change.
- Private, user-scoped datasets, analysis results, chat history and reports.
- Drag-and-drop CSV/XLSX upload with extension, magic-byte, size, encoding and structure validation.
- Dataset preview, search, sorting, filtering and safe deletion.
- General statistics: count, mean, median, min, max, sum, std, missing values, duplicates.
- Column role detection using column names **and** data characteristics (numeric, categorical, date-like, percentage, production, quality, equipment, geological).
- Mining intelligence: production totals/averages, mine-wise comparison, production vs target, period trends, quality averages, equipment metrics, geological counts and depth/seam statistics.
- Generic datasets are fully supported when no mining fields exist.
- Interactive charts: bar, line, pie/doughnut, distributions, comparisons and completeness.
- AI insights in seven sections with explicit AI/fallback status.
- Dataset assistant with deterministic Python answers, Gemini phrasing, number validation and conversation reset.
- PDF reports with eight structured sections, charts and download history.
- Responsive enterprise UI built from scratch with CSS variables, custom CSS files, Lucide icons and Vanilla JavaScript.

## 4. Technology stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3, Django 6 (MVT, ORM, Forms, Auth, Messages) |
| Frontend | HTML5, custom CSS3, Vanilla JavaScript, Django Templates, Chart.js, Lucide |
| Database | SQLite (development); PostgreSQL-compatible model design |
| Data analysis | Pandas, NumPy, OpenPyXL |
| AI | Google Gemini via `google-genai` SDK |
| PDF | ReportLab |
| Utilities | python-dotenv, Pillow |

**Not used:** Bootstrap, Tailwind, React, Vue, Angular, Node.js backends, UI kits or unnecessary REST APIs.

## 5. Architecture

```
CoalReport AI/
├── manage.py
├── requirements.txt
├── .env                     # local secrets (never committed)
├── .env.example             # template
├── .gitignore
├── coalreport/              # Django project configuration
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
├── reporting/               # main application
│   ├── migrations/
│   ├── templatetags/
│   ├── services/
│   │   ├── data_validator.py    # file validation and DataFrame loading
│   │   ├── data_processor.py    # statistics, quality, mining logic, chart specs
│   │   ├── ai_service.py        # Gemini + deterministic fallback and chat
│   │   ├── chart_service.py     # ReportLab chart drawings
│   │   └── report_generator.py  # PDF document builder
│   ├── templates/reporting/
│   ├── models.py
│   ├── views.py
│   ├── forms.py
│   ├── urls.py
│   ├── admin.py
│   ├── tests.py
│   └── context_processors.py
├── templates/               # base, registration and partials
├── static/
│   ├── css/                 # base, layout, components, dashboard, upload,
│   │                        # analytics, chat, auth, landing, responsive
│   └── js/                  # main, dashboard, upload, analytics, chat
├── media/
│   ├── datasets/            # private user uploads
│   └── reports/             # generated PDFs
└── sample_data/             # fictional demo CSV files
```

Business logic lives in `reporting/services/`; views orchestrate requests and enforce ownership. Analysis results are stored as JSON in the database so the dashboard, analytics page, assistant and PDF renderer reuse the same computed values.

## 6. Database models

| Model | Purpose |
| --- | --- |
| `Dataset` | Owner, file, file type/size, row/column counts, preview, analysis status, timestamps |
| `AnalysisResult` | One-to-one with Dataset; statistical summary, column info, missing/duplicate/outlier summaries, chart metadata, mining insights, AI insights and status |
| `GeneratedReport` | Owner, dataset, title, PDF file, type, size, AI status, generation date |
| `ChatMessage` | Owner, dataset, question, answer, source, timestamp |

Django's built-in `User` model is used. JSONField stores structured analysis output. Indexes exist on user/date and dataset/timestamp fields.

## 7. Installation on Windows

### 7.1 Create and activate a virtual environment

Choose the block matching your terminal.

**PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks the activation script, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

**Command Prompt (cmd.exe):** do not use `;` here — it is passed as part of the path.

```cmd
python -m venv .venv && .venv\Scripts\activate.bat
```

### 7.2 Install dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 7.3 Configure environment variables

```powershell
copy .env.example .env
notepad .env
```

Set at minimum:

```
SECRET_KEY=a-long-random-secret-string
DEBUG=True
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.6-flash
GEMINI_TIMEOUT_SECONDS=35
GEMINI_THINKING_BUDGET=0
MONGO_DB=
MONGO_DB_NAME=coalreport_ai
ALLOWED_HOSTS=localhost,127.0.0.1
MAX_UPLOAD_SIZE_MB=10
```

`GEMINI_API_KEY` may be left empty — the app automatically uses its statistical fallback. To enable AI insights, obtain a key from Google AI Studio and place it in `.env`. `GEMINI_MODEL` must be a model available to that key; deprecated models return 404 and the app falls back cleanly.

`MONGO_DB` is optional and is **not** the Django database. Django ORM with SQLite/PostgreSQL remains the authoritative store for all user data. When a MongoDB Atlas URI is supplied, it is used only as an auxiliary, owner-scoped AI activity history (visible on the AI Insights page); failures degrade silently to the Django-only workflow.

### 7.4 Database migrations

```powershell
python manage.py makemigrations
python manage.py migrate
```

### 7.5 Create a superuser (optional)

```powershell
python manage.py createsuperuser
```

### 7.6 Run the development server

```powershell
python manage.py runserver
```

Open <http://127.0.0.1:8000/> in a browser.

### 7.7 Run tests

```powershell
python manage.py test reporting -v 2
```

## 8. Uploading sample data

Three **fictional** demo datasets are provided in `sample_data/`:

- `coal_production_demo.csv` — mines, months, production, targets, overburden
- `coal_quality_demo.csv` — ash, moisture, sulphur, calorific value
- `equipment_performance_demo.csv` — operating hours, downtime, maintenance counts

Download them from the landing page or the upload page, then upload them through **Upload dataset**. Each is detected and analysed automatically. These are fictional records and do not represent CMPDI or Ministry of Coal information.

## 9. Gemini API configuration

Install the official SDK (`google-genai`, included in `requirements.txt`) and set `GEMINI_API_KEY` in `.env`. The Python engine always computes statistics first; only a compact JSON facts summary is sent to Gemini. Responses are parsed as JSON, validated, and rejected if a section is missing or an unsupported number appears. Failures (missing key, timeout, rate limits, network errors, invalid responses) automatically switch to the statistical fallback, and the UI reports which source was used.

Optional settings:

```
GEMINI_MODEL=gemini-3.6-flash
GEMINI_TIMEOUT_SECONDS=35
GEMINI_THINKING_BUDGET=0
```

## 10. Brand identity

Original vector logo assets live in `static/img/`: `logo-full.svg` and
`logo-full-dark.svg` (wordmark), `logo-mark.svg` and `logo-mark-dark.svg`
(icon), `favicon.svg`, and matching PNG marks used in PDF reports. They are
used on the landing page, authentication pages, sidebar, empty states, browser
favicon and generated PDFs.

An interactive AI logo generator was intentionally **not** added. Gemini image
models exist for the configured key, but generation requests are rejected by
the account's current quota (HTTP 429), and the reference project
(Nutlope/logocreator) uses a separate Together AI/FLUX provider that is not
configured here. No fake generation flow is present.

## 11. PostgreSQL (future deployment)

The application uses the Django ORM and is PostgreSQL-compatible. To switch, install `psycopg[binary]` and replace the `DATABASES` block in `coalreport/settings.py` with:

```python
import os

DATABASES = {
    "default": {
        "ENGINE": os.environ.get("DB_ENGINE", "django.db.backends.postgresql"),
        "NAME": os.environ.get("DB_NAME", "coalreport_ai"),
        "USER": os.environ.get("DB_USER", "coalreport_user"),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
    }
}
```

Then add the matching `DB_*` variables to `.env`, run migrations again, and configure a proper static/media serving strategy for production. Set `DEBUG=False` and use a strong `SECRET_KEY`.

## 12. Security notes

- CSRF protection is enabled on all POST forms.
- Session authentication uses Django's built-in machinery with hashed passwords.
- Every dataset, report and chat lookup is filtered by the logged-in user.
- Uploaded files are validated by size, extension, magic bytes and actual parseability; stored with random names.
- Uploaded files and generated reports are not publicly served by a static URL — downloads go through ownership-checked views.
- Secrets are read from `.env`; `.env`, `db.sqlite3`, `media/` and Python caches are gitignored.
- Error messages are deliberately generic; no API keys are exposed to templates or clients.

## 13. Troubleshooting

| Problem | Fix |
| --- | --- |
| `ModuleNotFoundError` for Django/Pandas | Activate the virtual environment and reinstall `requirements.txt`. |
| `DisallowedHost` | Add your host to `ALLOWED_HOSTS` in `.env`. |
| Upload rejected as invalid | Ensure the file is a real CSV/XLSX with a header row and is under the configured size limit. |
| Insights marked "Statistical fallback" | Expected when `GEMINI_API_KEY` is empty or the API is unreachable. |
| Charts appear empty | Charts are created only for suitable columns; check the analytics notes. |
| PDF missing | Re-run analysis first; report generation requires a successful analysis. |
| Static files not styled in production | Run `python manage.py collectstatic` and configure your web server. |

## 14. Future enhancements

- Background task queue for large-file analysis and report generation.
- PostgreSQL deployment with object storage for private media.
- Multi-file comparison across datasets.
- Saved chart configurations and scheduled report delivery.
- Role-based team workspaces and audit logging.
- Expanded geological interpretation with expert-reviewed rule sets.

## 15. Design credit

The UI design pass followed the [unslop](https://github.com/heydamir/unslop) skill by Damir Sokolovsky ([@heydamir](https://x.com/heydamir)), licensed CC BY 4.0. The audit, direction and nine passes were applied to the existing templates and CSS; no external design kit or framework was added.
