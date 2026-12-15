<div align="center">

# ANSAPRA

**Adaptive Natural Science Academic Paper Reading Agent**

An adaptive reading companion that breaks a natural-science paper into units
matched to your current level: a per-unit reading mode, check quizzes, and a
five-dimension ability profile that updates after every answer.

[Live site](https://ansapra.com) ·
[Architecture](docs/ANSAPRA-adaptive-reading-architecture.md) ·
[Adaptive engine overview](README-adaptive.md) ·
[Changelog](docs/CHANGELOG-adaptive.md)

<img src="https://raw.githubusercontent.com/KettyHu/KettyHu/main/assets/ansapra-bee.png" alt="ANSAPRA bee mascot" width="120" />

</div>

---

## Overview

Scientific papers are written for researchers, so most high-school readers
stall at the methods and jargon. Existing tools either target experts or
reduce a paper to a pop-science summary. ANSAPRA sits between those two
extremes: it keeps the source text intact and adapts **how each part is
presented** to the reader's estimated ability.

The adaptive pipeline does not call an LLM to rewrite the paper. Its plan is
deterministic and auditable: every rendered judgement binds to a verified
source span, so the system cannot hallucinate a sentence that is not in the
paper.

### 中文简介

ANSAPRA（Adaptive Natural Science Academic Paper Reading Agent）是一个面向
高中生的自然科学论文自适应阅读工具。它把一篇论文拆成可定位的阅读单元，
根据读者当前的能力估计，为每个单元决定速读 / 搭建 / 深读 / 检测的阅读方式，
并在答题与阅读行为之后更新能力画像与概念掌握度。自适应规划链路不调用大模型
改写原文，所有判断都绑定回原文可引用的片段，避免生成论文中不存在的内容。

---

## What it does

| Capability | Description |
| --- | --- |
| Per-unit reading mode | Each unit gets its own SKIM / BUILD / DEEP / CHECK decision for the current reader. |
| Adapted ordering | When estimated ability is low, term units are promoted to the front as pre-teaching. |
| Five-dimension profile | Ability is tracked on `vocab`, `concept`, `method`, `stat`, `lang` — not one single score. |
| Concept mastery | Bayesian Knowledge Tracing tracks per-concept mastery, with a 21-day forgetting half-life. |
| Built-in check items | Deterministic cloze / role items; the answer key stays server-side and is never sent to the client. |
| Auditable decisions | Rule-based ZPD band first; a LinUCB contextual bandit takes over only after enough logged events. |

---

## How it works

For one paper, the engine runs five steps:

1. **Unitise** — split the text into PMER-labelled propositions (`CLAIM`,
   `METHOD`, `EVIDENCE`, `TERM`, `CONTEXT`) with exact source offsets; a
   judgement without a matching span is dropped.
2. **Calibrate** — unit difficulty starts from a cold-start surface model
   (length, term density, numeric density, syntactic load, code-switching,
   concept novelty), then refines through the shared Elo item bank.
3. **Plan** — a zone-of-proximal-development rule band picks the initial mode
   per unit; after 16 logged events, a LinUCB bandit may refine the choice,
   clipped to at most one step of intensity.
4. **Serve** — the reader opens a unit; its presentation follows the mode
   (gist reveal, term strip first, data chips, quiz-first) and may answer one
   check item.
5. **Update** — Elo moves unit difficulty, 2PL IRT moves the reader's ability
   vector, BKT moves concept mastery, and the bandit learns the payoff of the
   chosen mode.

### Algorithms and theory

- **2PL item response theory** — pass probability `p = 1 / (1 + exp(-a·(θ − b − δ)))`.
- **Elo online calibration** — unit difficulty moves toward observed outcome,
  with a shrinking step size so one click cannot move a unit by a full point.
- **Bayesian Knowledge Tracing** — per-concept posterior with slip, guess and
  learn parameters, plus exponential forgetting between sessions.
- **LinUCB contextual bandit** — disjoint linear UCB (Li et al., 2010), one
  ridge model per arm; cold start stays with the rule band until the event
  threshold is reached.
- **PMER proposition typing** — functional layering of a sentence by cue lexicon,
  adapted from Kintsch's construction-integration view of comprehension.

The full parameter table, data model and open backlog are in
[`README-adaptive.md`](README-adaptive.md).

---

## Tech stack

- **Backend** — Python, Flask 2.3; the adaptive engine is standard-library
  only (no numpy / database dependency) so it runs on the deployment host
  as-is.
- **Frontend** — vanilla JavaScript panel mounted on a single template; CSS
  overlay layer; zh / en language bundles.
- **Persistence** — atomic JSON files under a process lock; runtime state is
  git-ignored and never committed.

Runtime dependencies are listed in [`requirements.txt`](requirements.txt).

---

## Quick start

```powershell
# from the project root
pip install -r requirements.txt

$env:PORT = '5055'
$env:SESSION_COOKIE_SECURE = '0'
python app.py
```

Then open `http://127.0.0.1:5055/`.

### Self-check

With the Python interpreter that has Flask installed:

```powershell
python tools/selfcheck_adaptive.py   # offline: units, model, policy, bandit, round-trip
python tools/e2e_adaptive_http.py    # HTTP: prepare, unit, quiz, answer, profile
python tools/ui_selfcheck.py         # headless Chrome: settings, layout, encoding
```

Smoke targets: `GET /` returns the entry page, `GET /api/v2/health` and
`GET /v2-demo` return 200.

---

## Project structure

```
ANSAPRA_local/
├── app.py                  # Flask entry, blueprint registration, routes
├── adaptive/               # adaptive engine package
│   ├── text_utils.py       # normalisation, splitting, concept extraction
│   ├── units.py            # unit builder, PMER typing, difficulty
│   ├── model.py            # 2PL, Elo, theta update, BKT, decay, priors
│   ├── policy.py           # ZPD rule band, navigation flags, LinUCB
│   ├── store.py            # atomic JSON persistence
│   ├── engine.py           # prepare / plan / feedback / quiz / profile
│   └── api.py              # /api/v2 blueprint endpoints
├── templates/index.html     # #adaptive-panel mount point
├── static/
│   ├── js/adaptive.js      # panel rendering, quiz UI, feedback
│   ├── css/premium.css     # panel styles and reading-setting priority
│   └── lang/               # zh / en translation bundles
├── tools/                  # offline, HTTP and UI self-check scripts
├── docs/                   # architecture, questionnaire spec, changelog
└── data/adaptive/          # runtime state (git-ignored)
```

---

## Status

**Implemented:** unitisation with verified source spans; five-dimension theta
with questionnaire priors; 2PL pass probability, Elo calibration, BKT mastery
and forgetting; L0 rules with L1 LinUCB hand-over; deterministic check items;
cached papers, atomic persistence and an append-only event log; per-unit
presentation adaptations.

**Open backlog:** questionnaire backfill for existing learners; per-mode text
rewriting (Phase B inflate); validation of cold-start difficulty against human
ratings; semantic distractor generation; a standalone reader dashboard;
questionnaire-driven presentation defaults.

---

## Docs

- [`docs/ANSAPRA-adaptive-reading-architecture.md`](docs/ANSAPRA-adaptive-reading-architecture.md) — full design proposal (Kintsch model, PMER, two-phase generation, evaluation, risks).
- [`docs/ANSAPRA-v2-questionnaire-and-upgrades.md`](docs/ANSAPRA-v2-questionnaire-and-upgrades.md) — questionnaire redesign and product backlog.
- [`docs/CHANGELOG-adaptive.md`](docs/CHANGELOG-adaptive.md) — per-cycle change record.
- [`README-adaptive.md`](README-adaptive.md) — engine code map, data model and tunable parameters.

---

## License

Released under the MIT License — see [`LICENSE`](LICENSE).

## Contact

Maintained by [KettyHu](https://github.com/KettyHu). Open an issue on this
repository for questions, feedback or collaboration.
