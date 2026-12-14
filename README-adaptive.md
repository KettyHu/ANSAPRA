# ANSAPRA Adaptive Reader — Technical Overview

Consolidated reference for the adaptive layer under `adaptive/`: the theory it
uses, how the code is organised, what data it persists, which parameters can be
tuned, and what is still open.

- Engine version: `2.0.0` (`adaptive/engine.py: VERSION`)
- Unitiser version: `units-1.2` (`adaptive/units.py: ALGO_VERSION`)
- Runtime: Python standard library only (no numpy / database dependency), so it
  runs on the deployment host as-is.
- Companion docs:
  - `docs/ANSAPRA-adaptive-reading-architecture.md` — full design proposal
    (Kintsch model, PMER, two-phase generation, evaluation, risks)
  - `docs/ANSAPRA-v2-questionnaire-and-upgrades.md` — questionnaire redesign
    and product backlog
  - `docs/CHANGELOG-adaptive.md` — per-cycle change record

---

## 1. What "adaptive" means here

Four levers move at runtime; none of them rewrites the source paper text:

| Lever | What changes | Where |
| --- | --- | --- |
| Ordering | When the ability estimate is below −0.8, term units are promoted to the front as pre-teaching | `engine._plan` |
| Mode per unit | Each unit gets its own SKIM / BUILD / DEEP / CHECK decision for the current reader | `policy.choose` |
| Presentation | SKIM shows a gist clause plus a reveal control; BUILD shows the term strip first; DEEP appends extracted data points; CHECK opens a quiz immediately | `static/js/adaptive.js` |
| Model state | After each answer, item difficulty, the five ability dimensions, concept mastery and predicted pass rate all move | `engine.feedback` |

The pipeline for one paper:

1. **Unitise** — split text into PMER-labelled propositions with verified source offsets.
2. **Calibrate** — difficulty `b` starts from a cold-start surface model, then refines from the Elo item bank if the unit has been attempted before.
3. **Plan** — per unit, pick a mode and a navigation flag (mastered / flow / stretch / support).
4. **Serve** — the reader opens a unit, reads it, optionally answers one check item.
5. **Update** — Elo moves the item, IRT moves the reader, BKT moves concept mastery, LinUCB learns the payoff of the chosen mode.

No LLM is called inside this pipeline: the plan is deterministic and auditable,
so it cannot hallucinate a sentence that is not in the paper.

---

## 2. Concepts, theory and algorithms

All methods below are standard; none is invented.

### 2.1 Unit as the teaching grain

Paragraph → sentence → unit. Each unit carries exact `start` / `end` offsets and
the build asserts `text[start:end] == text`, so every later judgement is bound
to quotable evidence. A generated judgement without a matching span is dropped.

### 2.2 Functional layering (PMER)

Units are typed by cue-lexicon scoring:

| Type | Proposition | Reader question |
| --- | --- | --- |
| `CLAIM` | Result / claim | What did they find? |
| `METHOD` | What was done | How did they do it? |
| `EVIDENCE` | Data / statistics | Why believe the claim? |
| `TERM` | Domain term | What does this word mean? |
| `CONTEXT` | Background assumed | What should I already know? |

A unit may only be `TERM` when it is a single sentence; otherwise the
highest-scoring type wins and numeric content falls back to `EVIDENCE`.

### 2.3 Cold-start difficulty

Six surface features (length, term density, numeric density, syntactic load,
code-switching, concept novelty) are combined into a weighted deviation,
compressed with tanh, then **z-scored inside the paper** and clipped to ±2.5.
The within-paper standardisation removes the artefact where short abstracts
label every unit as hard.

### 2.4 Item response theory (2PL form)

Pass probability for reader `i`, unit `u`, mode `d`:

```
p = 1 / (1 + exp(-a * (theta_i - b_u - delta_d)))
```

- `theta_i` — five-dimension ability vector (see 2.5)
- `b_u` — unit difficulty on the same Elo scale
- `delta_d` — mode offset: SKIM −0.55, BUILD −0.10, DEEP +0.22, CHECK +0.38
- `a` — discrimination, fixed at 1.0 in the current implementation

### 2.5 Learner model: five dimensions, not one number

```
theta = (vocab, concept, method, stat, lang)
```

| Dimension | Weight in scalar ability |
| --- | --- |
| vocab | 0.30 |
| concept | 0.32 |
| method | 0.16 |
| stat | 0.14 |
| lang | 0.08 |

- **Cold start** comes from the intake questionnaire as numeric priors
  (`model.prior_from_questionnaire`), not as labels.
- **Update** is a gradient step on only the dimensions the unit actually loads
  (`model.unit_dims`), so the vector stays interpretable instead of collapsing
  into one blob.
- The scalar ability used by the rule band is the weighted sum, clamped to
  [−3, 3].

### 2.6 Elo online calibration

After an answer, the unit difficulty is corrected toward the observed outcome:

```
b_u <- b_u + K * (observed - predicted)
K = k0 / (1 + n_obs / shrink)
```

`observed = 1` means the reader coped (unit was too easy → `b` rises); `0`
means it was too hard. The shrinking K means a single click cannot move a unit
by a full point. The corrected `b` is written back to the paper-level item bank,
so later readers inherit it.

### 2.7 Bayesian Knowledge Tracing

Per concept, mastery `p` updates with slip 0.10, guess 0.20, learn 0.12:

```
posterior = P(obs | L) P(L) / P(obs)
learned  = posterior + (1 - posterior) * learn
```

Mastery then decays between sessions with a 21-day half-life (exponential
forgetting).

### 2.8 Policy: rules now, bandit later

| Level | Mechanism | Data needed | Decides |
| --- | --- | --- | --- |
| L0 | Deterministic ZPD rules from `theta` and `b_u` | 0 | Initial mode per unit |
| L1 | LinUCB contextual bandit over the four modes | 16 logged events | Which mode a unit gets |

**L0 zone-of-proximal-development band** (`policy.rule_choice`):

- `p(DEEP) ≥ 0.72` → DEEP
- else `p(BUILD) ≥ 0.62` → BUILD
- else `p(SKIM) ≥ 0.45` → SKIM
- else → BUILD, forced scaffold

Overrides:

- Concept mastery ≥ 0.85 on CLAIM/TERM → CHECK
- EVIDENCE is never downgraded below DEEP when DEEP is reachable (≥ 0.55), otherwise scaffolded BUILD
- TERM units are downgraded from DEEP to BUILD

Navigation flags from the BUILD probability: ≥ 0.85 mastered, ≥ 0.62 flow,
≥ 0.45 stretch, otherwise support.

**L1 LinUCB** (Li et al., 2010; disjoint linear UCB, one ridge model per arm):

```
score_a = theta_hat_a · x + alpha * sqrt(x' A_a^-1 x)
```

- `alpha = 0.55` exploration bonus, ridge `lambda = 1.0`
- Context vector `x`: bias, five theta dimensions, unit difficulty, unit-type
  one-hot, previous-mode one-hot, event-count fraction
- It only takes over after 16 events. During the cold-start hand-over it may
  override the rule choice by at most one step of intensity; otherwise the rule
  choice stands and the reason is tagged `bandit_clipped`.

### 2.9 Feedback and reward

Reward kept deliberately simple:

- Quiz served: `0.5 * quiz_correct + 0.3 * completion + 0.2 * marked`
- No quiz: `0.6 * completion + 0.4 * marked`

Completion combines expanded state and dwell time against an expected reading
time derived from unit length.

---

## 3. Code map

| File | Responsibility |
| --- | --- |
| `adaptive/__init__.py` | Exports `AdaptiveEngine`, `get_engine`, `adaptive_bp`, `VERSION` |
| `adaptive/text_utils.py` | Text normalisation, sentence splitting, morphology, technical-token candidate extraction, concept stop list |
| `adaptive/units.py` | Unit builder, PMER classification, within-paper z-score difficulty, type labels |
| `adaptive/model.py` | 2PL pass probability, Elo update, theta update, BKT update, forgetting decay, questionnaire prior, learner state factory |
| `adaptive/policy.py` | L0 rule band, navigation flags, hand-written Gaussian-elimination LinUCB, context vector, bandit hand-over |
| `adaptive/store.py` | Atomic JSON persistence (`papers/`, `users/`, `events/`) under one process lock |
| `adaptive/engine.py` | Orchestration: prepare, plan, banner, replan, feedback, quiz/answer, profile |
| `adaptive/api.py` | Blueprint `/api/v2` endpoints, user resolution, uniform error handling |
| `app.py` | Blueprint registration behind try/except; `prepare()` call inside `/api/interpret`; `adaptive` field in the response; read-only `/v2-demo` smoke route |
| `static/js/adaptive.js` | Panel rendering, expand/collapse, quiz UI, feedback submission; display only, stores no ability values |
| `tools/selfcheck_adaptive.py` | Offline self-check, incl. replan regression |
| `tools/e2e_adaptive_http.py` | HTTP end-to-end against a running instance |
| `tools/ui_selfcheck.py` | Headless-Chrome UI probe (font/size/colour, overflow, encoding, controls) |

---

## 4. Data model

Runtime state lives under `data/adaptive/` (git-ignored; not part of the deploy
bundle).

```
data/adaptive/
  papers/<paper_id>.json     unitised paper: source of truth
  users/<user_key>.json       theta, mastery, Elo, bandit stats
  events/<user_key>.jsonl     append-only interaction log
```

`user_key` = first 20 hex chars of SHA1 of the lower-cased session identifier.
Writes are atomic (temp file + `os.replace`) and guarded by an `RLock`.

### 4.1 Learner state (`users/<key>.json`)

| Field | Meaning |
| --- | --- |
| `theta` | Five-dimension ability vector, each clamped to [−3, 3] |
| `mastery` | Concept → `{p, n, t}` BKT mastery, observation count, last seen timestamp |
| `elo` | Unit id → calibrated difficulty `b` |
| `elo_obs` | Unit id → number of observations so far (K shrink factor) |
| `bandit` | `{n_total, arms: {mode: {dim, A, b, n, reward_sum}}}` |
| `events` | Total feedback events recorded |
| `quiz_attempts`, `quiz_correct` | Quiz counters for the profile accuracy |
| `prior_source` | `"questionnaire"` or `"default"` |
| `created`, `updated` | Unix timestamps |

### 4.2 Cached paper (`papers/<id>.json`)

`paper_id` = SHA1 prefix of `ALGO_VERSION + "|" + text`. Each unit keeps its
original `start` / `end` offsets, PMER type, concepts, surface features and the
calibrated `b`. Replaning a cached paper keeps these units and spans; only the
mode assignment and navigation labels are refreshed.

### 4.3 Event log (`events/<key>.jsonl`)

One JSON object per line: `kind`, `paper_id`, `unit_id`, `unit_type`, `mode`,
`quiz_correct`, `dwell_ms`, `expanded`, `marked`, `reward`, `b_before`,
`b_after`, `p_predicted`, `ts`.

The legacy questionnaire remains in `data/users.json` and still feeds the
DeepSeek interpretation prompt; it is separate from the adaptive engine state.

---

## 5. Tunable parameters

Change these in the backend; the frontend only renders what the engine returns.

| Parameter | File | Current value | Effect |
| --- | --- | --- | --- |
| `DIM_WEIGHTS` | `model.py` | vocab .30 / concept .32 / method .16 / stat .14 / lang .08 | Collapses theta to scalar ability |
| `MODE_DELTA` | `model.py` | SKIM −.55, BUILD −.10, DEEP +.22, CHECK +.38 | Effective difficulty offset per mode |
| Elo `k0`, `shrink` | `model.py` | k0 = 0.8, shrink = 12 | Online difficulty step size and decay |
| Engine Elo scale | `engine.py` | k0 = 0.55 × k_scale (quiz 1.0 / behaviour 0.45) | Weights quiz vs behaviour evidence |
| Theta step `eta` | `model.py` | 0.30 quiz / 0.12 no quiz | Ability update size |
| BKT slip / guess / learn | `model.py` | .10 / .20 / .12 | Per-concept mastery update |
| Forgetting half-life | `model.py` | 21 days | Mastery decay between sessions |
| Rule band thresholds | `policy.py` | DEEP .72 / BUILD .62 / SKIM .45 | ZPD mode selection |
| Navigation thresholds | `policy.py` | mastered .85, support .45 | TOC collapse / scaffold flags |
| EVIDENCE deep floor | `policy.py` | .55 | Evidence units pushed toward DEEP |
| LinUCB `alpha`, `lambda` | `policy.py` | .55 / 1.0 | Exploration bonus, ridge regularisation |
| `MIN_EVENTS_FOR_BANDIT` | `policy.py` | 16 | Events before L1 takes over from L0 |
| Reward weights | `engine.py` | quiz .5/.3/.2; behaviour .6/.4 | Bandit reward definition |
| `ALGO_VERSION` | `units.py` | `units-1.2` | Bumps to force cached papers to rebuild |

---

## 6. API surface

Blueprint prefix `/api/v2` (`adaptive/api.py`):

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/api/v2/health` | GET | Engine version and liveness |
| `/api/v2/paper/prepare` | POST | Unitise a paper, build the plan for the current learner |
| `/api/v2/paper/<paper_id>` | GET | Replan the cached paper against current state (keeps stored units) |
| `/api/v2/unit/<paper_id>/<unit_id>` | GET | One unit detail (matches the plan preview) |
| `/api/v2/quiz` | POST | Build a deterministic cloze or role item; answer key stays server-side |
| `/api/v2/answer` | POST | Submit a choice; updates Elo / theta / BKT / bandit |
| `/api/v2/feedback` | POST | Behavioural feedback (dwell, expand, mark) without a quiz |
| `/api/v2/profile` | GET | Theta, ability, quiz stats, strong/weak concepts, recent events |

`app.py` also exposes `/v2-demo`: a session-free, state-free smoke route that
writes nothing to `data/`, used by scheduled health checks.

The legacy `/api/interpret` path stays as a fallback; the adaptive payload is
attached under the `adaptive` key and its failure never blocks the interpretation.

---

## 7. Implemented vs open

### 7.1 Implemented

- Unitisation with verified source spans and PMER typing
- Five-dimension theta with questionnaire priors
- 2PL pass probability, Elo item calibration, BKT concept mastery, forgetting
- L0 ZPD rules; L1 LinUCB after the event threshold, clipped to one step
- Deterministic cloze / role items, answer key never sent to the client
- Cached papers, atomic JSON persistence, append-only event log
- Per-unit presentation adaptations (hide/gist, term strip, data chips, quiz-first)

### 7.2 Open backlog

1. **Questionnaire backfill.** Updating the questionnaire does not recompute an
   existing learner's theta; add an explicit re-prioritise / blend path.
2. **Phase B inflate.** Per-mode text rewriting (the same unit rendered at
   skim / build / deep depth) is not implemented; adaptation today works on
   selection, ordering and presentation.
3. **Difficulty validation.** Cold-start `b` is a surface prior, not yet
   validated against human difficulty ratings; cross-reader difficulty sharing
   beyond the per-paper Elo bank is not done.
4. **Item generation.** Only cloze and role items exist; no semantic distractor
   generation yet.
5. **Profile surface.** The profile endpoint returns theta, mastery and events,
   but there is no standalone reader dashboard page in the UI.
6. **Questionnaire → presentation defaults.** Surface rules (font size, summary
   depth, term density, mobile single-column) are specified in the v2 upgrade
   doc but not yet pushed from the backend to the frontend.

### 7.3 Non-negotiables

- Every rendered judgement binds to a verified source span; no span, no render.
- Numbers, p-values and effect sizes are copied from the span, not paraphrased.
- No fabricated imagery: any figure shown must be the paper's own, credited
  figure.
- Runtime data under `data/` is never committed to Git.

---

## 8. Self-check

From the project root, with the Python that has Flask installed:

```powershell
$env:PORT='5055'; $env:SESSION_COOKIE_SECURE='0'
Start-Process <python> -ArgumentList 'app.py' -WorkingDirectory <project-root>
```

Then run, in order:

```powershell
python tools/selfcheck_adaptive.py    # offline: units, model, policy, bandit, round-trip
python tools/e2e_adaptive_http.py     # HTTP: login, plan, unit, quiz, answer, profile
python tools/ui_selfcheck.py          # headless Chrome: settings, layout, encoding
```

Smoke targets: `GET /` redirects to login; `GET /login` returns 200 with the
panel mounted; `GET /api/v2/health` and `GET /v2-demo` return 200. Stop the
background process after the checks. Bump the `?v=` asset version in
`templates/index.html` only when JS or CSS actually changed.

---

## 9. Layout quick reference

```
ANSAPRA_local/
├── app.py
├── adaptive/            # engine package (see section 3)
├── templates/index.html # #adaptive-panel mount point
├── static/
│   ├── js/adaptive.js    # panel rendering
│   ├── js/main.js       # mounts the panel after results render
│   ├── css/premium.css  # panel styles + reading-setting priority fix
│   └── lang/            # zh / en language bundles
├── tools/               # self-check scripts
├── docs/                # architecture, questionnaire spec, changelog
└── data/adaptive/       # runtime state (git-ignored)
```
