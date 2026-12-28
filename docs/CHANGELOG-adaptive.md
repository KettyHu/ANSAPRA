# ANSAPRA adaptive reader — change log

Running record of what the adaptive layer actually does, which theory or
algorithm each piece follows, and what was verified. One entry per delivery
cycle. Everything below is implemented in `adaptive/` unless stated otherwise.

---

## 2026-12-28 — patch 2.2.24: forgetting curve wired into BKT mastery

### 1. Concept and algorithm

**BKT with forgetting.** `adaptive/model.py` already documented "exponential
forgetting so mastery decays between sessions" and shipped
`decay(p, last_seen_ts, half_life_days=21.0)`, and the public docs
(`README-adaptive.md`, intro copy) promise a "21-day forgetting curve" — but
`decay()` was **never called anywhere**. A concept mastered weeks ago kept its
posterior `p` forever, so:

- `policy.rule_choice()` kept returning `CHECK` ("mastery_high_check") for a
  concept the reader had not practised for months;
- `AdaptiveEngine.feedback()` fed that stale posterior straight into
  `bkt_update()` as if the concept had just been drilled;
- `GET /api/v2/profile` ranked `concepts_strong` / `concepts_weak` by the raw,
  undecayed `p`.

This round wires the forgetting curve into all three read/write paths. It is
the standard "forgetting-aware BKT" decomposition: before conditioning on a new
observation the latent mastery estimate is propagated forward in time along the
Ebbinghaus exponential curve, `p(t) = p_last · 2^(−Δt / 21 days)` (the 21-day
half-life the code and docs already fixed), and only then is the Bayesian
posterior applied:

\[ P(L_t \mid \text{obs}) \propto P(\text{obs} \mid L_t)\, P_{\text{decayed}}(L_t). \]

No constant of the existing model was changed: IRT `p_correct`, Elo
`k0`/`shrink`, BKT `slip/guess/learn`, theta step `eta`, ZPD thresholds
(0.72 / 0.62 / 0.45) and LinUCB (`alpha`, `lam`, `MIN_EVENTS_FOR_BANDIT`) are
untouched.

### 2. Changes

1. **`adaptive/model.py`** — new `MASTERY_HALF_LIFE_DAYS = 21.0` and
   `mastery_now(entry, now_ts=None, half_life_days=…)`: returns the effective
   (forgetting-adjusted) mastery of a stored BKT entry `{p, n, t}` using the
   existing `decay()`. A missing entry returns 0.0, an entry without `t` keeps
   its `p`, and a bare float (legacy / hand-edited state) is passed through.
2. **`adaptive/engine.py`**
   - `feedback()`: decay the stored posterior to "now" (`model.mastery_now`) and
     condition `bkt_update()` on that decayed prior instead of the raw `p`.
   - `profile()`: `concepts_strong` / `concepts_weak` are now ranked and
     reported on the decayed `p`, so a skill untouched for weeks stops showing
     up as strong. Response shape is unchanged (`{concept, p}`).
   - `VERSION` 2.0.1 → 2.0.2 (reported by `GET /api/v2/health`).
3. **`adaptive/policy.py`** — `rule_choice()` compares the decayed mastery
   against the 0.85 `mastery_high_check` threshold instead of the stored value.
4. **`tools/selfcheck_adaptive.py`** — new `check_mastery_decay()`: 21-day
   half-life halving, stale mastery no longer triggers `CHECK`, `feedback()`
   conditions BKT on the decayed prior, `profile()` reports the effective `p`.

**Why `ALGO_VERSION` stays `units-1.2`.** `ALGO_VERSION` is part of the
`paper_id` hash (`sha1(ALGO_VERSION + "|" + text)`) and therefore names the
unitised-paper cache; bumping it forces every cached paper to rebuild **with a
new `paper_id`**, which orphans the per-paper Elo keys (`<paper_id>:<unit_id>`
from 2.2.23), the `progress` resume pointer and the `adaptivePaperId` /
saved answers keyed by the old id in the browser. This patch changes none of
the cached artifacts — unit spans, unit ids and cold-start `b` are identical —
and stale mastery is recomputed at read time from the stored `p` and `t` (the
`t` timestamps already exist in every stored entry, so existing learners get
the decay retroactively, with no migration). Hence unitisation cache validity
is unaffected and the engine-level `VERSION` carries the change instead, as in
previous engine-only patches.

### 3. Verified

Run on the Linux cloud clone of `main` (Python 3.12.11, Flask 3.1.3, Chromium
headless), because the local Windows machine was not reachable this round:

- `python3 -m py_compile app.py adaptive/model.py adaptive/policy.py adaptive/engine.py tools/selfcheck_adaptive.py` — OK.
- `python3 tools/selfcheck_adaptive.py` — all checks pass, including
  `[ok] mastery decay: 21-day half-life halving, stale mastery leaves CHECK, BKT conditions on decayed prior (0.151 vs naive 0.586), profile reports effective p`.
- `python3 tools/e2e_adaptive_http.py` against local Flask (`PORT=5055`,
  `SESSION_COOKIE_SECURE=0`): health reports `"version": "2.0.2"`, guest →
  prepare (10 units) → unit detail → replan → quiz → answer → feedback →
  profile all 200; `HTTP layer OK`.
- Live HTTP probe of the fix: a concept set to `p=0.95, t=now` → profile
  `p=0.950`, unit served as `CHECK` with reason `mastery_high_check`; with `t`
  moved back five half-lives → profile `p=0.0297` (0.95·2⁻⁵), unit falls back
  to `SKIM` with reason `skim_only`; a wrong answer afterwards leaves mastery at
  `0.123` (naive undecayed update would give ≈0.586).
- `python3 tools/ui_selfcheck.py --chrome /usr/local/bin/chromium` — ALL GREEN
  (panel rendered, TOC 8/8, units expand, reading font/size/colour reach prose,
  panel chrome not the reading font, no horizontal overflow, 0 U+FFFD, panel
  width 820, BUILD terms block, SKIM reveal button).
- Pages: `/` 302 → `/login` 200 (expected redirect), `/v2-demo` 200,
  `/api/v2/health` 200; server log has 0 tracebacks.
- No JS/CSS/template changed, so no `?v=` cache-buster was bumped; no
  `data/`, `uploads/`, `*.log` or `.env` touched.

### 4. Open items and next steps

- ~~The GitHub copy of `tools/selfcheck_adaptive.py` is still the pre-2.2.23
  version~~ — resolved in the 2026-12-28 GitHub sync: `check_elo_isolation()`
  (2.2.23, from the local Windows copy) and `check_mastery_decay()` (2.2.24)
  now live in the same file, and `python tools/selfcheck_adaptive.py` passes
  all 9 checks (units, model, policy, bandit switch, replan, engine, reapply
  prior, elo isolation, mastery decay). Keep `tools/` on the Monday push
  whitelist so the copies do not drift again.
- `docs/CHANGELOG-adaptive.md` and `CHANGELOG.md` claim the TOC collapses
  mastered units (banner text "目录里会自动收起"), but `adaptive.js`
  `buildToc()` renders every unit's chip with no collapse/hide behaviour — a
  presentation-layer mismatch worth a small UI fix next round.
- Still open from the backlog: Phase B "inflate" (needs LLM calls and a new
  `/api/v2/unit/<uid>/inflate` endpoint — larger than one small patch),
  cold-start difficulty validated against human ratings, more item types,
  PyMuPDF watermark API check on production, profile view surfacing θ/mastery,
  `.font-name` pinning, upload-size copy (5MB vs 20MB).
- Deployment: upload `adaptive/model.py`, `adaptive/policy.py`,
  `adaptive/engine.py` (and optionally `tools/selfcheck_adaptive.py`) to the
  Baota app root, then `kill -HUP $(cat uwsgi.pid)`; verify
  `curl -s https://ansapra.com/api/v2/health` returns `"version":"2.0.2"`.

---

## 2026-12-26 — patch 2.2.23: per-paper Elo keys, choice-index bounds

### 1. Changes

1. **Per-reader Elo is now keyed by paper.** Unit ids are `u01`…`uNN` inside each
   paper, but `state["elo"]` / `state["elo_obs"]` were keyed by the bare unit id,
   so answering `u01` of paper A silently moved the reader's difficulty estimate
   for `u01` of every other paper they opened (`_plan` then reported
   `b_source: "elo"` for a unit never attempted). New
   `AdaptiveEngine._elo_key(paper_id, unit_id)` returns `"<paper_id>:<unit_id>"`;
   `_plan()` and `feedback()` use it for reads and writes. Legacy bare-key
   entries are ignored rather than migrated (their paper of origin is unknown).
2. **`answer()` rejects invalid choice indices.** `int(choice_index)` was
   compared to the key directly, so `-1`, `99` or a non-numeric value counted as
   a wrong answer and updated Elo / θ / BKT. It now raises `ValueError` (400 at
   the HTTP layer) before any state changes.
3. `VERSION` 2.0.0 → 2.0.1; `tools/selfcheck_adaptive.py` gains
   `check_elo_isolation()` (two papers sharing unit-id scheme → second paper
   stays `cold_start`; `-1` and `99` rejected).

### 2. Verified

- `tools/selfcheck_adaptive.py`: all checks pass including the new elo-isolation
  case.
- `tools/e2e_adaptive_http.py` against local Flask on port 5055
  (`SESSION_COOKIE_SECURE=0`): prepare 10 units → unit detail → replan → quiz →
  answer → feedback → profile, all 200; `/`, `/v2-demo` 200;
  `/api/v2/health` version `2.0.1`; error log has no traceback.

### 3. Files

- `adaptive/engine.py` (only runtime file changed; server-side, no `?v=` bump).
- `tools/selfcheck_adaptive.py`, `CHANGELOG.md`, `docs/CHANGELOG-adaptive.md`.

---

## 2026-12-21 — patch 2.2.11: result layout, PDF export, chat markdown, fonts, intro theory

### 1. Changes

1. **Two-column result layout fixed.** `.results-container` was `1fr 1fr`; CJK text has a
   one-character min-content width, so a long, large-font interpretation column squeezed the
   "原文内容" panel into a vertical sliver. Both columns are now `minmax(0, 1fr)` with
   `min-width: 0` + `overflow-wrap: anywhere` on the panels, and a 768px media query keeps
   the single-column phone layout.
2. **Download now returns a PDF (no more txt) and no longer garbles Chinese.**
   `downloadResult()` used to write a `.txt`; `printInterpretation()` called
   `window.print()` on the live page, where the `@media print` rules kept the two-column
   grid and the reading-size inline px, so the PDF came out overlapped and unreadable.
   Both buttons now call `openInterpretationPrintWindow()`, which builds a standalone
   single-column A4 document (`buildInterpretationPrintHTML()`: pt sizes, system CJK font
   stack, inline font-size/colour stripped from the clone) and opens the browser print
   dialog with the title `解读结果_YYYY-MM-DD` — pick "另存为 PDF" and the filename is
   preset. Button labels: 下载 → "下载 PDF / Download PDF", 打印 / PDF → "打印 / Print".
3. **AI 解读小助手 chat renders Markdown.** `formatInterpretation` was split into a shared
   `markdownToHTML()` (used by the interpretation body and both chat renderers) plus the
   disclaimer wrapper. `showAIChatMessage()` / `showChatMessage()` now escape user text and
   run assistant replies through the renderer; `.chat-md` CSS keeps headings at body size.
4. **Reading font / size reach the rest of the UI.** `reading-typography.js` now also
   observes `#fullscreen-interpretation-modal` (the modal is appended to `<body>`, outside
   `#interpretation-page`, so it never picked up `--reading-font`/`--reading-scale`), with
   re-entrant observer registration; the modal is given that id and calls the typography
   hooks right after mount. In `premium.css`, `--serif` / `--sans` are remapped to
   `var(--reading-font, …)` inside `#intro-page`, `#instructions-page`,
   `#interpretation-page`, `#settings-page` and `#modal-container`, so headings that
   hard-coded Noto Serif SC (a Google Fonts face that does not load in mainland China) now
   follow the chosen reading font.
5. **Intro page: theory section + poster; guide page: workflow figure.**
   `#intro-page` gains "AI 解读背后的理论 / The theory behind the AI interpretation": five
   θ dimensions with weights, 2PL IRT with mode deltas, Elo calibration with decaying K,
   BKT with slip/guess/learn, 21-day forgetting half-life, ZPD thresholds (0.72 / 0.62 /
   0.45, mastery 0.85) and LinUCB α=0.55 after 16 interactions — all bilingual
   (`translations.json`, 14 new keys), plus the promo poster (`static/img/ansapra-poster.jpg`,
   resized from the 12 MB original). `loadInstructions()` prepends the usage flowchart
   (`static/img/ansapra-workflow-zh.png` / `-en.png`, language-aware, click to open full
   size).
6. **Asset versions:** `premium.css` 142→143, `main.js` 142→143, `reading-typography.js`
   1→2, `language.js` 137→138, translations fetch `?v=138`.

### 2. Verification

- `node --check` on `main.js`, `reading-typography.js`, `language.js` — OK;
  `python -m py_compile app.py` — OK; Jinja `index.html` compiles; i18n keys present in
  both `zh` and `en`.
- Node harness: `markdownToHTML` / `formatInterpretation` render `##`→h3, `###`→h4,
  lists, bold, escaped `<`, glossary, `hr`, disclaimer; chat path adds no disclaimer.
- Chart zoom harness re-run (unchanged code path): fit 47% → +2 → 87% → reset 100%.

---

## 2026-12-21 — patch 2.2.10: interpretation modal — markdown, chart zoom, annotatable PDF

### 1. Changes

1. **Markdown headings render again (`formatInterpretation`, `static/js/main.js`).**
   The old formatter replaced `\n` with `<br>` before running the `^#{1,3}` regex, so
   only the very first line of the interpretation could ever match; every later heading
   stayed as literal `## 📌 第12页…` text. It is now a line based parser: ATX headings
   (`#`→h2, `##`→h3, `###`→h4, `####+`→h5), `---` rules, `-`/`1.` lists, `>` quotes,
   fenced code, inline bold/italic/code/strike, `[text](url)` links and the `【术语】`
   highlight are all converted, HTML is escaped first, and the DeepSeek disclaimer is
   still appended.
2. **Prompt asks for light Markdown (`app.py`, zh + en user prompts, rule j).** Main
   section titles use `## `, sub-titles `### `, no `####` or deeper, no raw `#` inside body
   text, no HTML tags or code fences.
3. **Webpage-style chart zoom (all five mermaid render paths).** New shared helpers
   `wireChartZoom(wrap)` + `mountZoomableChart(container, code, type, opts)` replace the old
   `attachMermaidZoom`, which only scaled a `transform` and was missing from the fullscreen
   modal and the "放大" popup. Each chart now gets: a toolbar (`−` / % / `+` / 重置 / 适应,
   plus 下载 on the results page), `Ctrl(⌘)+滚轮` zoom anchored at the cursor, drag to pan,
   and a fit-to-width default. The rendered SVG is resized to its `viewBox` size so zooming
   has real headroom; zoom is applied via CSS `zoom` so scrollbars follow the scaled chart.
4. **Original PDF in the fullscreen modal: native viewer entry.** Embedded `iframe` PDF
   viewers on Edge/Chrome do not expose the annotation tool bar, so the modal header now
   carries a "新标签打开（可标注 / 高亮）" button that opens the same blob PDF in the
   browser's built-in viewer, where highlight/annotation works.
5. **Asset versions bumped:** `main.js` v141 → v142.

### 2. Verification

- `node --check static/js/main.js` — OK; `python -m py_compile app.py` — OK.
- Node harness on the extracted `formatInterpretation`: sample with `##`, `###`, bullets,
  numbered list, bold, italic, `[link](url)`, `p < 0.05`, `术语解读区`, `---`, fenced code
  and the disclaimer produces `<h3>`, `<h4>`, `<ul>`, `<ol>`, `<strong>`, `<em>`, `<a>`,
  escaped `&lt;`, `.glossary-section`, `<hr>`, `<pre>` and no raw `##`.
- Headless Chrome harness on `mountZoomableChart` with a stubbed 1600×800 mermaid SVG:
  default 47% (fit), `+`→67%→87%, `−`→67%, 重置→100%, Ctrl+wheel→115%, plain wheel
  unchanged, 适应→47%.

---

## 2026-12-20 — patch 2.2.9: typography actually reaches the settings and interpretation pages

### 1. Changes

1. **New module `static/js/reading-typography.js`.** The 2.2.8 approach relied on
   `calc(px * var(--reading-scale))` rules that targeted hand written selectors. Most of
   the settings questionnaire and the whole interpretation result panel are generated by
   JavaScript afterwards, so those selectors never matched and the text stayed fixed. The
   new module walks `#settings-page` and `#interpretation-page`, snapshots each node's base
   font size once with `--reading-scale` pinned to `1`, then only ever writes
   `base * scale` plus `--reading-font`. Snapshots prevent stacking with the existing
   `calc()` rules, and a `MutationObserver` re-applies after any injection.
2. **Controls stay at interface size.** Buttons, tabs, the spinner, checkbox/radio inputs
   and file inputs are excluded from scaling.
3. **Loading state is centred.** `.loading-section` had padding but no `text-align`, which
   is why the spinner sat in the middle while "正在生成解读" and the injected
   "正在上传文件到DeepSeek API..." lines hung to the left. The section, its children and
   the spinner now align on the same centre line.
4. **Asset versions bumped:** `premium.css` v142, `main.js` v141, `settings.js` v138,
   plus the new `reading-typography.js` v1.

### 2. Verification

- `tools/selfcheck_adaptive.py` — all green.
- `tools/e2e_adaptive_http.py` — HTTP layer OK.
- `tools/ui_selfcheck.py` — ALL GREEN.
- New `tools/ui_selfcheck_typography.py` — asserts label/option/heading/hint/char-count
  scale by the same factor, the button does not, both pages pick up `--reading-font`, and
  every node returns to its base size when the scale goes back to 1. ALL GREEN.

---

## 2026-12-17 — patch 2.2.8: carry reading scale into settings, questionnaire and interpretation view

### 1. Changes

1. **Proportional scale extended to the settings / questionnaire controls.** Question
   labels and radio/checkbox option labels in `#settings-page`, the full-questionnaire
   modal and the update-questionnaire container now follow `--reading-scale`
   (`calc(px * var(--reading-scale, 1))`), instead of staying at a fixed size when the
   prose slider moves.
2. **Interpretation upload and result view scale with the reading size.** The upload-box
   title, format hint, selected-file info, text-area heading, character count, textarea,
   result header and result section headings all scale by the same factor; buttons, tabs
   and panel chrome keep the interface scale.
3. **Read-only `.env` fallback when `python-dotenv` is absent.** The production
   server did not have `python-dotenv` installed, so `load_dotenv()` was silently
   skipped and the `.env` file was never loaded into the process. The `ImportError`
   branch now parses the `.env` next to `app.py` manually (bare `KEY=VALUE`, quotes
   and backslashes stripped) instead of passing silently.
4. **API key sanitization on load.** The configured key is stripped of leading/trailing
   whitespace, surrounding single/double quotes and stray backslashes, so a pasted key
   wrapped in quotes or a trailing escape no longer reaches DeepSeek as part of the token.
5. Asset version bumped for `premium.css` (`?v=140`).

### 2. Diagnosis of the persistent interpretation timeout

- End-to-end chain reviewed: `/api/interpret` parses the file, guards empty/garbled
  content, then calls `call_deepseek_api`. No silent pre-API hang was found in the route.
- On the live server, DNS resolves and the host is reachable. A minimal `chat/completions`
  call succeeds with HTTP 200 once the surrounding quotes are stripped, so the key itself
  and the outbound network are valid.
- Two environment-side defects were found: the `.env` key was wrapped in double quotes,
  and `python-dotenv` was not installed in the gunicorn interpreter, so the running
  process never read the `.env` at all. The manual `.env` fallback in this patch removes
  the dependency on the installed `python-dotenv` package.
- The `/api/debug/ai` read-only probe (2.2.7) reports key presence and upstream
  reachability after deploy, without leaking the plaintext key.

### 3. Verified

- `py_compile app.py` clean; local import parses the `.env` key with the fallback.
- `node --check` on `main.js` / `settings.js` clean.
- `tools/selfcheck_adaptive.py`, `tools/e2e_adaptive_http.py`, `tools/ui_selfcheck.py`
  all pass; UI panel renders with no overflow and no replacement characters.

---

## 2026-12-17 — patch 2.2.7: guide headings stay dark; whole layout scales; AI error grading

### 1. Changes

1. **Guide headings and labels keep formal dark ink; only prose follows the reading colour.**
   On the intro / user-guide pages, `h3` / `h4` titles and the bold `<strong>` labels in
   list items now always render in `--ink`; the previously broad prose colour rule was
   narrowed to plain paragraphs, quotes and the list description `<span>`, so headings and
   labels no longer turn into the chosen reading colour.
2. **Font slider scales the whole reading layout proportionally.** A new root variable
   `--reading-scale` (= chosen size / 18px default) drives guide headings, sub-headings,
   list items, labels and descriptions through `calc(px * var(--reading-scale, 1))`, so
   enlarging the prose enlarges headings and labels by the same ratio instead of enlarging
   only the body text.
3. **AI call timeout split and errors graded.** The DeepSeek request now uses
   `(connect=10s, read=170s)`, slightly below the browser's 180s abort, so the server fails
   fast with a clear message instead of hanging after the client gives up. The error classifier
   now distinguishes TLS handshake failure, proxy error, connection / DNS unreachable,
   401 invalid/expired key, 403 no permission, 429 rate limit and 5xx upstream fault, instead
   of a generic "AI processing failed".
4. **Read-only AI diagnostics endpoint.** `GET /api/debug/ai` (registered account only)
   reports whether a key is configured, its masked prefix/suffix and length, plus an
   unbillable upstream reachability probe to `api.deepseek.com` with latency and an error
   class. It never returns the plaintext key.
5. Cache-busting versions bumped for `premium.css`, `main.js`, `settings.js`.

### 2. Concepts and algorithms touched

- Presentation/settings pass plus backend error handling. No IRT / Elo / BKT / theta / bandit
  constant changed; engine version stays `2.0.0`, units algorithm version stays `units-1.2`.

### 3. Verified

- `tools/selfcheck_adaptive.py` offline: all adaptive checks pass.
- `tools/e2e_adaptive_http.py`: health, guest login, prepare, unit detail, replan, quiz,
  answer, feedback, profile all OK.
- `tools/ui_selfcheck.py`: panel / TOC render, reading font / size / colour reach prose,
  chrome stays sans, no overflow, no replacement chars, all green.
- `py_compile app.py` clean; `node --check` on `main.js` and `settings.js` clean;
  `/api/debug/ai` returns 401 for guests.

### 4. Still environment-side (code cannot fix)

- If DeepSeek shows no usage record, the request was never billed/authorized: verify the
  production `.env` / environment `DEEPSEEK_API_KEY` is valid and not expired, and that the
  Baota server can reach `api.deepseek.com:443` (DNS / outbound firewall). Use
  `/api/debug/ai` on the deployed site to separate "key missing/invalid" from "network blocked".

---

## 2026-12-16 — patch 2.2.6: visual settings decoupled from save; colour/size reach prose

### 1. Changes

1. **Visual controls no longer auto-save on every click.** Sliders, selects and
   colour/theme radios now update the live preview and the reading CSS variables
   immediately, but persistence happens only when the bottom **保存设置**
   button is pressed. The per-change "设置已保存" toast is removed, so the
   explicit Save button is the single commit action (Reset still saves its own
   reset action).
2. **Save button writes the visual cache.** On save, the collected visual
   preferences are now also written to `localStorage.visualSettings`, so a
   reload restores the same choice instead of a stale cached snapshot.
3. **Colour reaches intro/guide prose.** The reading colour variable
   (`--reading-ink`) previously fed only the interpretation body; intro and
   user-guide plain paragraphs/lists/quotes now consume it alongside the
   existing size/line/track variables.
4. Cache-busting versions bumped for `premium.css` and `settings.js`.

### 2. Concepts and algorithms touched

- Presentation/settings pass only. No adaptive estimation or recommendation
  logic changed (2PL IRT, Elo, BKT, ZPD rule band, LinUCB untouched);
  `ALGO_VERSION` unchanged, cached learner state stays valid.
- Design: live preview (uncommitted, local-only) is separated from persistence
  (server + local cache), matching the explicit Save/Reset affordance.

### 3. Files changed

- `static/js/settings.js` — control handlers call preview only; removed
  `saveVisualSettings()` auto-call from six visual handlers; Save branch
  writes `visualSettings` cache.
- `static/css/premium.css` — intro/guide prose also reads `--reading-ink`.
- `templates/index.html` — asset version query strings bumped.

### 4. Verification

- `tools/selfcheck_adaptive.py` — PASS.
- `tools/e2e_adaptive_http.py` — HTTP layer OK.
- `tools/ui_selfcheck.py` — ALL GREEN: reading font/size/colour applied, panel
  chrome sans, no horizontal overflow, no U+FFFD.
- `node --check` clean on `settings.js` and `main.js`; Python compile clean.

### 5. Known issues and next steps

- The settings panel itself is interface chrome and intentionally does not
  take the reading font/colour; only the live preview box, interpretation body
  and intro/guide prose respond. If a specific visible area still looks
  unchanged after upload, capture that page for a targeted rule.
- Still pending: server-side styled PDF export, link/URL paste reading,
  original-PDF reader scroll memory, Phase B inflation, manual difficulty
  calibration, semantic distractors, standalone profile dashboard.

---

## 2026-12-16 — patch 2.2.5: history reopen, session restore, alignment and reading-size fixes

### 1. Changes

1. **Upload-box alignment.** The uploaded-file info line (green "已选择: …")
   now inherits the center alignment of the heading, description and button
   inside the upload box, so the whole drop-in block reads as one centered
   unit instead of a left-aligned trailing line.
2. **Reading-size slider reaches plain prose.** The `--reading-size`,
   `--reading-line` and `--reading-track` CSS variables already fed the
   interpretation body; they now also scale plain paragraphs, list items and
   quotes on the intro and user-guide pages. Headings, cards and panels keep
   the interface scale, so only long-form prose responds to the slider.
3. **Reopen any saved interpretation from history.** The settings history list
   is now backed by the server interpretation history. Each row is clickable;
   opening one reloads that paper's original text, interpretation and saved
   charts/mind-map into the results view through the same restore renderer.
   The clear button also wipes the server-side history in addition to the
   local cache.
4. **Session restore verified.** On the next login/visit the existing chain
   (`loadPageState` → `/api/get-latest-interpretation` → `displaySavedPageState`)
   restores the last interpretation view; no new restore logic was required.

### 2. Concepts and algorithms touched

- Presentation/state-persistence pass only. The estimation and recommendation
  chain (2PL IRT, Elo, BKT, ZPD rule band, LinUCB) is unchanged; no engine
  constant or `ALGO_VERSION` changes, so cached learner state stays valid.
- Reuse design: reopening a history record populates `AppState` globals and
  calls the same `displaySavedPageState()` renderer used for boot restore, so
  original text, interpretation and mind-map follow one code path.

### 3. Files changed

- `app.py` — added `GET /api/get-interpretation/<item_id>` and
  `POST /api/clear-interpretation-history`; both enforce the logged-in guard.
- `data_manager.py` — added `get_interpretation_by_id(email, item_id)` and
  `clear_interpretation_history(email)` helpers.
- `static/js/main.js` — history panel renders server records with click-to-open
  rows; added `reopenInterpretation(itemId)`; `clearReadingHistory` calls the
  new clear endpoint; panel refreshes after login.
- `static/css/premium.css` — upload-box text centered; intro/guide prose
  consumes the reading size/line/track variables.
- `templates/index.html` — cache-busting versions bumped (`premium.css` v137,
  `main.js` v138).

### 4. Verification

- `tools/selfcheck_adaptive.py` — all offline adaptive checks PASS.
- `tools/e2e_adaptive_http.py` — HTTP layer OK (health, prepare, unit, quiz,
  answer, feedback, profile, replan).
- `tools/ui_selfcheck.py` — ALL GREEN: reading font/size/colour applied,
  panel chrome stays sans, no horizontal overflow, no U+FFFD, modes render.
- New endpoints return 401 without a session (auth guard works); no traceback
  in the server error log. `python -m py_compile` clean; `node --check` on
  `main.js` clean.

### 5. Known issues and next steps

- Still pending: server-side styled PDF export, paper link/URL paste reading,
  original-PDF reader scroll-position memory, Phase B mode-aware text
  inflation, manual difficulty calibration, semantic distractor generation,
  standalone reader-profile dashboard.
- Online deployment: re-upload the changed frontend and backend files below;
  the new endpoints require a Flask process restart to register.

---

## 2026-12-15 — patch 2.2.4: intro-page cleanup, plain-language algorithm note, inline icons

### 1. Changes

1. **Removed the micrograph figure.** The `Penium margaritaceum` cell-wall
   figure (Fig. 01) and its caption are no longer referenced from the intro
   page. The natural-science section keeps its two paragraphs only.
2. **Inline SVG icons on the four highlight cards.** Each card header now pairs
   a stroke-style line icon with the existing `01–04` number; no AI-generated
   or raster image was added.
3. **Algorithm explanation on the intro page.** A methods note states, in
   plain language, what the backend does: IRT + Elo estimate ability and unit
   difficulty, Bayesian Knowledge Tracing tracks concept mastery, the
   zone-of-proximal-development rule sets the first mode, and a LinUCB
   contextual bandit refines choices once enough data accumulate. A four-item
   advantage strip summarises the reader-facing benefits: source traceability,
   calibration over time, reproducible plans, and no fabricated content.
4. i18n keys added for the note and the four advantage items in both `en` and
   `zh`; CSS and JS cache-busting query strings bumped.

### 2. Concepts and algorithms touched

- This is a presentation/copy pass only. The estimation and recommendation
  chain (2PL IRT, Elo, BKT, ZPD rule band, LinUCB) is unchanged; no engine
  constant or `ALGO_VERSION` changes, so cached learner state stays valid.
- The visitor-facing wording deliberately avoids jargon in the titles and
  keeps the method names only in the explanatory note.

### 3. Files changed

- `templates/index.html` — figure block removed; card headers carry icons;
  methods note and advantage list added; asset version query strings bumped.
- `static/css/premium.css` — icon/badge sizing, methods-note left border,
  two-column advantage grid with single-column mobile fallback.
- `static/lang/translations.json` — new `adaptive-method-note` and `adv-1…4`
  keys for both locales.
- `static/js/language.js` — translations cache-bust version bumped.

### 4. Verification

- `tools/selfcheck_adaptive.py` (offline) — all checks passed, including the
  replan and reapply-prior regressions.
- `tools/e2e_adaptive_http.py` (HTTP against local :5055) — all checks OK.
- `tools/ui_selfcheck.py` (headless Chrome panel probe) — ALL GREEN: reading
  font/size/ink applied, chrome stays sans, no horizontal overflow, no
  U+FFFD replacement characters, sane panel width.
- Headless intro probe at 1200 px: no horizontal overflow, zero replacement
  chars, 4 highlight icons, 4 advantage items, zero `.figure-paper` references;
  two-column card and advantage grids are symmetric (equal widths, equal left
  edges). At 390 px: no horizontal overflow, zero replacement chars.

### 5. Known issues carried over

- The now-unused `.figure-paper` CSS rules remain in `premium.css` as dead
  rules; the `static/img/fig-penium-cellwall.jpg` asset stays on disk but is
  unreferenced. Both can be pruned in a later cleanup pass.
- Pre-existing missing `zh` keys for older technical-description entries are
  unrelated and untouched.
- Earlier backlog unchanged: reader-profile dashboard, URL/link paste
  reading, server-side typeset PDF, Phase B mode-based rewriting, manual
  difficulty calibration, semantic distractors.

---

## 2026-12-15 — patch 2.2.3: explicit upstream API error triage

### 1. Changes

1. **Status-aware AI error messages.** A shared `_describe_ai_error(exc)`
   helper translates upstream `requests` failures into reader-readable Chinese.
   The interpretation and chart call sites now use it instead of a generic
   "API call failed" string. Mapped cases: 401 (invalid/expired key), 403
   (no model access), 429 (rate limited), 5xx (upstream fault), read timeout,
   and connection refused. The generic fallback is preserved for anything
   unmatched.
2. No change to the request payload, endpoint, model, timeouts or the adaptive
   engine. This is a diagnostics-only improvement: previously an invalid key
   surfaced as a generic "processing request failed", which made 401 look like a
   network/timeout problem.

### 2. Concepts and algorithms touched

- Error triage, not estimation: the helper reads `e.response.status_code`
  (available on `requests` HTTP errors) and reports the upstream class directly.
  It does not retry, does not resend, and does not touch IRT / Elo / BKT /
  bandit state.

### 3. Files changed

- `app.py` — `_describe_ai_error` helper; interpret and chart RequestException
  handlers route through it.

### 4. Verification

- `python -m py_compile app.py` — OK.
- Helper mapping verified against synthetic exceptions for 401, 403, 429, 502
  and a connection-refused error; each returns the expected Chinese message.
- `tools/selfcheck_adaptive.py` (offline) — all checks passed.

### 5. Known issues carried over

- Production root cause for the reported failure is outside the code: the key
  configured on the server was rejected by the upstream as invalid (401). A
  valid `DEEPSEEK_API_KEY` must be set in the server `.env` / environment and
  the app restarted; no code path supplies a secret.
- Remaining backlog unchanged: profile dashboard, URL paste reading, server-side
  typeset PDF, Phase B mode-aware rewriting, human-rated difficulty validation.

---

## 2026-12-15 — patch 2.2.2: refresh existing learners from the updated questionnaire

### 1. Changes

1. **Questionnaire prior backfill for existing learners.** A new engine method
   `reapply_prior(raw_key, questionnaire)` re-weights a stored learner's θ
   toward the refreshed intake prior. Previously the questionnaire prior was only
   applied when a learner state was first created; updating the questionnaire
   later left the stored θ untouched.
2. **Route wiring.** `/api/user/update-questionnaire` now calls
   `reapply_prior` after persisting the questionnaire. The call is wrapped in a
   defensive try/except: if the adaptive engine is unavailable, the questionnaire
   still saves and the failure is logged rather than aborting the request.
3. **Regression case.** `tools/selfcheck_adaptive.py` gains
   `check_reapply_prior`: it seeds a state with events, Elo and mastery, applies
   a different prior, and asserts those side-car fields survive and θ equals the
   exact 50/50 blend of the old estimate and the new prior.

### 2. Concepts and algorithms touched

- **Prior refresh under a Bayesian prior/posterior split.** The questionnaire is
  a prior; observed behaviour afterwards forms the posterior. A later questionnaire
  update must not erase that evidence, so the stored θ is shrunk halfway toward
  the new prior (`0.5·θ_old + 0.5·prior_new`) rather than replaced. Events, Elo
  item difficulties, BKT mastery, bandit state, quiz counters and the progress
  map are all preserved untouched.
- No change to the 2PL IRT probability, Elo calibration, BKT transition, ZPD
  rule band or LinUCB. Unit segmentation is unchanged, so `units-1.2` cache
  validity is preserved. The 50/50 blend weight is a conservative default; it can
  be tuned later once real reading data is available.

### 3. Files changed

- `adaptive/engine.py` — `AdaptiveEngine.reapply_prior`.
- `app.py` — `/api/user/update-questionnaire` calls the engine after saving.
- `tools/selfcheck_adaptive.py` — offline regression case for the prior refresh.

### 4. Verification

- `python -m py_compile adaptive/engine.py app.py` — OK.
- `tools/selfcheck_adaptive.py` (offline) — all checks passed, including the new
  `reapply prior: theta re-weighted, events/elo/mastery preserved` case.
- `tools/e2e_adaptive_http.py` (HTTP, port 5055) — health, guest, prepare,
  plan/unit match, replan, quiz, answer, feedback, profile all OK.
- `tools/ui_selfcheck.py` (headless Chrome) — ALL GREEN: panel/TOC render, units
  expand, reading font/size/colour applied, panel chrome sans, no horizontal
  overflow, no U+FFFD replacement chars, panel width sane, BUILD terms-first,
  SKIM reveal present.

### 5. Known issues carried over (not changed this cycle)

- **Independent reader-profile dashboard:** `/api/v2/profile` already returns the
  progress map and per-state summary, but the frontend never renders it as a
  standalone view.
- **URL / link paste reading:** the backend has no URL-fetch route; adding one
  needs a fetch guard (timeout, size cap), paywall / anti-scrape fallback and a
  copyright notice before it can ship.
- **Server-side typeset PDF export:** only browser print-to-PDF exists; a
  server-rendered reportlab/WeasyPrint PDF needs an embedded CJK font and a
  heavier dependency set.
- **Mode-aware text rewriting (Phase B):** rewriting the same unit at different
  depths would call an LLM and needs source-citation validation; the engine is
  deliberately LLM-free and deterministic, so this awaits an explicit decision.
- **Human-rated difficulty validation:** calibration still has no labelled
  difficulty dataset to validate against.

---

## 2026-12-15 — patch 2.2.1: ranked CLOZE distractors, PDF last-page memory

### 1. Changes

1. **CLOZE distractors ranked instead of taken in document order.** Candidate
   wrong options are now collected from every other unit and scored
   deterministically: prefer the same PMER unit type first, then the closest
   item difficulty `b`, then longer terms as a tiebreak. The previous code
   picked whatever terms appeared first in unit order, so a TERM gap could
   receive distractors drawn from an unrelated METHOD unit. The answer key,
   option count (three distractors when available) and shuffle seed are
   unchanged.
2. **PDF viewer remembers the last viewed page.** The page number shown by
   PDF.js is persisted to `localStorage` after each render; when the document
   reloads the saved page is restored and clamped to the valid range. Only the
   page number is stored; no document copy is cached client-side.
3. **Cache busting.** `main.js` → `?v=137`.

### 2. Concepts and algorithms touched

- Item-writing / distractor quality: a plausible distractor shares the unit's
  semantic register and difficulty band. Same-type matching is a proxy for
  register; closeness to `b` keeps wrong options out of reach of readers who
  should already know the correct term. This is a selection heuristic on top of
  the existing item, not a change to the IRT 2PL probability, Elo calibration,
  BKT mastery, ZPD band or LinUCB.
- No ability estimate, mastery value or item `b` is modified. Unit segmentation
  is unchanged, so `units-1.2` cache validity is preserved.
- Last-page memory is pure UI bookkeeping in the same class as the 2.2.0
  reading-progress checkpoint; it does not feed the policy or re-plan.

### 3. Files changed

- `adaptive/engine.py` — `_build_item`: ranked distractor candidate list.
- `static/js/main.js` — PDF.js closure: restore saved page on load, persist
  current page after render.
- `templates/index.html` — `main.js` version bump to `?v=137`.

### 4. Verification

- `python -m py_compile adaptive/engine.py` — OK.
- `node --check static/js/main.js` — OK.
- `tools/selfcheck_adaptive.py` (offline) — all checks passed (unitise, model,
  policy, bandit, replan, engine persistence).
- `tools/e2e_adaptive_http.py` (HTTP, port 5055) — health, guest, prepare,
  plan/unit match, replan, quiz, answer, feedback, profile all OK.
- `tools/ui_selfcheck.py` (headless Chrome) — ALL GREEN: panel/TOC render, units
  expand, reading font/size/colour applied, panel chrome sans, no horizontal
  overflow, no U+FFFD replacement chars, panel width sane, BUILD terms-first,
  SKIM reveal present.

### 5. Known issues carried over (not changed this cycle)

- **Questionnaire backfill for existing learners:** updating the intake
  questionnaire still does not re-weight an existing learner's stored θ; the
  prior only applies to a fresh state. Re-prior must preserve observed events,
  Elo and mastery, and needs a deliberate blending rule, so it is left for a
  dedicated change rather than folded into a patch.
- **Independent reader-profile dashboard:** `/api/v2/profile` already returns the
  progress map and per-state summary, but the frontend never renders it as a
  standalone view.
- **URL / link paste reading:** the backend has no URL-fetch route; adding one
  needs a fetch guard (timeout, size cap), paywall / anti-scrape fallback and a
  copyright notice before it can ship.
- **Server-side typeset PDF export:** only browser print-to-PDF exists; a
  server-rendered reportlab/WeasyPrint PDF needs an embedded CJK font and a
  heavier dependency set.
- **Mode-aware text rewriting (Phase B):** rewriting the same unit at different
  depths would call an LLM and needs source-citation validation; the engine is
  deliberately LLM-free and deterministic, so this awaits an explicit decision.
- **Human-rated difficulty validation:** calibration still has no labelled
  difficulty dataset to validate against.

---

## 2026-12-15 — patch 2.2.0: chart zoom fix, print/PDF export, reading-progress resume

### 1. Changes

1. **Mind-map / chart zoom fixed on both render paths.** A shared
   `attachMermaidZoom(toolbar, zoomContainer)` controller replaces the inline
   handler in the first mermaid render path; the second render path previously
   rendered empty zoom buttons with no listeners and now gets the same wrapper,
   level label and wired buttons. Zoom range stays 0.5x–2.0x; the zoom wrapper
   uses `min-width: max-content` so a scaled-up chart does not get clipped by
   its scroll container. Buttons carry + / − labels and hover titles.
2. **Interpretation export via print-to-PDF.** A "Print / PDF" button sits next
   to the existing download button. `printInterpretation()` calls
   `window.print()`; a `@media print` stylesheet hides navigation, action bars,
   the adaptive panel and chart toolbars, keeps only the results section on a
   white page, and relaxes inner overflow. The existing plain-text download is
   untouched. No server-side PDF library is introduced.
3. **Reading-progress checkpoint and resume.** On every feedback event the
   engine records `progress[paper_id] = {last_unit, updated}` in the learner
   state. The plan response now carries a `resume` pointer; when the panel
   renders it highlights the last read unit (accent border ring) and smooth-
   scrolls to it. `/api/v2/profile` also exposes the whole progress map.
4. **Cache busting.** `premium.css` → `?v=135`, `main.js` → `?v=136`,
   `adaptive.js` → `?v=135`, `translations.json` fetch → `?v=136`; new
   `print-pdf` i18n key added for en/zh.

### 2. Concepts and algorithms touched

- No learner-model change: IRT 2PL, Elo, BKT, ZPD rule band and LinUCB are
  untouched. The progress entry is session bookkeeping attached to the existing
  per-user state; it does not alter ability estimation or item calibration.
- Resume is a pure checkpoint: the last visited unit id and a timestamp are
  stored, returned with the plan, and used only for scroll/highlight. It never
  re-ranks or re-plans by itself; the plan itself still comes from `_plan`.
- Print export relies on the browser's native print pipeline, keeping Chinese
  text and layout stable without embedding a CJK font server-side.

### 3. Files

- `adaptive/engine.py` — progress recorded in `feedback`; `resume` added to
  `_assemble`; `progress` map added to `profile`.
- `static/js/main.js` — `attachMermaidZoom` helper; both mermaid paths use it;
  `printInterpretation()` added.
- `static/js/adaptive.js` — resume card highlight + scroll after render.
- `static/css/premium.css` — `@media print` block; `.adaptive-card.is-resume`
  accent ring.
- `templates/index.html` — print button; asset version bumps.
- `static/lang/translations.json` — `print-pdf` en/zh strings.
- `static/js/language.js` — translations cache query bumped.
- `docs/CHANGELOG-adaptive.md` — this entry.

### 4. Verification

- `py_compile app.py adaptive/engine.py adaptive/api.py`: OK.
- Resume probe: after `prepare` + `feedback`, `replan` returns
  `resume.last_unit` matching the fed-back unit; `profile.progress` contains
  the paper id.
- `tools/selfcheck_adaptive.py`: all checks passed.
- `tools/e2e_adaptive_http.py`: HTTP layer OK.
- `tools/ui_selfcheck.py`: ALL GREEN (panel/TOC render, expansion, reading
  font/size/colour, panel chrome sans, no horizontal overflow, no U+FFFD,
  sane width, terms-first in BUILD, reveal in SKIM).
- `translations.json` parses; `node --check` passes for `main.js`,
  `adaptive.js`, `language.js`.

### 5. Open issues and next steps

- The original-paper PDF viewer scroll position is not yet persisted; refresh
  restores the cached file and settings but not the exact scroll offset.
- Export is print-to-PDF only; a server-side typeset PDF (reportlab/
  WeasyPrint with embedded CJK font) is still a later option if a fixed-layout
  handout is wanted.
- Link/URL paste reading remains deferred: it needs a fetch route, URL
  validation, size/timeout guards and a paywall/anti-scrape error policy.
- Earlier backlog unchanged: mode-aware text rewriting, human-rated
  cold-start difficulty validation, semantic distractors, standalone profile
  dashboard, questionnaire backfill for existing learners.

---

## 2026-12-15 — patch 2.1.1: cleaner PDF extraction, aligned upload size, DOCX dep

### 1. Changes

1. **PyMuPDF as first-choice PDF extractor (backend, additive).**
   `extract_text_from_pdf_advanced()` now opens with PyMuPDF (`fitz`), whose
   layout reconstruction keeps words and line breaks intact far better than the
   old PyPDF2-first chain. It is an optional guarded branch: if `pymupdf` is
   absent it falls through to PyPDF2 → pdfplumber → pdfminer unchanged.
   Encrypted PDFs still return the explicit "encrypt" message.
2. **Ligature expansion in text cleanup.** `_normalize_pdf_text()` now expands
   the common Latin ligatures ﬁ→fi, ﬂ→fl, ﬀ→ff, ﬃ→ffi, ﬄ→ffl, ﬅ/ﬆ→st, in
   addition to hyphen-break joining, U+FFFD removal and whitespace folding.
3. **Upload size limit aligned to 20 MB.** Backend `MAX_CONTENT_LENGTH` was
   16 MB while the frontend check and help copy said 20 MB; the backend is now
   20 MB and every en/zh help string that mentioned 16 MB was updated to 20 MB.
4. **Dependencies.** `pymupdf==1.28.0` is pinned in `requirements.txt`; the
   local Python 3.13 environment now also has `python-docx==1.1.0`, so the
   DOCX branch can be exercised locally (it was previously ImportError-skipped).

### 2. Concepts and algorithms touched

- No learner-model change this round. IRT 2PL, Elo calibration, BKT mastery,
  ZPD rule band and LinUCB hand-over are untouched; only upstream source text
  feeding them is cleaner.
- The extractor chain is a fallback pipeline: prefer the engine that best
  preserves reading order, keep older engines as degradation paths. The
  normalization step stays lossless with respect to wording — no rewriting,
  summarising or fabricated content.

### 3. Files

- `app.py` — fitz first-choice branch; ligature map in `_normalize_pdf_text`;
  `MAX_CONTENT_LENGTH` = 20 MB.
- `requirements.txt` — add `pymupdf==1.28.0`.
- `static/lang/translations.json` — en/zh help strings 16 MB → 20 MB.
- `static/js/main.js` — help fallback string 16 MB → 20 MB.
- `static/js/language.js` — translations cache query bumped to `?v=135`.
- `templates/index.html` — `main.js` cache query bumped to `?v=135`.
- `docs/CHANGELOG-adaptive.md` — this entry.

### 4. Verification

- `py_compile app.py`: OK.
- Extraction probe on two real PDFs from `uploads/`: both extracted via
  PyMuPDF; 0 residual ligature codepoints; words such as "Embryology",
  "University", "Mathematics" are intact (previously split mid-word under
  PyPDF2).
- `tools/selfcheck_adaptive.py`: all checks passed (unitise, model, policy L0,
  bandit hand-over, replan, engine persistence).
- `tools/e2e_adaptive_http.py`: HTTP layer OK (health, guest login, prepare,
  unit detail, replan, quiz, answer, feedback, profile).
- `tools/ui_selfcheck.py`: ALL GREEN — panel/TOC render, expansion, reading
  font/size/colour, panel chrome sans, no horizontal overflow, no U+FFFD,
  sane width, terms-first in BUILD, reveal in SKIM.
- python-docx round-trip: paragraphs and a table read back correctly.

### 5. Open issues and next steps

- Scanned-image PDFs still have no OCR; they fall through to the generic
  guidance message and can be diagnosed via `/api/debug/pdf`.
- Dictionary-level repair of rare mid-word splits from hostile layouts is not
  implemented; PyMuPDF already removes the common PyPDF2 artifacts, but an
  edge case may still slip through.
- Phase B mode-aware text rewriting, human-rated cold-start difficulty
  validation, semantic distractors, a standalone profile dashboard, and
  questionnaire backfill for existing learners remain open.

---

## 2026-12-15 — patch 2.1.0: PDF input cleanup + plain-language intro highlights

### 1. Changes

1. **PDF input normalization (backend, additive).** New `_normalize_pdf_text()`
   in `app.py`: joins hyphenated line breaks (`collec-\ntion` → `collection`),
   drops U+FFFD replacement characters, and collapses runs of whitespace. It
   is applied to every successful extraction branch (PyPDF2, pdfplumber,
   pdfminer) before the cleaned text reaches both the legacy interpretation
   prompt and the adaptive `prepare()` call. Content is not rewritten or
   summarised.
2. **Intro page — plain-language highlights.** A new "How ANSAPRA adapts"
   section sits after the development philosophy: four cards explain, in
   non-technical language, (1) source-bound unit splitting, (2) level-matched
   per-unit reading mode, (3) profile updates after answering, and (4)
   traceable, non-fabricated planning. zh/en strings added to
   `static/lang/translations.json`; a responsive two-to-one card grid was
   added to `premium.css` using the existing paper/line/accent tokens.
3. **Asset cache busting.** `premium.css` → `?v=134`, `language.js` →
   `?v=135`, `translations.json` fetch → `?v=134`.

### 2. Concepts and algorithms touched

- No learner-model change this round. The IRT 2PL pass probability, Elo item
  calibration, BKT concept mastery, ZPD rule band and LinUCB hand-over are
  untouched; only the text fed into them is cleaned upstream.
- The intro cards restate the existing pipeline in plain terms: PMER
  proposition unitisation with verified spans, the L0 ZPD rule band (with L1
  LinUCB after 16 events), five-dimension theta + BKT mastery updates, and the
  deterministic, evidence-bound planning guarantee.

### 3. Files

- `app.py`: `import re`, `_normalize_pdf_text()`, applied in all three
  extraction return paths.
- `templates/index.html`: highlights section markup; CSS/JS version bumps.
- `static/css/premium.css`: `.highlight-grid`, `.highlight-card`,
  `.highlight-num`, responsive media query.
- `static/lang/translations.json`: 10 new keys in each locale.
- `static/js/language.js`: translations cache-bust query.

### 4. Verified

- `tools/selfcheck_adaptive.py`: offline all green — 10 units, spans
  verified; IRT / Elo / BKT / theta behave; L0 policy splits weak vs strong;
  bandit switches to L1 after 16 events; replan keeps stored units/ids.
- `tools/e2e_adaptive_http.py`: HTTP all green — guest login, 10-unit plan,
  unit detail matches preview, replan keeps units/ids, cloze quiz, answer
  returns `b_delta / ability / reward`, profile records events.
- `tools/ui_selfcheck.py`: ALL GREEN — panel renders, TOC matches cards,
  units expand, reading font/size/colour applied, panel chrome sans, no
  horizontal overflow, zero U+FFFD, BUILD terms and SKIM reveal present.
- Health: `/v2-demo` 200, `/api/v2/health` 200, `/login` 200; new markup and
  CSS/i18n bundles return 200; `app.py` compiles; CSS braces balanced.

### 5. Known limits / next

- **DOCX dependency gap (local):** `python-docx` is not installed in the
  local Python 3.13 interpreter, so DOCX upload fails locally; the production
  deployment environment may differ. `pdfplumber` and `pdfminer` are also
  absent locally, leaving PyPDF2 as the only active extractor locally.
- PyPDF2 still inserts mid-word spaces in layout-heavy PDFs (e.g.
  "Embryolog y"); dictionary-based dehyphenation was not attempted this round.
- Frontend file-size guard says 20 MB while the backend
  `MAX_CONTENT_LENGTH` is 16 MB; message alignment is still open.
- Scanned / encrypted PDFs return generic guidance; `/api/debug/pdf` remains
  the troubleshooting endpoint.
- Earlier backlog unchanged: per-mode text rewriting (Phase B inflate),
  cold-start difficulty validation against human ratings, semantic
  distractors, standalone reader dashboard, questionnaire backfill for
  existing learners.

---



### 1. Changes

1. **Fix — cached-paper replan.** `GET /api/v2/paper/<paper_id>` used to call
   `prepare()` again on the *first unit's text*, which re-unitised a single
   sentence and returned a plan that no longer matched the stored paper. The
   engine now exposes `replan(user, paper_id, language)`: it loads the cached
   paper, keeps the original units, spans and offsets, and only refreshes the
   mode assignment, navigation labels and banner against the current learner
   state. The shared response assembly is factored into `_assemble()` so
   `prepare` and `replan` cannot drift.
2. **Add — read-only `/v2-demo` smoke endpoint.** A session-free, state-free
   route returning the engine version, the four modes and two static example
   units. It exists so the scheduled health check has a real 200 target; it
   reads no learner record and writes nothing to `data/`.
3. **Tests.** Replan regression added to both `tools/selfcheck_adaptive.py`
   (offline: replanned unit ids and count match the cached paper) and
   `tools/e2e_adaptive_http.py` (HTTP: refetch keeps the stored units/ids).

### 2. Concepts and algorithms touched

- No new learner model this round. The fix protects the existing IRT / Elo /
  BKT state: a returning reader's cached plan must not be rebuilt from a
  truncated sentence, otherwise the per-unit `b` and mastery keys would no
  longer line up with the stored paper.
- `replan` re-runs the same L0 rule layer and (after the event threshold) the
  LinUCB contextual bandit over the cached units; it does not re-estimate
  cold-start difficulty.

### 3. Files

- `adaptive/engine.py`: new `replan()`, extracted `_assemble()`.
- `adaptive/api.py`: `GET /paper/<id>` now calls `replan`.
- `app.py`: new `/v2-demo` route.
- `tools/selfcheck_adaptive.py`, `tools/e2e_adaptive_http.py`: replan
  assertions.

### 4. Verified

- `tools/selfcheck_adaptive.py`: 10 units, spans verified; model, policy and
  bandit switch behave; replan keeps stored units and ids; quiz/answer/
  feedback/profile round-trip through disk.
- `tools/e2e_adaptive_http.py`: guest login; 10-unit L0 plan; unit detail
  matches preview; refetch keeps 10 stored units/ids; 4-option deterministic
  cloze; answer returns `b_delta / ability / reward`; profile events recorded.
- `tools/ui_selfcheck.py`: reading font / size / colour reach the prose,
  panel chrome stays serif-sans, no horizontal overflow at 1000 px and 430 px,
  zero U+FFFD, BUILD term strip and SKIM reveal present.
- Health: `/` returns 302, `/login` returns 200 with the panel mounted and no
  icon-font classes; the error log contains only Werkzeug INFO access lines,
  no traceback.

### 5. Known limits (unchanged from 2026-12-09)

- Per-mode text rewriting (Phase B "inflate") is still open; adaptation works
  on selection, ordering and presentation.
- Cold-start difficulty is a surface prior, not validated against human
  ratings.
- Quiz items are cloze or role questions only.

---

## 2026-12-09 — v2 engine lands (engine 2.0.0, units-1.2)

### 1. What "adaptive" means here

Four different things change at runtime, not one:

| Lever | What changes | Where |
| --- | --- | --- |
| Ordering | when the reader's ability estimate is below −0.8, term units are promoted to the front as pre-teaching | `engine._plan` |
| Mode per unit | every unit gets its own SKIM / BUILD / DEEP / CHECK decision from the same reader | `policy.choose` |
| Presentation | SKIM shows a gist clause plus a reveal control, BUILD shows the term strip before the sentence, DEEP appends extracted data points, CHECK opens a quiz immediately | `static/js/adaptive.js` |
| Model state | after each answer the item difficulty, the five ability dimensions, concept mastery and the predicted pass rate all move on screen | `engine.feedback` |

### 2. Concepts, theory and algorithms

- **Unit as the teaching grain.** Paragraph → sentence → unit. Each unit carries
  exact `start` / `end` offsets and the build asserts `text[start:end] == text`,
  so every later judgement is bound to quotable evidence.
- **Functional layering (PMER).** Units are typed as TERM, CONTEXT, METHOD,
  EVIDENCE or CLAIM by cue-lexicon scoring. A unit may only be TERM when it is a
  single sentence; otherwise the highest-scoring type wins and numeric content
  falls back to EVIDENCE.
- **Cold-start difficulty.** Six surface features (length, term density, numeric
  density, syntactic load, code-switching, concept novelty) are combined into a
  weighted deviation, compressed with tanh, then **z-scored inside the paper**
  and clipped to ±2.5. The within-paper standardisation is the fix for the
  "short abstracts label every unit as hard" artefact.
- **Item response theory (2PL form).** pass probability
  `p = 1 / (1 + exp(-a * (θ - b - δ)))`, with θ a five-dimension ability vector
  (vocab, concept, method, statistics, language; weights .30/.32/.16/.14/.08)
  and δ the mode offset (SKIM −0.55, BUILD −0.10, DEEP +0.22, CHECK +0.38).
- **Elo as an online calibrator.** After an answer, `b` is corrected with
  `K = 0.8 / (1 + n / 12)` and written back to the paper-level item bank, so the
  same passage gets easier for later readers who answered the same item.
- **Bayesian knowledge tracing.** The first three concepts of a unit update with
  slip .10 / guess .20 / learn .12, then decay with a 21-day half-life.
- **Zone of proximal development + mastery learning (rule layer, L0).**
  `p ≥ .72 → DEEP`, `≥ .62 → BUILD`, `≥ .45 → SKIM`, else BUILD with
  `scaffold_forced`. Overrides: EVIDENCE is never downgraded below DEEP or
  scaffolded; TERM units drop to BUILD; mastered readers (≥ .85) on CLAIM/TERM
  get CHECK.
- **LinUCB contextual bandit (L1).** One ridge regression per mode,
  score `exploit + α · sqrt(xᵀ A⁻¹ x)` with α = .55, λ = 1.0, 18-dimensional
  context (bias, five θ dims, mastery, unit type one-hot, previous mode
  one-hot, position). It only takes over after 16 logged events, and during the
  cold-start hand-over it may move the rule choice by a single step only.
- **Composite reward.** `.5 · quiz + .3 · completion + .2 · marked`, or
  `.6 / .4` when no quiz was served.
- **Deterministic generation.** Cloze items are seeded by `unit_id + term`, the
  answer key never leaves the server, and no LLM is called anywhere in the
  pipeline, so a generated item cannot hallucinate.
- **Adaptive presentation.** Fragment hiding (SKIM gist + reveal), fragment
  ordering (BUILD term strip first), annotation (DEEP data-point chips) and
  problem insertion (CHECK auto-quiz) — the four classical presentation-level
  adaptations, done without rewriting the source text.

### 3. Files

- New package `adaptive/`: `text_utils.py`, `units.py`, `model.py`,
  `policy.py`, `store.py`, `engine.py`, `api.py`, `__init__.py`.
- `app.py`: blueprint registration behind try/except, `prepare()` call inside
  `/api/interpret`, `adaptive` added to the response.
- `templates/index.html`: `#adaptive-panel` mount point, asset version `?v=134`.
- `static/js/adaptive.js` (new), `static/js/main.js` (mount call),
  `static/css/premium.css` (panel styles, priority fix, presentation extras).
- `tools/selfcheck_adaptive.py`, `tools/e2e_adaptive_http.py`,
  `tools/ui_selfcheck.py` (new).

### 4. Verified

- `tools/selfcheck_adaptive.py`: 10 units, spans verified, all five types
  present; IRT / Elo / BKT / θ move in the right direction; weak reader →
  BUILD, strong reader → DEEP; bandit switches to L1-LinUCB after 16 events;
  prepare → quiz → answer → feedback → profile round-trips through disk.
- `tools/e2e_adaptive_http.py`: real HTTP against a running instance —
  guest login, 10-unit plan with mixed modes and mixed navigation states,
  unit detail equals the plan preview, 4-option cloze, answer returns
  `b_delta / ability / reward`, profile shows the logged events.
- `tools/ui_selfcheck.py`: headless Chrome probe on the real `premium.css` +
  `adaptive.js`. Reading font / size / colour reach the prose
  (`STKaiti`, `19px`, `rgb(138,92,115)`), panel chrome stays serif-sans,
  no horizontal overflow at 1000 px and 430 px, zero U+FFFD replacement
  characters, BUILD shows the term strip, SKIM shows the reveal control.

### 5. Fixed during self-check

- `body .page-content p` was forcing the adaptive prose back to 15.5 px ink
  grey, which made the reading-font and reading-colour settings look broken.
  Fixed with a same-level selector plus `!important` on `.adaptive-text`.
- The whole panel inherited the reader's chosen reading font; chrome is now
  pinned to `--sans`, only prose uses `--reading-*`.
- Concept extraction ranked plain words ("prepared", "samples", "cultures")
  above real terminology. Added a stop list and a technical-morphology bonus;
  `ALGO_VERSION` bumped to `units-1.2` so cached papers rebuild.

### 6. Known limits / next

- Text is not rewritten per mode yet. The "inflate" half of the two-stage
  design (re-rendering a unit at skim / build / deep depth) is still open;
  current adaptation works on selection, ordering and presentation.
- Cold-start difficulty is a surface prior, not yet validated against human
  difficulty ratings.
- Quiz items are cloze or role questions only; no distractor generation from a
  semantic model.

