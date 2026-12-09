# ANSAPRA adaptive reader — change log

Running record of what the adaptive layer actually does, which theory or
algorithm each piece follows, and what was verified. One entry per delivery
cycle. Everything below is implemented in `adaptive/` unless stated otherwise.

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