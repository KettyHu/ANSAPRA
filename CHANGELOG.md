# Changelog

All notable changes to ANSAPRA are recorded here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [Semantic Versioning](https://semver.org/).

## [2.2.24] — 2026-12-28

### Fixed
- **Concept mastery now actually forgets (21-day half-life).** `adaptive/model.py` shipped `decay()` and documented "exponential forgetting so mastery decays between sessions" (and the docs / intro page promise a 21-day forgetting curve), but nothing ever called it: a concept mastered weeks ago kept its BKT posterior `p` forever. As a result `policy.rule_choice()` kept serving `CHECK` ("mastery_high_check") for long-untouched concepts, `engine.feedback()` fed the stale posterior into `bkt_update()` as if the concept had just been drilled, and `GET /api/v2/profile` ranked `concepts_strong` / `concepts_weak` on raw stored `p`. New `model.MASTERY_HALF_LIFE_DAYS` + `model.mastery_now(entry, now_ts=None)` return the forgetting-adjusted mastery `p · 2^(−Δt/21d)` from the entry's stored `t`; `rule_choice()`, `feedback()` (BKT now conditions on the decayed prior) and `profile()` all use it. Existing learner state needs no migration — every mastery entry already stores `t`, so old values decay retroactively.

### Changed
- `adaptive/engine.py`: `VERSION` 2.0.1 → 2.0.2 (reported by `GET /api/v2/health`).
- `tools/selfcheck_adaptive.py`: new `check_mastery_decay()` case (half-life halving, stale mastery no longer triggers `CHECK`, BKT conditions on the decayed prior, profile reports effective `p`).
- `tools/selfcheck_adaptive.py` (sync 2026-12-28): also carries 2.2.23's `check_elo_isolation()` case, so the GitHub copy and the local Windows copy are one file again and all 9 checks run in a single pass.
- `docs/CHANGELOG-adaptive.md`: 2026-12-28 entry with the algorithm rationale and why `ALGO_VERSION` stays `units-1.2` (cached unit spans / ids / cold-start `b` are unchanged, and bumping it would change every `paper_id`, orphaning per-paper Elo keys and resume progress).

### Verified
- `python3 -m py_compile app.py adaptive/model.py adaptive/policy.py adaptive/engine.py tools/selfcheck_adaptive.py` — OK.
- `python3 tools/selfcheck_adaptive.py` — all checks pass, including the new mastery-decay case.
- `python3 tools/e2e_adaptive_http.py` (Flask on `PORT=5055`, `SESSION_COOKIE_SECURE=0`): health `"version": "2.0.2"`, full round-trip OK; `/login` 200, `/v2-demo` 200, `/` 302 → `/login`; log has no traceback.
- Live HTTP probe: concept at `p=0.95` → unit served `CHECK` (`mastery_high_check`); five half-lives later profile reports `0.0297` and the unit falls back to `SKIM`; a wrong answer then leaves mastery at `0.123` (undecayed would be ≈0.586).
- `python3 tools/ui_selfcheck.py --chrome /usr/local/bin/chromium` — ALL GREEN.
- No JS/CSS/template changes, so no `?v=` cache-buster was bumped. Run on the Linux cloud clone of `main` (local Windows machine was unreachable this round).

### Backlog (next candidates, take the first item each round)
1. Phase B "inflate": on-demand per-unit rewriting at skim / build / deep depth (largest open item in `docs/ANSAPRA-adaptive-reading-architecture.md`).
2. Cold-start unit difficulty validated against human ratings (Spearman ρ ≥ 0.6 on 30 rated units).
3. Quiz item types beyond CLOZE / ROLE (e.g. PMER role classification or evidence-linking items).
4. Verify the production server's PyMuPDF supports `insert_text(fill_opacity=…, morph=…)` so PDF watermarks are not silently skipped.
5. Surface θ, mastery and next-paper recommendation from `GET /api/v2/profile` on a profile view.
6. Settings font cards: `.font-name` titles still follow the reading font (`--sans` remap); decide whether to pin them.
7. Settings copy says "不超过5MB" while the upload check allows 20MB — align the wording.
8. "Mastered" units: the banner says the contents list collapses them (`adaptive.js` `buildToc()`), but every chip is still rendered — add the collapse or align the copy.
9. `tools/selfcheck_adaptive.py`: the two copies were merged on 2026-12-28 (both `check_elo_isolation()` and `check_mastery_decay()` now live in the GitHub copy) — keep `tools/` on the push whitelist so they do not drift again.

## [2.2.23] — 2026-12-26

### Fixed
- **Per-reader Elo calibration no longer leaks between papers.** Unit ids are only unique inside one paper (`u01`, `u02`, …), but `adaptive/engine.py` stored the reader's personal difficulty estimate in `state["elo"]` / `state["elo_obs"]` under the bare unit id. Answering `u01` in one paper therefore silently overrode the cold-start difficulty of `u01` in every other paper the same reader opened, and flagged it as `b_source: "elo"`. Both maps are now keyed `"<paper_id>:<unit_id>"` (new `AdaptiveEngine._elo_key()` helper, used by `_plan()` and `feedback()`), so a calibration only applies to the paper it came from. Old bare-key entries are ignored — they can no longer be attributed to a paper and would only reintroduce the leak — so affected units restart from cold-start difficulty and re-calibrate within a unit or two.
- **`engine.answer()` validates `choice_index`.** A missing, non-integer or out-of-range index used to be graded as an ordinary wrong answer and moved Elo, θ and BKT on that basis. It now raises `ValueError` (HTTP 400 from `POST /api/v2/answer`) before anything is recorded.

### Changed
- `adaptive/engine.py`: `VERSION` 2.0.0 → 2.0.1 (reported by `GET /api/v2/health`).
- `tools/selfcheck_adaptive.py`: new `check_elo_isolation()` case (two papers sharing unit ids, no cross-paper leak, choice-index bounds).

### Verified
- `python -m py_compile app.py adaptive/engine.py` — OK.
- `python tools/selfcheck_adaptive.py` — all checks pass, including `[ok] elo isolation: per-paper key, no leak across papers, choice bounds checked`.
- Local Flask on `PORT=5055` with `SESSION_COOKIE_SECURE=0` (plain HTTP): `GET /` 200, `GET /v2-demo` 200, `GET /api/v2/health` returns `"version": "2.0.1"`, `tools/e2e_adaptive_http.py` full round-trip OK (guest → prepare 10 units → unit detail → replan → quiz → answer → feedback → profile); server log contains only access lines, no traceback.
- No JS/CSS/template changes this round, so no `?v=` cache-buster was bumped.

### Backlog (next candidates, take the first item each round)
1. Phase B "inflate": on-demand per-unit rewriting at skim / build / deep depth (largest open item in `docs/ANSAPRA-adaptive-reading-architecture.md`).
2. Cold-start unit difficulty validated against human ratings (Spearman ρ ≥ 0.6 on 30 rated units).
3. Quiz item types beyond CLOZE / ROLE (e.g. PMER role classification or evidence-linking items).
4. Verify the production server's PyMuPDF supports `insert_text(fill_opacity=…, morph=…)` so PDF watermarks are not silently skipped.
5. Surface θ, mastery and next-paper recommendation from `GET /api/v2/profile` on a profile view.
6. Settings font cards: `.font-name` titles still follow the reading font (`--sans` remap); decide whether to pin them.
7. Settings copy says "不超过5MB" while the upload check allows 20MB — align the wording.

## [2.2.22] — 2026-12-23

### Fixed
- **Font sample cards no longer follow the reading font/size.** `reading-typography.js` applied the chosen reading font family and scaled font size (`--reading-scale`) to every node inside `#settings-page`, including the six `.font-option` cards, so each card's sample text was re-rendered in the currently selected reading font (all cards looked identical) and grew/shrunk with the size slider. `.font-option`, `.font-preview`, `.font-sample`, `.font-name` and `.font-description` are now excluded from `EXCLUDE`, so each card shows its own typeface at the fixed 15px sample size; the separate "Live Preview" box still follows the reader settings.

### Changed
- Cache-busting version: `reading-typography.js?v=3` in `templates/index.html`.

## [2.2.21] — 2026-12-22

### Fixed
- **Background opacity was lost on "Save settings".** `saveSettings()` rebuilt `visualSettings` from the form and wrote it back to `localStorage` without `custom_background_opacity`, so every save silently reset the slider to the 60% default (and other paths reading it saw `undefined`). The previous opacity is now carried over, exactly like `custom_background`.
- **Custom background is re-applied after every settings apply.** `applySettings()` in `main.js` now re-applies the saved custom background (with its opacity) after the theme palette is set, so saving, logging in or restoring server-side settings no longer drops the image.
- `applyCustomBackground()` now writes the image URL quoted and escaped (`url("…")`, `"` → `%22`, whitespace → `%20`), fixing data URLs that previously produced an invalid CSS declaration and left the background blank.

### Changed
- **The Custom Background Image block moved to the top of the Visual Settings tab** (it used to sit at the very bottom of a long page, below the fold). Applying an image scrolls the opacity row into view.
- **Live preview inside the settings card:** a 96px thumbnail (`#bg-opacity-preview` + `#bg-opacity-veil`) shows the image with the same theme-paper veil as the page, updating while the slider is dragged; the range input uses the theme accent colour.
- Cache-busting versions: `premium.css?v=149`, `main.js?v=152`, `settings.js?v=140` in `templates/index.html`.

## [2.2.20] — 2026-12-22

### Added
- **"Download all questions" for Adaptive Reading.** A new button in the adaptive panel header (`.adaptive-export`) calls `exportAdaptiveQuestions()`, which POSTs to the new `POST /api/v2/questions` endpoint (`adaptive/engine.py: quiz_bank()`). The endpoint returns every unit's check question as an HTML fragment — question cards with source stem and options, plus a "参考答案与解析 / Answer key" section with the correct letter and explanation. The frontend feeds that HTML to `POST /api/export-pdf` (now accepting optional `heading` and `filename`, sanitised by `_safe_export_filename`) and downloads the result as `自适应阅读题目_<date>.pdf` / `ANSAPRA_AdaptiveQuestions_<date>.pdf`; when the server PDF engine is unavailable it falls back to the bundled html2pdf renderer.
- **Watermark on every export.** Server-side PDFs (interpretation, question set) are stamped page by page by `_stamp_pdf_watermark()` with a diagonal tiled "ANSAPRA · ansapra.com" label at 10% opacity, plus the signed-in user's email on a second line. Client-side exports carry the same tiled mark: the html2pdf fallback uses a tiled SVG background (`buildWatermarkBackground`), the print window and the interpretation print view embed a fixed `.wm-overlay`, and chart downloads (`downloadChart`) add rotated watermark text to exported SVG and PNG files.
- **Adaptive Reading survives a page refresh.** `savePageState()` now also stores `adaptivePaperId` and the last adaptive payload in `pageState` (localStorage, with quota fallback and server-side persistence via the new `adaptive_paper_id` field in `/api/save-interpretation`). On restore, `restoreAdaptivePanel()` re-renders the cached plan immediately and then fetches `GET /api/v2/paper/<paper_id>` to redraw the latest re-planned state. Per-unit answers are kept in `localStorage['ansapraAdaptiveAnswers_<paper_id>']` and shown as "已作答 / Answered" chips after reload. History entries reopened from the sidebar also re-plan their adaptive panel.

### Changed
- `adaptive.js` header layout and `.adaptive-export` / `.adaptive-chip-done` styles added to `premium.css`.
- `app.py`: `/api/export-pdf` accepts optional `heading` and `filename`; `/api/v2/questions` added; `_EXPORT_PDF_CSS` covers question cards and the answer key.
- Cache-busting versions: `premium.css?v=148`, `main.js?v=151`, `adaptive.js?v=136` in `templates/index.html`.

## [2.2.19] — 2026-12-22

### Added
- **Draggable split panes in the full-screen interpretation view.** Both dividers of `showFullScreenInterpretation()` are now real splitters: `#interp-splitter-v` between the original-paper pane and the interpretation/charts column, and `#interp-splitter-h` between "AI解读" and "相关图表", built by the new `setupInterpretationSplitters()` helper in `main.js` and styled as `.interp-splitter` in `premium.css`. Drag with mouse, pen or touch to resize; dragging all the way to the container edge snaps that pane closed (left, right, top or bottom depending on the side), leaving a 22px arrow tab that reopens it by clicking or dragging back. Double-click a divider (or focus it and press Enter/Space) to reset to 50/50; arrow keys nudge by 2%, Home/End collapse. The chosen split is persisted per browser in `localStorage` (`ansapraFullscreenSplitX` / `ansapraFullscreenSplitY`).
- The fixed 2px `border-right` / `border-bottom` lines on the panes are replaced by 10px splitter strips with a dotted grip; panes switched from hard-coded `width/height: 50%` to flex sizing driven by `--split-x` / `--split-y` custom properties on `.fullscreen-modal`.

### Changed
- Cache-busting versions: `premium.css?v=147`, `main.js?v=150` in `templates/index.html`.

## [2.2.18] — 2026-12-22

### Added
- **Background image opacity control.** The Visual Settings page now shows a "Background Opacity / 背景图片透明度" slider (0–100%, step 5, default 60%) whenever a custom background is applied. The chosen image stays the same; a theme-paper-coloured veil (`--paper`, alpha = 1 − opacity) is layered on top via `applyCustomBackground(url, opacity)`, so 100% shows the raw image and 0% hides it completely. The value is stored in `localStorage.visualSettings.custom_background_opacity`, restored on reload (settings page and `language.js`), recalculated when the theme changes, and kept when the user clicks Save (previously saving the visual settings dropped the custom background key). The slider row is hidden after "Remove Background".
- Translation keys `background-opacity` (en: "Background Opacity", zh: "背景图片透明度").

### Fixed
- **Removed the empty strip under the live font preview.** `#font-info` (`.preview-info`, a pale pill with a blue left border) was only filled after picking a Chinese font, so on first open it rendered as a blank bar. The element, `updateFontInfo()` and its CSS rule are gone.

### Changed
- Cache busters: `style.css?v=134`, `settings.js?v=139`, `language.js?v=140`, `translations.json?v=140`.

## [2.2.17] — 2026-12-21

### Added
- **Project guide cards at the bottom of the Introduction page.** A new "More projects & open source" block links out to three destinations in new tabs: **SciPop** (classroom social-media toolkit, live site `https://kettyhu.github.io/SciPop/`), the author's **GitHub profile** (`https://github.com/KettyHu`) and the **ANSAPRA repository** (`https://github.com/KettyHu/ANSAPRA`). Each card shows an icon, a short bilingual description and its URL, with hover/focus states and a single-column layout below 900px.
- Bilingual translation keys (`explore-*`) added to `static/lang/translations.json`; `language.js` now requests `translations.json?v=139`.
- Cache busters: `premium.css?v=146`, `language.js?v=139`.

## [2.2.16] — 2026-12-21

### Fixed
- **Workflow diagram on the Instructions page no longer overflows.** The two diagrams (`ansapra-workflow-zh.png` 7475px wide, `ansapra-workflow-en.png` 10655px wide) were rendered at natural size because of `width: auto; min-width: 1100px; max-width: none`, so only a cropped slice of the flow was visible. They now scale to the content width (`width: 100%; min-width: 0; max-width: 100%; height: auto`), with the figure clipping overflow and the image linked to the full-resolution original (cursor: zoom-in) for anyone who wants to read it up close.
- **"下载 PDF / Download PDF" always downloads a real PDF file — never opens the print dialog.** When the server-side exporter is unavailable (the production ECS Python environment returns `501 pdf_engine_unavailable` because PyMuPDF Story is missing), `downloadResult()` now falls back to a bundled browser-side renderer (`static/js/vendor/html2pdf.bundle.min.js`, html2canvas + jsPDF, lazy-loaded on first use) that lays the interpretation out on A4 with the same typography and triggers a file download named `解读结果_<date>.pdf` / `ANSAPRA_Interpretation_<date>.pdf`. Canvas scale drops to 1 for very long documents to stay under browser canvas size limits. The print-window fallback is removed entirely; the separate "打印 / Print" button keeps its own print entry.
- File size of the client library: `static/js/vendor/html2pdf.bundle.min.js` (~885 KB, served locally, no CDN dependency).
- Cache busters: `premium.css?v=145`, `main.js?v=149`.

## [2.2.15] — 2026-12-21

### Fixed
- **Upload box and loading state alignment.** `body .page-content p { max-width: 76ch }` capped every paragraph inside the interpretation page to ~600px without auto margins, so the format hint, the selected-file line and the appended "正在上传文件到DeepSeek API..." line sat left of centre with ragged wrapped lines.
  - `#loading-section` is now a vertical flex column (`display: flex` set from JS) so the spinner and every status line share one centre axis; the upload-progress message is appended as a direct `<p class="loading-progress">` (bilingual) and previous ones are removed before each run.
  - `.upload-box > p` overrides the 76ch cap and is horizontally centred; `.upload-box .file-info` is capped at `min(100%, 64ch)`, centred as a block with `margin: 14px auto 0`, and left-aligned inside so wrapped filename lines share a clean left edge; empty state is hidden.
- Cache busters: `premium.css?v=144`, `main.js?v=148`.
## [2.2.14] — 2026-12-21

### Changed
- **Download PDF now saves a real PDF file instead of opening the print dialog.** The "下载 PDF / Download PDF" button (`downloadResult()`) posts the rendered interpretation to the new `POST /api/export-pdf` endpoint, which typesets it server-side with PyMuPDF Story (A4, Chinese-capable embedded font subset, heading/list/table/blockquote styles, page footer `ANSAPRA · n / N`) and returns `application/pdf` with an attachment header; the browser receives a blob and downloads `解读结果_<date>.pdf` / `ANSAPRA_Interpretation_<date>.pdf` directly. DOI links in the text stay clickable as PDF link annotations. The separate "打印 / Print" button keeps the browser print window.
- `/api/export-pdf` sanitizes the submitted HTML (strips scripts/styles/iframes/images/`on*` handlers/`javascript:`), limits payload to 800k characters, and returns `501 pdf_engine_unavailable` if PyMuPDF with Story is missing, in which case the frontend falls back to the print window with a notice.
## [2.2.13] — 2026-12-21

### Fixed
- **Links in interpretations are clickable.** Bare URLs in the AI output (for example `https://doi.org/10.1038/nrmicro.2016.142` in "Related papers") were rendered as plain text. `markdownToHTML()` now runs an autolink pass over the text outside `<a>` / `<code>`: every `http(s)://` address becomes a styled `<a target="_blank" rel="noopener noreferrer">` link, trailing punctuation stays outside the link, and the exported PDF keeps the same clickable links.
## [2.2.12] — 2026-12-21

### Fixed
- **The full original PDF survives a page refresh.** Uploaded PDFs were only kept as a temporary in-browser blob and base64 in `localStorage`, so after reloading (or reopening a paper from history) the left panel fell back to extracted text and the whole paper could not be opened again. Now `/api/save-interpretation` stores `pdf_file` with each record, `/api/files/<name>` serves it inline with `Range` support (so the browser PDF viewer can page through large papers; `?download=1` still forces a download), and reload / history reopen restores the PDF viewer from the server. Records saved before this fix are back-matched to their upload via `reading_history.file_info`.
## [2.2.11] — 2026-12-21

Adaptive reading agent 2.2 release: fixes the interpretation window, makes ANSAPRA installable as an app, and ships an Android APK on this release page.

### Added
- **Installable PWA**: `/manifest.webmanifest` (site name, bee icon set, shortcuts) and a root-scoped service worker (`/sw.js`) with an `/offline` fallback page, so ansapra.com can be added to the home screen from Chrome / Edge / Safari.
- **Android app (Capacitor 6 wrapper, `mobile/`)**: loads https://ansapra.com in a native WebView with the bee launcher icon and splash screen. A GitHub Actions workflow builds `app-debug.apk` on every `v*` tag and attaches it to the release.
- **Introduction page** now explains the algorithm behind the interpretation (five-dimension ability vector, 2PL difficulty, Elo-style update, Bayesian Knowledge Tracing, 21-day forgetting curve, ZPD bandit + LinUCB selection) with the project poster and bilingual workflow diagrams.

### Fixed
- **`##` Markdown marks are rendered** instead of showing raw: the interpretation, the AI chat bubbles and the downloaded/printed PDF all share one `markdownToHTML()` renderer (headings, bold, lists, code, tables).
- **Mind map can be zoomed and panned like a web page**: toolbar buttons, Ctrl + mouse wheel, drag-to-pan, and auto-fit, for both SVG and Mermaid diagrams.
- **Original PDF can be annotated and highlighted again**: the text view now offers "Open in new tab" so the browser's built-in PDF viewer provides its full annotation toolbar (the embedded iframe cannot show it).
- **`下载` returns a clean PDF, not a TXT file**, built from a single-column A4 print layout with PT typography and system CJK fallback fonts.
- **Original-paper column no longer collapses** into a thin strip; both result columns keep a measured 1:1 width with safe word wrapping.
- **Reading typography reaches every surface**: font family and size from the reading settings now apply to the settings page, the interpretation modal and the AI chat bubble.

### Changed
- `/api/debug/ai` now probes `GET /v1/models` with the configured Bearer key (anonymous 401 on `/` was a false alarm).
- Root `CHANGELOG.md` stays the single source for release notes.
## [1.2.1] — 2026-11-30

Hotfix for the `500 Internal Server Error` that appeared right after the 1.2.0 files were uploaded.

### Fixed
- **`app.py` no longer crashes when `rate_limit.py` is missing.** The import is wrapped, the decorator degrades to a pass-through and a warning is written to the log. Before this fix, uploading `app.py` on its own raised `ModuleNotFoundError: No module named 'rate_limit'` while the module was still sitting only in the repository, so every request returned 500.
- **`/favicon.ico` falls back to `favicon.png`.** The route used to serve a hard-coded `favicon.ico` that no longer exists, so browsers that request the conventional path got a 404.

### Changed
- The hosting package now ships six files, `rate_limit.py` included.

## [1.2.0] — 2026-11-30

Visual overhaul. The interface is rebuilt as an editorial, journal-style layout: paper-warm canvas, serif display type, hairline rules and a single deep-green accent. No markup structure, route, script or copy was changed, so every feature behaves exactly as before.

### Changed
- **New presentation layer `static/css/premium.css`**, loaded after the legacy sheet. All overrides are scoped to the existing classes, so nothing in `main.js`, `settings.js` or `language.js` needed to change.
- **Typography**: `Noto Serif SC` for page titles, section headings and modal titles; `Inter` for interface text. Numerals and labels use small caps with wide letter-spacing.
- **Header**: translucent sticky bar with a hairline border, letter-spaced wordmark, and an animated underline as the navigation indicator instead of coloured pills.
- **Page frame**: each page opens with a numbered eyebrow (`01`–`04`), a display-size serif title and a single hairline rule; the introduction page carries a large outlined wordmark as a decorative backdrop.
- **Content**: shadowed cards became hairline-separated editorial sections with a 2.05 line-height for body copy; buttons are square-cornered, ink-filled for primary actions and hairline-outlined for secondary ones.
- **Surfaces**: the upload area, results, settings and search blocks share one warm-white surface with a single soft shadow; the upload drop zone carries a faint specimen grid.
- **Auth modal**: deep overlay, warm paper card, wide serif heading, pill language switchers, full-width primary action.

### Added
- Inline SVG monogram in the header. The template previously pointed at `/logo.png`, which returns 404 on the server, so the header showed a broken image.

### Fixed
- Plain `.btn` elements (such as the logout button) no longer fall back to the browser's default grey button face.

## [1.1.1] — 2026-11-29

Hardening release: the browser no longer trusts model output as markup, session cookies are Secure by default, and the app answers scanner noise with proper headers instead of bare 404s.

### Security
- **Stored XSS closed on the client side.** `static/js/main.js` now passes every model- or document-derived string through `purifyHTML()` before it reaches `innerHTML`; DOMPurify is loaded in `index.html` with a regex fallback that strips `<script>`, `<style>` and inline `on*` handlers. Chat input is HTML-escaped, and the PDF name plus extracted paper text are escaped rather than interpolated raw.
- `SESSION_COOKIE_SECURE` now defaults to `true` (set `SESSION_COOKIE_SECURE=0` only for plain-http debugging); `SESSION_COOKIE_HTTPONLY` is enabled.
- Added `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy` response headers.
- Log level defaults to `INFO`; `DEBUG` only when `FLASK_DEBUG=1`, so uploaded paper text is no longer written to the log by default.
- Oversized uploads now return a JSON `413` message instead of a bare error page.

### Fixed
- `app.run()` no longer hardcodes `debug=True`; it follows `FLASK_DEBUG`.
- `/favicon.ico` no longer hardcodes `/www/wwwroot/ansapra.com`; the directory comes from `FAVICON_DIR`, defaulting to the project's own `static/` folder.
- The `if __name__ == '__main__'` block moved to the end of `app.py`, so every route registers before the server starts.

### Added
- `/robots.txt` keeps crawlers out of `/api/` and `/uploads/`.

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
