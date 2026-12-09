# ANSAPRA — Adaptive Reading Architecture (v3 design)

Status: design proposal. Nothing here is implemented yet.
Grounded in the current code: `app.py` (`/api/interpret`, `call_deepseek_api`,
`/api/generate-charts`, history schema), `static/js/main.js` (`formatInterpretation`,
`displayInterpretation`), `templates/index.html`, `data/users.json`.

---

## Part I. The reading model (原理)

### 1.1 What a reader is actually doing

Reading research has a usable answer. Kintsch's Construction–Integration model says
comprehension happens in three layers:

1. **Surface** — decoding glyphs and words.
2. **Textbase** — propositions: who did what to whom.
3. **Situation model** — a mental model of the thing being described, which can be
   reasoned about after the text is gone.

A high-school reader of a *Nature* paper rarely fails at layer 1. They fail at layer 3:
they can translate every sentence and still cannot say what problem the paper solves.
That gap — textbase without situation model — is exactly what an adaptive reader must
close, and it is what "summarise this paper" does *not* do.

So the target is not summarisation. The target is **constructing a situation model fast
enough that the reader stays in the loop.**

### 1.2 The four propositions (PMER)

A reader has understood a paper when they can answer four questions. Everything the
system generates exists to answer one of them:

| # | Proposition | The reader's question | Typical failure |
|---|---|---|---|
| P | **Problem** | What was broken / unknown before this paper? | Paper starts at "Here we show…", reader never learns the gap |
| M | **Method** | What did they actually do? | Methods section is dense, reader skips it |
| E | **Evidence** | Why should I believe the claim? | Reader cannot tell result from interpretation |
| R | **Relevance** | Why does this matter to me / to the field? | Discussion is written for peers, not students |

PMER is the *content* contract. It also gives a clean evaluation signal: for each paper,
did the reader end up able to answer P, M, E, R? That is a 4-item quiz that is cheap to
auto-generate and hard to game.

### 1.3 The unit of adaptation

This is the single most important design decision, and it is where the current site
differs from an adaptive system.

| Granularity | What varies | Consequence |
|---|---|---|
| Document (current) | One prompt → one long blob | Cannot skip what the reader knows; cannot expand what they don't; no anchors; no re-use |
| **Unit (proposed)** | Each meaning unit gets its own depth | Skip / one-line / explain / expand per unit; anchorable; cacheable; measurable |

A **unit** is the smallest chunk that carries one of the PMER propositions:

| Unit type | Example | Default depth |
|---|---|---|
| `CLAIM` | "Knockdown of X reduced tumour growth by 40%" | 1 (one line) |
| `METHOD` | "CRISPR-Cas9 knockout, 3 biological replicates" | depends on θ_method |
| `EVIDENCE` | "Fig. 2c, n = 12, p < 0.01" | linked to its claim |
| `TERM` | "orthogonal", "epistasis" | popover only |
| `FIGURE` | Fig. 2 | caption + one-sentence read-out |
| `CONTEXT` | Background the paper assumes | shown only if θ_concept is low |

Every unit carries a `source_span` into the original text. **A generated sentence without
a span is not allowed to appear.** This is the anti-hallucination rule and it is
non-negotiable for a science-literacy product — the same reason the fabricated cell-wall
figure had to go.

### 1.4 The objective, formally

For reader \(i\) and unit \(u\), choose a rendering depth \(d \in \{0,1,2,3\}\)
(0 = hidden, 1 = one line, 2 = explained, 3 = expanded with analogy).

\[
d^{*} = \arg\max_{d}\; \underbrace{P_i(\text{comprehend} \mid \theta_i, b_u, d)}_{\text{expected gain}} \;-\; \lambda \cdot \underbrace{\text{time}(d)}_{\text{reading cost}}
\]

with comprehension modelled IRT-style:

\[
P_i(\text{comprehend}) = \frac{1}{1 + e^{-a_d\,(\theta_i - b_u + \delta_d)}}
\]

- \(\theta_i\) — reader ability on the relevant dimension (vector, see 1.6)
- \(b_u\) — unit difficulty (see 1.5)
- \(\delta_d\) — how much depth \(d\) lowers the effective difficulty (estimated, not assumed)
- \(a_d\) — discrimination of that rendering at that depth
- \(\lambda\) — user's time price, read straight off the "how long will you spend" answer

Two practical consequences: depth is *per unit*, and \(\lambda\) is *per user*, so a
10-minute reader and a 30-minute reader get different documents from the same paper.

### 1.5 Difficulty \(b_u\): cold start, then Elo

Cold start uses features that need no traffic:

| Feature | Signal | Weight (initial) |
|---|---|---|
| Lexical rarity | share of tokens outside a 5000-word high-school list / 汉字等级表 | 0.25 |
| Term density | domain terms per 100 tokens | 0.20 |
| Syntax depth | mean dependency-tree depth, clauses per sentence | 0.15 |
| Statistical load | presence of p-values, CIs, effect sizes, multi-panel figures | 0.15 |
| Assumed priors | number of prerequisite concepts not yet in the reader's tag set | 0.15 |
| Modality | text-only vs text+math vs text+figure-heavy | 0.10 |

Score to a \(b \in [-3, 3]\) band, then refine online with Elo:

\[
b_u \leftarrow b_u + K\left(y - \frac{1}{1+e^{-(\theta_i - b_u)}}\right), \qquad K \approx 0.15
\]

\(y = 1\) if the reader finished the unit and answered its check item, \(0\) if they
collapsed it, skipped it, or failed the check. Twenty reads per unit is enough to move
\(b_u\) meaningfully; that is well within reach for a school-scale deployment.

### 1.6 Learner model \(\theta\): five dimensions, not one number

A student can be strong on biology concepts and weak on statistics. One scalar destroys
that information, so \(\theta\) is a vector:

\[
\theta_i = (\theta_{\text{vocab}},\ \theta_{\text{concept}},\ \theta_{\text{method}},\ \theta_{\text{stat}},\ \theta_{\text{lang}})
\]

- **Cold start** comes from the questionnaire, but as *priors*, not labels: each option
  maps to a numeric offset on one dimension (Appendix B). Today the questionnaire is
  converted to Chinese sentences and pasted into a prompt; that throws away the only
  quantitative signal the site has.
- **Update** comes from behaviour, per concept tag, with a BKT-style update:

\[
P(L_t \mid \text{obs}) = \frac{P(\text{obs} \mid L_t)\,P(L_t)}{P(\text{obs})}
\]

where \(L_t\) is "has mastered this tag", with slip and guess parameters fitted later.
Until there is enough data, a simpler exponential moving average on the Elo residual is
sufficient and much easier to debug.

### 1.7 Policy: rules now, bandit later

| Level | Mechanism | Data needed | What it decides |
|---|---|---|---|
| L0 | Deterministic rules from \(\theta\) and \(b_u\) | 0 | initial depth per unit |
| L1 | Contextual bandit (LinUCB / Thompson) over 4 named reading modes | ~1k exposures | which *mode* a paper gets: `SKIM`, `BUILD`, `DEEP`, `CHECK` |
| L2 | Full RL / POMDP | never, in practice | — |

The arms are worth naming because they are the product, not a technical detail:

| Mode | Shape | Fits |
|---|---|---|
| `SKIM` | PMER one-liners + 1 figure, ~3 min | 目标驱动 / 10-minute reader |
| `BUILD` | Problem → Method → Evidence, each expanded, ~15 min | 知识探索者 |
| `DEEP` | full unit expansion, methods and limits included | 深度学习者 / 竞赛 |
| `CHECK` | short read + quiz-first, spaced repetition queue | exam prep |

LinUCB selection:

\[
a_t = \arg\max_a \left( x_t^\top \hat{\theta}_a + \alpha \sqrt{x_t^\top A_a^{-1} x_t} \right)
\]

with \(x_t\) = [\(\theta\) vector, \(b\) vector summary, device, language, hour-of-day].

### 1.8 Feedback: three tiers

| Tier | Signal | Latency | Use |
|---|---|---|---|
| Explicit | 4-item PMER quiz, "was this useful" | immediate | reward for bandit |
| Behavioural | unit expand/collapse, dwell per unit, scroll depth, term taps, session return | seconds–days | \(\theta\) update, \(b\) update |
| Outcome | next-paper difficulty chosen, D7 return, quiz score trend | days–weeks | north-star evaluation |

Reward for the bandit, kept deliberately simple:

\[
r = 0.5 \cdot \text{quiz\_correct} + 0.3 \cdot \text{completion} + 0.2 \cdot \mathbb{1}[\text{returned within 7d}]
\]

---

## Part II. Diagnosis of the current implementation

| Component | Today (from code) | Academically | Gap |
|---|---|---|---|
| Input | PDF/DOCX/TXT → plain text, truncated at 50,000 chars (`app.py:390`) | bag of characters | structure lost: no sections, no figures, no captions, no DOI |
| Personalisation | questionnaire → Chinese sentences → prompt (`analyze_user_profile`) | stereotype user model + prompt conditioning | no numeric \(\theta\), no update, no measurable effect |
| Generation | one DeepSeek call, `temperature 0.7`, output 4–8k tokens (`call_deepseek_api`) | document-level single policy | cannot skip/expand per unit; one slow call gates the whole page |
| Rendering | `formatInterpretation`: `\n → <br>`, `#` → `<h*>`, inline `style="color:#007bff"` (`main.js:3377`) | regex markdown | no anchors, no unit ids, no per-unit controls |
| Charts | second LLM call → mermaid (`/api/generate-charts`) | generative diagram | diagrams can depict relationships the paper never claims |
| History | `{paper_content, interpretation, file_info, timestamp}` | append-only log | no signals, so nothing can be learned from it |
| Limits | 8 interprets/hour, 12 chart calls/hour, 16 MB upload | cost guard | fine, but a per-unit architecture would make this unnecessary |

Three structural consequences:

1. **No re-use.** The same paper, read by two students, costs two full generations and
   produces two unrelated documents. Nothing is cached by content.
2. **No anchors.** Because the output is a blob, the site cannot answer "where in the
   paper does this come from", cannot deep-link, cannot show the original paragraph.
3. **No learning.** `reading_history` stores what was generated, not what happened. The
   eighteenth paper is personalised exactly as well as the first.

---

## Part III. Target architecture

### 3.1 Pipeline

```
upload ──► M1 Parser ──► M2 Unitizer ──► M3 Difficulty ──┐
                │              │                │          │
                │              └──► unit cards (depth 1)   │
                │                                          ▼
                │                                   M5 Policy Engine
                │                                          │
                ▼                                          ▼
          text + spans                            reading plan (per-unit depth)
                                                           │
   reader ──► M6 Renderer ◄────────────────────────────────┘
                │  clicks "expand", taps a term, asks about a paragraph
                ▼
          M6b Inflator (on demand, per unit, context = that unit ± neighbours)
                │
                ▼
          M7 Event collector ──► M4 Learner Model (θ, b) ──► M5 (next time)
                │
                ▼
          M8 Evaluation (PMER quiz, dashboards, off-policy estimates)
```

### 3.2 Modules

| ID | Module | Responsibility | Output | Effort |
|---|---|---|---|---|
| M1 | Parser | PDF → sections, paragraphs, figure captions, references, DOI | `paper.json` | 3–4 d |
| M2 | Unitizer | paragraphs → PMER-tagged units with spans | `units[]` | 3 d |
| M3 | Calibrator | feature-based \(b_u\), then Elo | `b_u` per unit | 2 d |
| M4 | Learner model | \(\theta\) vector, per-tag mastery, BKT/EMA | `theta.json` | 3 d |
| M5 | Policy | L0 rules → LinUCB over 4 modes | plan | 4 d |
| M6 | Renderer | per-unit depth, term popovers, anchors, TOC | UI | 5 d |
| M7 | Events | batched event ingestion | `events` rows | 2 d |
| M8 | Evaluation | PMER quiz, dashboards, IPS/DR estimates | reports | 3 d |

### 3.3 Two-phase generation (the architectural win)

**Phase A — Prepare** (once per paper, cached by content hash + DOI):

- one call, output is *structured JSON* of unit cards at depth 1: `{id, type, span, one_line, tags, b_features}`
- ~3k output tokens; this is what gates first paint

**Phase B — Inflate** (on demand, per unit):

- reader clicks a unit → one call with context = that unit ± 1 neighbour + the paper's
  metadata (not the whole 50k-char document)
- ~600 output tokens, grounded on a narrow span, so hallucination rate drops sharply
- results cached per `(paper_id, unit_id, depth, language)`

Why this matters, concretely:

| Metric | Current | Two-phase |
|---|---|---|
| First meaningful paint | one 4–8k-token generation, tens of seconds | prepare only, ~3k tokens |
| Cost for a second reader of the same paper | full price | zero (unit cards cached) |
| Cost of the 90% of units a reader never opens | paid | zero |
| Grounding | model sees 50k chars, may drift | model sees ~2k chars of the exact span |
| Failure blast radius | whole document | one unit |

The current 50,000-char truncation also silently amputates long papers; the parser +
unit approach removes that ceiling because each inflate call is bounded by its span.

### 3.4 Data model

```jsonc
// paper.json
{ "paper_id": "sha1:...", "doi": "10.1038/...", "title": "...", "year": 2024,
  "sections": [{"name":"Results","paras":[{"pid":"R3","text":"...","span":[12043,12780]}]}],
  "figures": [{"fid":"F2","caption":"...","pid":"R3"}],
  "refs": ["..."] }

// units.json
{ "paper_id": "sha1:...", "units": [
  { "uid":"u07", "type":"CLAIM", "span":[12400,12520], "pid":"R3",
    "one_line":"Knockdown of X cut tumour growth 40%",
    "tags":["gene-knockdown","xenograft"], "b_features":{...}, "b":0.8 } ] }

// user.theta
{ "theta": {"vocab":0.2,"concept":0.6,"method":-0.3,"stat":-0.8,"lang":0.4},
  "mastery": {"gene-knockdown":0.7,"p-value":0.2},
  "lambda":0.6, "mode_history":["BUILD","SKIM"] }

// events
{ "uid":"...", "paper_id":"...", "unit_id":"u07", "type":"EXPAND",
  "dwell_ms":8400, "ts":"...", "session":"..." }
```

Event types: `IMPRESSION`, `EXPAND`, `COLLAPSE`, `TERM_TAP`, `ASK`, `QUIZ_ANSWER`,
`SCROLL_DEPTH`, `SESSION_END`.

### 3.5 New API surface

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v2/paper/prepare` | POST | upload → paper.json + units + plan (Phase A) |
| `/api/v2/paper/<id>` | GET | cached reading plan for this user |
| `/api/v2/unit/<uid>/inflate` | POST | depth 2/3 rendering for one unit (Phase B) |
| `/api/v2/ask` | POST | question scoped to one unit or paragraph |
| `/api/v2/events` | POST | batched behavioural events |
| `/api/v2/quiz/<paper_id>` | GET/POST | PMER quiz, item-level scoring |
| `/api/v2/profile` | GET | θ, mastery, recommended next papers |

Existing `/api/interpret`, `/api/generate-charts`, `/api/save-interpretation` stay as a
fallback path until v2 is proven; the front end switches per flag.

### 3.6 Reading shell (what the reader actually sees)

- **Sticky TOC** generated from PMER, not from the paper's own headings
- **Per-unit depth control**: every unit has an explicit "展开 / 收起" affordance, so the
  reader can override the policy — this is both a UX win and a free training signal
- **Anchor back to source**: every unit shows "原文 ¶ R3" and can reveal the span inline
- **Term popover**: 2-line gloss + link to first occurrence
- **Progress + time estimate** derived from remaining unopened units at current depth
- **Quiz at the end** (4 PMER items), scored, feeding \(\theta\)

### 3.7 Non-negotiables

1. **Evidence binding.** Every generated sentence carries `source_span`. No span, no render.
2. **No invented data.** Numbers, p-values, effect sizes must be copied from the span, not
   paraphrased. If a figure is shown, it is the paper's own figure with its caption.
3. **No fabricated imagery.** Diagrams generated from text must be labelled "AI 结构示意，
   非原文图表" and must not carry axis values that do not exist in the paper.
4. **Copyright.** Store only derived units and spans; do not redistribute full text of
   paywalled papers. Prefer open-access sources for anything shown publicly.

---

## Part IV. Roadmap

| Phase | Scope | Deliverable | Acceptance | Effort |
|---|---|---|---|---|
| **0** | Parser + Unitizer + anchors + term popover + structured output contract. No ML. | v2 reading page on the same DeepSeek call budget | Every rendered sentence has a span; first paint ≤ 8 s on a 20-page PDF | 1.5 wk |
| **1** | \(b_u\) features + Elo; \(\theta\) from questionnaire as numeric priors; auto-set reading defaults | Profile page shows θ and "why these defaults" | Unit difficulty Spearman ρ ≥ 0.6 against 30 human-rated units | 2 wk |
| **2** | 4 modes + L0 rules; event pipeline; PMER quiz; A/B harness | Mode selection with override | Quiz completion ≥ 60%; completion rate +15 pp vs v1 | 3 wk |
| **3** | LinUCB; caching by content hash; recommend next paper from θ | Adaptive policy live | IPS estimate of uplift > 0 with CI excluding 0 | 3 wk |

Phase 0 alone already fixes the three structural problems (re-use, anchors, learning
surface) and is what I would start with.

---

## Part V. Evaluation

| Layer | Metric | Target |
|---|---|---|
| Parsing | section/paragraph boundary F1 vs manual annotation (20 papers) | ≥ 0.9 |
| Unitization | PMER coverage: does each of P/M/E/R appear at least once | 100% |
| Difficulty | Spearman ρ(\(b_u\), human rating) | ≥ 0.6 |
| Grounding | share of sentences with valid span | 100% |
| Grounding | human spot-check for unsupported claims (100 sentences) | ≤ 2% |
| Latency | first paint / inflate p50 | ≤ 8 s / ≤ 4 s |
| Learning | PMER quiz score delta, first vs fifth paper | > 0 |
| Retention | D7 return | baseline + 10 pp |
| Policy | off-policy (IPS / doubly robust) uplift, 95% CI | excludes 0 |

Bandit evaluation must use off-policy estimators, not raw averages — otherwise the
policy is graded on the traffic it chose to serve.

---

## Part VI. Risks

| Risk | Why it bites | Mitigation |
|---|---|---|
| Hallucinated science | Destroys the product's only real asset: trust | Span binding, temperature 0.2 for inflate, no numeric paraphrase |
| Cost blow-up | 8 calls/hour × per-unit inflate | Cache by content hash; inflate only on demand; free tier capped at `SKIM` |
| Cold start | Elo needs traffic | Ship features-based \(b_u\) first; Elo refines silently |
| Over-adaptation | Reader never sees what they "don't need" | 20% exploration floor; always show PMER skeleton |
| Latency | One slow call gates the page | Two-phase; stream inflate tokens |
| Copyright | Full text stored and served | Store spans + derived units; open-access first |

---

## Appendix A. Unit extraction contract (Phase A output)

```jsonc
{ "units": [
  { "type": "CLAIM|METHOD|EVIDENCE|TERM|FIGURE|CONTEXT",
    "pid": "R3", "span": [12400,12520],
    "one_line": "≤ 30 Chinese chars / ≤ 20 English words",
    "tags": ["gene-knockdown"],
    "prereq": ["xenograft"],
    "evidence_ids": ["F2c"] } ] }
```

Rules given to the model: one unit = one proposition; never merge a claim with its
evidence; every unit must quote an exact substring of the input (the span is verified
server-side by string match, and a unit whose span does not match is dropped).

## Appendix B. Questionnaire → θ priors

| Answer | Effect on θ | Effect on λ |
|---|---|---|
| 准备程度 A/B/C | θ_concept −0.4 / 0 / +0.4 | — |
| 目的 目标驱动 | θ_method +0.1, mode prior `SKIM` | λ +0.2 |
| 目的 深度学习者 | θ_method +0.2, mode prior `DEEP` | λ −0.2 |
| 时间 10 分钟 / 10–30 / 30+ | — | 0.9 / 0.6 / 0.3 |
| 卡在统计 | θ_stat −0.6, 强制 methods 旁注 | — |
| 卡在术语 | θ_vocab −0.5, 术语密度 +1 档 | — |
| 设备为手机 | — | λ +0.1（单屏阅读成本更高） |

These are starting values, to be replaced by fitted parameters once Phase 2 traffic
exists.