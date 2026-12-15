# ANSAPRA adaptive reader — change log

Running record of what the adaptive layer actually does, which theory or
algorithm each piece follows, and what was verified. One entry per delivery
cycle. Everything below is implemented in `adaptive/` unless stated otherwise.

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