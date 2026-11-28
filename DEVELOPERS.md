# For Open-Source Developers

What you need to know before you clone, fork, run, or contribute to ANSAPRA.

## 1. What this repository is

ANSAPRA is the source of a **live, single-instance web service** (<https://ansapra.com>), not a packaged library. There is no PyPI package, no Docker image, and no supported embedding story. Clone it to run your own instance or to read the implementation; do not assume the hosted instance is a stable API.

## 2. It will not run from a clean clone — yet

`app.py` imports `data_manager` (`from data_manager import data_manager`), but **`data_manager.py` is not in this repository**. That module holds the whole persistence layer (users, history, settings) and is currently withheld.

Practical consequences:

- `python app.py` fails at import with `ModuleNotFoundError`.
- `run_local.py` will not fix it; it only prepares directories and an `.env`.
- If you need a working instance before that file is published, you must write the persistence layer yourself. The expected interface, inferred from call sites, is small:

```python
data_manager.create_user(email, user_data)          -> (ok, user_or_error)
data_manager.get_user_by_email(email)               -> dict | None
data_manager.load_users() / save_users(users)       -> dict
data_manager.update_user_settings(email, settings)  -> bool
data_manager.update_user_password(email, password)  -> bool
data_manager.add_to_history(email, item)            -> bool
data_manager.get_history(email)                     -> list
data_manager.add_interpretation_history(email, it)  -> bool
data_manager.get_interpretation_history(email)      -> list
data_manager.get_latest_interpretation(email)       -> dict | None
```

A JSON-file implementation is the simplest compatible one; see `REVIEW.md` §2 for why it needs a lock and an atomic write.

## 3. You must supply your own model credential

There is no bundled key and there never should be. Set `DEEPSEEK_API_KEY` in `.env` (local) or in the process environment (server). Without it the app still boots, but `/api/interpret`, `/api/generate-charts`, and `/api/chat` all return an error.

**Cost is yours.** One interpretation is one full-paper completion; a chart request fans out to up to four completions; a deep, 30-minute-detail interpretation on a long paper can run for several minutes. Budget accordingly — a public deployment without rate limits will drain a prepaid balance quickly.

## 4. Data handling you inherit

If you run this for real users, you inherit the privacy obligations:

- The service stores email, username, a password hash, the questionnaire answers, reading history, chat history, and **the uploaded paper files themselves**.
- Uploads are written to `uploads/` and never deleted automatically, including after account deletion. If you host this, add a retention policy before accepting strangers.
- Interpretations are model output. They can be confidently wrong. The code appends an AI-generated disclaimer; that does not make the content verifiable. Do not present ANSAPRA output as a citation.

## 5. Security posture, stated plainly

Read `REVIEW.md` before deploying. The short version of what is still open at the time of writing:

| Surface | Status |
| --- | --- |
| API key handling | Fixed — environment only |
| `/api/debug/pdf` | **Unauthenticated**, parses and echoes uploaded content |
| Guest sessions | Open, no captcha, no quota |
| Rate limiting | Absent on all LLM routes |
| Output rendering | `innerHTML` templating without a sanitizer in `static/js/main.js` |
| `/api/files/<name>` | Session-only, no ownership check |
| Session cookies | `Secure` disabled, secret key has a dev fallback |

If you fork this and expose it publicly, treat that table as your to-do list, not as someone else's problem.

## 6. Architecture in one paragraph

A single Flask module holds everything: routes, the PDF/DOCX/TXT extraction pipeline, profile analysis, and prompt construction, with `deepseek-chat` as the only model call. Prompts are assembled per request from three sources — the reading-habit questionnaire options, the derived profile, and the last few history entries — then combined with the paper text. Figures are requested from the same model as Mermaid/Markdown and rendered client-side. Frontend is plain HTML/CSS/JS with no build step, which is why the JS files are large single files.

## 7. Contributing

- Branch from `main`; `feat/<scope>`, `fix/<scope>`, `docs/<scope>`.
- Never inline a credential, a real user email, or an uploaded paper in a commit, an issue, or a screenshot.
- Run `python -m compileall app.py` plus a manual pass of register → interpret → chart → chat before opening a PR.
- Bilingual commit messages: `fix(security): ... / 修复 ...`.
- Report vulnerabilities privately (see `SECURITY.md`), not in a public issue.

## 8. License and reuse

MIT (see `LICENSE`). You may fork, modify, and deploy commercially, provided you keep the copyright notice. Two honest caveats: the persistence module is not distributed, so a fork is not a complete product; and the name/domain ANSAPRA belongs to the original project — a fork should present under its own name.
