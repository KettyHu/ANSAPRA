# Local Deployment

Running ANSAPRA on your own machine: no server, no domain, one DeepSeek key.

## Prerequisites

| Requirement | Notes |
| --- | --- |
| Python 3.10 – 3.12 | 3.13 works but some PDF libraries lag |
| DeepSeek API key | <https://platform.deepseek.com> |
| ~200 MB disk | Uploads are stored under `uploads/` |

## Step 1 — Clone and create an isolated environment

```bash
git clone https://github.com/KettyHu/ANSAPRA.git
cd ANSAPRA
python -m venv .venv
```

Activate it:

```bash
source .venv/bin/activate        # macOS / Linux
.venv\Scripts\activate           # Windows PowerShell
```

## Step 2 — Install dependencies

```bash
pip install -r requirements.txt
```

Optional but recommended — improves extraction on hard PDFs:

```bash
pip install pdfplumber pdfminer.six
```

Both are discovered at runtime and skipped gracefully when absent.

## Step 3 — Configure secrets

```bash
cp .env.example .env
```

Edit `.env`:

```ini
SECRET_KEY=<generate: python -c "import secrets;print(secrets.token_hex(32))">
DEEPSEEK_API_KEY=sk-your-key-here
PORT=5000
```

`.env` is git-ignored. Never commit it, and never paste a key into source code.

## Step 4 — Bootstrap

```bash
python scripts/setup_local.py
```

The script verifies the Python version, imports the app, creates `data/` and `uploads/`, and reports any missing module. It will not fabricate source files — if something is absent it says so and stops.

## Step 5 — Run

```bash
python app.py
```

Open <http://127.0.0.1:5000>. First run: register an account, which walks you through the knowledge-framework questionnaire — the interpretation is adaptive only once that exists.

```bash
# or with gunicorn, closer to production behaviour
gunicorn -c gunicorn_config.py app:app
```

## Common failures

| Symptom | Cause | Fix |
| --- | --- | --- |
| `ModuleNotFoundError: data_manager` | Persistence layer missing from the clone | Restore `data_manager.py` from the maintainer's copy |
| `PDF解析出错` on a normal paper | Scanned PDF (image-only) | Run OCR first, or paste the text into the text box |
| Interpretation returns `AI处理失败` | Key invalid, quota exhausted, or upstream timeout | Check the key, then the DeepSeek console balance |
| Truncated output on very long papers | 50,000-character cap on paper text | Split by section, or wait for the chunked pipeline |
| Settings lost after restart | Whole-file JSON rewrite under two workers | Run a single dev worker locally; production needs locking |

## Security note for local use

Local runs are loopback-only; do not bind `0.0.0.0` on a shared network without adding authentication, rate limiting, and HTTPS termination. The default dev server (`debug=True`) must never face the internet.
