# Changelog

All notable changes to ANSAPRA are recorded here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [Semantic Versioning](https://semver.org/).

## [1.1.0] — 2026-11-28

Security-hardening and open-source readiness release. The API key is no longer in the repository, the model-spending routes are rate-limited, and the project is documented far enough for an outside developer to pick it up.

### Security
- **Removed the hardcoded DeepSeek API key** from `app.py` and `run_local.py`. The key is read from `DEEPSEEK_API_KEY` only; `.env` is loaded through `python-dotenv` when present. A missing key logs a warning instead of crashing the process, so a deploy cannot be taken down by a config slip.
- **Rewrote the entire git history** with `git filter-repo`, replacing the leaked string with `REDACTED_API_KEY` in every commit, then force-pushed `main` and the `v1` tag.
- **`/api/debug/pdf` now requires an authenticated, non-guest session** — it previously parsed and echoed uploaded content to anyone who asked.
- **Rate limiting on every route that spends model tokens** (`rate_limit.py`, in-process sliding window, no new dependency): guest session minting 10/h per IP, interpretation 8/h, figure generation 12/h, chat 40/h, PDF debug 20/h.
- **`/api/chat` request context is capped at 20,000 characters per field**, so a caller cannot inflate the billed prompt at will.
- `run_local.py` no longer writes a credential into `.env`; the field is left blank for the operator.
- `.env` is untracked and git-ignored; `.env.example` documents every accepted variable.

### Added
- `README.md` — capability matrix, architecture diagram, local and production quick starts, API reference, data model, roadmap.
- `DEVELOPERS.md` — what an outside developer must know before cloning: the missing persistence module, credential and cost ownership, inherited data obligations, current security posture.
- `docs/REVIEW.md` — prioritized code and product review with evidence and concrete fixes.
- `docs/LOCAL_DEPLOY.md`, `scripts/setup_local.py` — a bootstrap that verifies the tree instead of fabricating placeholder source files.
- `docs/RELEASE.md`, `CHANGELOG.md`, `.github/workflows/release.yml` — SemVer policy, tag flow, and tag-triggered releases carrying a source archive.
- `SECURITY.md`, `LICENSE` (MIT), `.gitignore`.

### Changed
- `README.md` replaced the earlier two-paragraph description with a full project document.

### Fixed
- Guests no longer have an unbounded spend path: guest session creation itself is throttled.

### Known limitations carried into this release
- `data_manager.py` is still not distributed. A clean clone imports `app.py` but cannot serve requests until that module is supplied.
- Model output is still written into `innerHTML` without a sanitizer in `static/js/main.js`; DOMPurify integration is the next blocking item.
- `users.json` is still read-modify-written without a lock under two gunicorn workers.
- Uploads are still permanent, and account deletion still leaves uploaded files on disk.
- `SESSION_COOKIE_SECURE` remains hardcoded `False`, and `SECRET_KEY` still carries a development fallback.

## [1.0.0] — 2026-10-19

Baseline retrospective for the deployed site (<https://ansapra.com>). The repository tag `v1` carried only a URL; this entry documents what that state actually contained.

### Added
- Adaptive interpretation pipeline: questionnaire-derived profile, framework-anchored analogy, paragraph-aligned reading, bilingual terminology, self-test with passage evidence, post-reading questions, extension suggestions, related-paper recommendations.
- Multi-stage PDF extraction (PyPDF2 → pdfplumber → pdfminer) with scanned-document detection.
- DOCX and TXT ingestion; 16 MB upload ceiling; 5,000-character direct-text path.
- Mermaid / Markdown figure generation for mind map, flowchart, table, statistical chart.
- Reading history, conversation history, session resume, CN/EN interface, visual reading settings.
- Gunicorn configuration and Nginx deployment at `ansapra.com`.

### Known issues at baseline
- Live API key committed to a public repository.
- `data_manager.py` absent from the tree — a clean clone does not run.
- Unsanitized `innerHTML` rendering of model output.
- Whole-file JSON writes without locking under two workers.
