<div align="center">

# ANSAPRA

**Adaptive Natural Science Academic Paper Reading Agent**

An adaptive reading agent that turns primary scientific literature into explanations a high-school student can actually finish.

[![Website](https://img.shields.io/badge/live-ansapra.com-2f6fed?style=flat-square&logo=googlechrome&logoColor=white)](https://ansapra.com)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-2.3-000000?style=flat-square&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)
[![Release](https://img.shields.io/github/v/release/KettyHu/ANSAPRA?style=flat-square&color=ff7a45)](https://github.com/KettyHu/ANSAPRA/releases)

[Website](https://ansapra.com) · [Quick Start](#quick-start) · [Local Deployment](docs/LOCAL_DEPLOY.md) · [Release Process](docs/RELEASE.md) · [Roadmap](#roadmap)

</div>

---

## Table of Contents

- [Why ANSAPRA](#why-ansapra)
- [What It Does](#what-it-does)
- [How It Works](#how-it-works)
- [Tech Stack](#tech-stack)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [API Reference](#api-reference)
- [Data Model](#data-model)
- [Project Structure](#project-structure)
- [Roadmap](#roadmap)
- [Security](#security)
- [Contributing](#contributing)
- [License](#license)

---

## Why ANSAPRA

Scientific academic papers — **Primary Scientific Literature (PSLs)** — carry the most cutting-edge findings in the scientific community. They circulate inside research fields, yet they rarely cross into public science education. As a result, very few high-school students ever build the habit of reading them.

Our preliminary research traced the gap to three causes:

1. **Readability collapse** — dense methods sections, undisclosed assumptions, domain jargon.
2. **Poor visual scaffolding** — figures that assume expert background knowledge.
3. **No reader built for this audience** — tools either target researchers or reduce papers to pop-science summaries.

**ANSAPRA** (*Adaptive Natural Science Academic Paper Reading Agent*) closes the third gap. It reads a paper the way a specific student would need to read it: anchored to that student's knowledge framework, calibrated to their reading purpose, and paced to the time they are willing to spend.

The project focuses on the five natural-science branches — physics, astronomy, chemistry, biology, and Earth science — and links readers onward to *Nature* and *Science*.

## What It Does

| Capability | Description |
| --- | --- |
| **Adaptive interpretation** | Every explanation is generated against the user's questionnaire-derived profile: knowledge reserve, learning-style preference, knowledge-framework shape, ability level, reading focus, inquiry tendency. |
| **Framework-anchored analogy** | New concepts are explained by mapping them onto what the reader already knows (e.g. a circuit explained through the vascular system). This is the core design commitment, not a stylistic extra. |
| **Paragraph-aligned reading** | One paper paragraph maps to one interpretation block, so the reader can always trace an explanation back to the source. |
| **Terminology deep-dive** | Bilingual (EN/CN) term entries with no length cap; depth adapts to the reader's stated preparation level. |
| **Self-test + thinking questions** | High-depth questions with answers that cite the corresponding passage of the original paper. |
| **Auto-generated figures** | Mind map, flowchart, table, or statistical chart rendered from Mermaid / Markdown according to the reader's preference. |
| **Searchable reading history** | Timestamped records of papers, keywords, and conversations feed the dynamic profile. |
| **Reading comfort controls** | Background theme, text colour, font family, size, spacing, and CN/EN interface. |
| **Session restore** | Returning users land back in the reading view they left. |

## How It Works

```mermaid
flowchart LR
    A[Upload PDF / DOCX / TXT<br/>or paste text ≤ 5,000 chars] --> B[Multi-stage text extraction<br/>PyPDF2 → pdfplumber → pdfminer]
    B --> C[Metadata & noise filter<br/>scanned-PDF detection]
    C --> D[Profile assembly<br/>questionnaire + settings + history]
    D --> E[Prompt composition<br/>persona, habits, framework, paper]
    E --> F[DeepSeek Chat API]
    F --> G[Structured interpretation<br/>keywords · per-paragraph reading · terms · self-test · thinking · extensions · related papers]
    F --> H[Mermaid / Markdown figures]
    G --> I[Persisted history & dynamic profile]
```

The pipeline is deliberately layered: extraction fails soft (three parsers in sequence), and each interpretation layer is regenerated rather than cached, so a profile change is reflected on the next read.

## Tech Stack

- **Backend** — Flask 2.3, Werkzeug, Python 3.10+
- **Serving** — Gunicorn (`gunicorn_config.py`) behind Nginx
- **Document parsing** — PyPDF2, optional pdfplumber / pdfminer.six, python-docx
- **Model** — DeepSeek Chat Completions API (`deepseek-chat`)
- **Storage** — JSON document store (`data/users.json`)
- **Frontend** — HTML5, CSS3, vanilla JavaScript (no build step)

## Quick Start

### Hosted

Open **<https://ansapra.com>**. Registration walks you through the knowledge-framework questionnaire, which is what makes the interpretation adaptive.

### Local

Full walkthrough: **[docs/LOCAL_DEPLOY.md](docs/LOCAL_DEPLOY.md)**

```bash
git clone https://github.com/KettyHu/ANSAPRA.git
cd ANSAPRA
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # then add your DeepSeek API key
python scripts/setup_local.py
```

Then visit `http://127.0.0.1:5000`.

### Production

```bash
gunicorn -c gunicorn_config.py app:app
```

Nginx reverse proxy with a `client_max_body_size 16m;` directive is required, matching the app's upload ceiling.

## Configuration

All secrets come from the environment. **No key belongs in source code.**

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `DEEPSEEK_API_KEY` | yes | — | DeepSeek API credential |
| `SECRET_KEY` | yes (prod) | dev fallback | Flask session signing |
| `PORT` | no | `5002` | Dev server port |
| `ADOBE_CLIENT_ID` | no | — | Optional Adobe integration |
| `MAX_CONTENT_LENGTH` | no | 16 MB | Upload ceiling |

See [`.env.example`](.env.example).

## API Reference

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/register` | — | Create account with questionnaire |
| `POST` | `/api/login` | — | Session login |
| `POST` | `/api/logout` | session | Clear session |
| `POST` | `/api/guest` | — | Guest session (read-only history) |
| `GET` | `/api/check-auth` | — | Session probe |
| `GET`/`POST` | `/api/user/settings` | session | Read / update reading + visual settings |
| `POST` | `/api/change-password` | session | Change password |
| `POST` | `/api/delete-account` | session | Delete account and history |
| `GET`/`PUT` | `/api/user/questionnaire` | session | Read / update profile questionnaire |
| `GET` | `/api/user/profile` | session | Derived profile analysis |
| `POST` | `/api/interpret` | session | Primary interpretation pipeline |
| `POST` | `/api/generate-charts` | session | Mermaid / Markdown figure generation |
| `POST` | `/api/chat` | session | Follow-up Q&A grounded in the paper |
| `GET` | `/api/history` | session | Reading history |
| `GET` | `/api/chat/history` | session | Conversation history |
| `POST` | `/api/save-interpretation` | session | Persist an interpretation |
| `GET` | `/api/get-interpretation-history` | session | Saved interpretations |
| `GET` | `/api/get-latest-interpretation` | session | Resume last reading |
| `GET` | `/api/files/<name>` | session | Download an uploaded file |
| `POST` | `/api/debug/pdf` | — | PDF diagnostics (should be admin-only) |
| `GET` | `/health` | — | Liveness probe |

## Data Model

```
data/users.json
└── <email>
    ├── id, username, password_hash      # Werkzeug PBKDF2
    ├── questionnaire                    # profile source of truth
    ├── settings
    │   ├── reading                      # preparation, purpose, time, style, depth, test_type, chart_types
    │   ├── visual                       # theme, text_color, font_size, font_family
    │   └── language
    ├── reading_history[]                # capped records
    └── chat_history[]                   # capped at 50
```

## Project Structure

```
ANSAPRA/
├── app.py                  # Flask app, routes, prompt construction, PDF pipeline
├── data_manager.py         # JSON persistence layer  (required at runtime)
├── run_local.py            # legacy local bootstrap
├── gunicorn_config.py      # production server config
├── requirements.txt
├── templates/index.html    # single-page shell
├── static/
│   ├── css/style.css
│   ├── js/{main,settings,language}.js
│   └── lang/{translations,formatted_translations}.json
├── scripts/setup_local.py  # reproducible local bootstrap
├── docs/{LOCAL_DEPLOY,RELEASE}.md
└── .github/workflows/release.yml
```

## Roadmap

- [ ] **v1.1** — modular refactor (`app.py` → blueprints: `auth`, `reading`, `profile`, `figures`); secrets rotated and env-only
- [ ] **v1.2** — move from `users.json` to SQLite + Alembic; per-user row locking; password reset by email
- [ ] **v1.3** — streaming responses (SSE) so long interpretations render progressively
- [ ] **v1.4** — OCR fallback (Tesseract / cloud OCR) for scanned PDFs
- [ ] **v1.5** — citation extraction (DOI → Crossref) replacing free-text "related papers"
- [ ] **v2.0** — teacher dashboard, class cohorts, aggregate literacy analytics

## Security

See [SECURITY.md](SECURITY.md) for the disclosure policy and the hardening checklist. Operational rule of thumb: the API key is a budget, and every unauthenticated endpoint spends from it.

## Contributing

1. Branch from `main`: `feat/<scope>` or `fix/<scope>`.
2. Keep prompts in one module; never inline a secret.
3. Run `python -m compileall app.py` and a manual smoke test of `/api/interpret` before opening a PR.
4. Bilingual commit messages (`feat: ... / 新增 ...`).
5. Every release follows [docs/RELEASE.md](docs/RELEASE.md).

## License

MIT — see [LICENSE](LICENSE). Interpretations produced by the model remain advisory study material, not a substitute for reading the source paper.

<div align="center">

**ANSAPRA** · built for the reader who is one paper away from falling in love with science.

</div>
